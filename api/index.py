"""Brokerage rate tracker API (Flask on Vercel Python runtime)."""
import json, os, sys, time
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(__file__))
from flask import Flask, request, jsonify, redirect, make_response
import _auth as A, _store as S, _gmail as G, _parser as P, _names as N

app = Flask(__name__)
BASE = json.load(open(os.path.join(os.path.dirname(__file__), '_baseline.json')))
PASSWORDS = ['ARN263998'] + [p.strip() for p in os.environ.get('PDF_PASSWORDS', '').split(',') if p.strip()]
LABEL = os.environ.get('GMAIL_LABEL', 'BKG STRUCTURE')
IGNORE = ('invoice', 'annexure', 'pms', 'sif', 'gift', 'aif', 'nfo', 'factsheet', 'statement', 'presentation')
PER_CALL = 6


def me():
    return A.verify(request.cookies.get('bkg_s', ''))


def base_url():
    return os.environ.get('BASE_URL') or request.host_url.rstrip('/')


@app.before_request
def guard():
    p = request.path
    if p in ('/api/login', '/api/callback', '/api/logout'):
        return
    if not me():
        return jsonify(error='login'), 401
    if request.method == 'POST':
        o = request.headers.get('Origin')
        if o and urlparse(o).netloc != request.host:
            return jsonify(error='bad origin'), 403


@app.get('/api/login')
def login():
    st = A.new_state()
    gm = request.args.get('gmail') == '1'
    r = redirect(A.login_url(base_url() + '/api/callback', st + ('.g' if gm else ''), gmail=gm))
    r.set_cookie('bkg_st', st, max_age=600, httponly=True, secure=True, samesite='Lax')
    return r


@app.get('/api/callback')
def callback():
    st = request.args.get('state', '')
    if not st or st.split('.')[0] != request.cookies.get('bkg_st'):
        return 'Sign-in expired, please try again.', 400
    tok, claims = A.exchange(request.args.get('code', ''), base_url() + '/api/callback')
    if not A.allowed(claims):
        return f'Only @{A.DOMAIN} Google accounts can use this tool.', 403
    email = claims['email'].lower()
    if st.endswith('.g') and email == A.GMAIL_ACCOUNT and tok.get('refresh_token'):
        S.put('gmail_rt', tok['refresh_token'])
    r = redirect('/')
    r.set_cookie('bkg_s', A.sign({'email': email}), max_age=60 * 60 * 24 * 7, httponly=True, secure=True, samesite='Lax')
    r.delete_cookie('bkg_st')
    return r


@app.get('/api/logout')
def logout():
    r = redirect('/')
    r.delete_cookie('bkg_s')
    return r


@app.get('/api/me')
def whoami():
    return jsonify(email=me()['email'], gmail=bool(S.get('gmail_rt')), gmailAccount=A.GMAIL_ACCOUNT, lastSync=S.get('last_sync'))


@app.get('/api/data')
def data():
    return jsonify(baseline=BASE, extra=list(S.hall('structures').values()), pending=sorted(S.hall('pending').values(), key=lambda x: x.get('ts', 0)))


def existing_names(amc):
    names = []
    for s in BASE['amcs'].get(amc, {}).get('snaps', []):
        names += [n for n in s['rates'] if n not in names]
    for s in S.hall('structures').values():
        if s.get('amc') == amc:
            names += [n for n in s['rates'] if n not in names]
    return names


def latest_count(amc):
    sn = BASE['amcs'].get(amc, {}).get('snaps', [])
    return len(sn[-1]['rates']) if sn else 0


def preview(pid, parsed, source):
    amc = parsed.get('amc')
    rates = parsed.get('rates') or {}
    rows, warn = [], []
    mp = N.match(amc, list(rates), existing_names(amc)) if amc else {}
    for n, r in rates.items():
        rows.append({'name': n, 'match': mp.get(n), **r})
    if not amc:
        warn.append('Could not tell which AMC this is. Pick it and enter rates by hand, or skip.')
    elif not rows:
        warn.append('The reader found no rates in this file. Enter them by hand, or tell Claude to fix this AMC\'s reader.')
    if not parsed.get('month'):
        warn.append('Could not find the start month. Please set it.')
    if parsed.get('error'):
        warn.append(parsed['error'])
    return {'id': pid, 'ts': time.time(), 'source': source, 'amc': amc, 'month': parsed.get('month'), 'label': parsed.get('label'),
            'partial': bool(amc and rows and latest_count(amc) and len(rows) < 0.4 * latest_count(amc)), 'rows': rows, 'warnings': warn}


@app.post('/api/sync')
def sync():
    rt = S.get('gmail_rt')
    if not rt:
        return jsonify(error='gmail_not_connected'), 400
    tok = G.access_token(rt, A.CLIENT_ID, A.CLIENT_SECRET)
    seen = S.hall('seen')
    last = S.get('last_sync')
    q = f'label:"{LABEL}" ' + (f'after:{int(last) - 3 * 86400}' if last else 'newer_than:30d')
    ids = [i for i in G.list_ids(tok, q, 100) if i not in seen]
    added, ignored = [], []
    t0, done = time.time(), 0
    for mid in ids[:PER_CALL]:
        if done and time.time() - t0 > 35:   # many PDFs in one call: stop early, the rest come in the next call
            break
        done += 1
        m = G.message(tok, mid)
        src = {'subject': m['subject'], 'from': m['from'], 'date': m['date'], 'gmailId': mid}
        if any(w in m['subject'].lower() for w in IGNORE):
            S.hset('seen', mid, {'ignored': m['subject'], 'at': time.time()}); ignored.append(m['subject']); continue
        pdfs = [a for a in m['attachments'] if a[0].lower().endswith('.pdf') or 'pdf' in a[1]]
        if pdfs:
            for i, (fn, _mt, aid) in enumerate(pdfs[:12]):
                try:
                    parsed = P.parse_pdf(G.attachment(tok, mid, aid), PASSWORDS)
                except ValueError as e:
                    parsed = {'error': 'This PDF is password-locked; add its password to PDF_PASSWORDS in Vercel.' if str(e) == 'locked' else 'This PDF could not be opened (it may be damaged).'}
                pv = preview(f'{mid}_{i}', parsed, {**src, 'file': fn})
                S.hset('pending', pv['id'], pv); added.append(pv['id'])
        else:
            pv = preview(mid + '_t', P.parse_text(m['text'], m.get('html', ''), m['subject']), {**src, 'file': '(email text)'})
            S.hset('pending', pv['id'], pv); added.append(pv['id'])
        S.hset('seen', mid, {'at': time.time()})
    more = len(ids) > done
    if not more:
        S.put('last_sync', time.time())
    return jsonify(added=len(added), ignored=ignored, more=more)


@app.post('/api/upload')
def upload():
    f = request.files.get('file')
    if not f:
        return jsonify(error='no file'), 400
    pw = request.form.get('password') or ''
    try:
        parsed = P.parse_pdf(f.read(), ([pw] if pw else []) + PASSWORDS)
    except ValueError as e:
        return jsonify(error='This PDF is locked. Type its password and try again.' if str(e) == 'locked' else 'This PDF could not be opened.'), 400
    pv = preview(f'up_{int(time.time()*1000)}', parsed, {'subject': 'Uploaded file', 'file': f.filename, 'by': me()['email']})
    S.hset('pending', pv['id'], pv)
    return jsonify(pv)


@app.post('/api/blank')
def blank():
    amc = request.json.get('amc')
    pv = preview(f'man_{int(time.time()*1000)}', {'amc': amc, 'rates': {}, 'month': None, 'label': None}, {'subject': 'Manual entry', 'by': me()['email']})
    pv['warnings'] = ['Manual entry: rows below start from the current rates. Change what is different, then save.']
    S.hset('pending', pv['id'], pv)
    return jsonify(pv)


@app.post('/api/save')
def save():
    b = request.json
    if b.get('amc') not in BASE['amcs'] or not b.get('month') or not b.get('rates'):
        return jsonify(error='AMC, month and at least one rate are needed'), 400
    sid = b['id']
    S.hset('structures', sid, {'id': sid, 'amc': b['amc'], 'month': b['month'], 'label': b.get('label') or b['month'],
                               'partial': bool(b.get('partial')), 'rates': b['rates'], 'addedAt': time.time(), 'by': me()['email'],
                               'source': b.get('source')})
    S.hdel('pending', sid)
    return jsonify(ok=True)


@app.post('/api/skip')
def skip():
    S.hdel('pending', request.json['id'])
    return jsonify(ok=True)


@app.post('/api/remove')
def remove():
    S.hdel('structures', request.json['id'])
    return jsonify(ok=True)
