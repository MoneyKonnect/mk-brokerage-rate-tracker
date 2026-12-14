"""Brokerage rate tracker API (Flask on Vercel Python runtime)."""
import json, os, re, sys, time
from urllib.parse import urlparse
sys.path.insert(0, os.path.dirname(__file__))
from flask import Flask, request, jsonify, redirect, make_response
import _auth as A, _store as S, _gmail as G, _parser as P, _names as N

app = Flask(__name__)
BASE = json.load(open(os.path.join(os.path.dirname(__file__), '_baseline.json')))
WHITELIST = json.load(open(os.path.join(os.path.dirname(__file__), '_whitelist.json')))   # NGEN whitelist (person, 14 Dec)
WHITELIST.setdefault('uploadedAt', 1797206400)   # 14 Dec 2026; replaced by an uploaded list in the store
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
    return jsonify(baseline=BASE, whitelist=S.get('whitelist') or WHITELIST, extra=list(S.hall('structures').values()), pending=sorted(S.hall('pending').values(), key=lambda x: x.get('ts', 0)))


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


NON_MF = re.compile(r'long[- ]?short|\bsif\b|investment strateg|\baif\b|\bpms\b|portfolio management|titanium|magnum (hybrid|equity)|altiva|arthaya|sapphire|qsif|diviniti|dynasif', re.I)


def preview(pid, parsed, source):
    amc = parsed.get('amc')
    rates = parsed.get('rates') or {}
    rows, warn = [], []
    mp = N.match(amc, list(rates), existing_names(amc)) if amc else {}
    dropped = []
    for n, r in rates.items():
        if NON_MF.search(n):   # MF only: SIF / AIF / PMS rows that sit in the same PDF are left out
            dropped.append(n); continue
        rows.append({'name': n, 'match': mp.get(n), **r})
    if dropped:
        warn.append(f'Left out {len(dropped)} non-mutual-fund row(s) (SIF/AIF/PMS): ' + ', '.join(dropped[:4]) + ('…' if len(dropped) > 4 else ''))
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



# ---------- "Request" button: who to write to for a due structure (read-only Gmail lookup; the tool never sends) ----------
AMC_DOMAINS = {
    '360ONE': ['360.one'], 'ABAKKUS': ['abakkusinvest.com'], 'ABSL': ['adityabirlacapital.com'], 'AXIS': ['axismf.com'],
    'BANDHAN': ['bandhanamc.com'], 'BBNP': ['barodabnpparibasmf.in'], 'BOI': ['boimf.in'], 'CANARA': ['canararobecomf.com'],
    'DSP': ['dspim.com'], 'EDEL': ['edelweissmf.com'], 'FRANKLIN': ['franklintempleton.com'], 'HDFC': ['hdfcfund.com'],
    'HELIOS': ['helioscapital.in'], 'HSBC': ['hsbc.co.in'], 'ICICI': ['icicipruamc.com'], 'INVESCO': ['invescoindia.com'],
    'ITI': ['itiorg.com'], 'JM': ['jmfl.com'], 'KOTAK': ['kotak.com'], 'MAHINDRA': ['mahindramanulife.com'],
    'MIRAE': ['miraeasset.com', 'india.miraeasset.com'], 'MOTILAL': ['motilaloswal.com'], 'NIPPON': ['nipponindiaim.com'], 'PGIM': ['pgimindia.com'],
    'PPFAS': ['ppfas.com'], 'QUANT': ['quant.in'], 'SBI': ['sbimf.com'], 'SUNDARAM': ['sundarammutual.com'],
    'TATA': ['tataamc.com'], 'UNION': ['unionmf.com'], 'UTI': ['uti.co.in', 'utimf.com'], 'WHITEOAK': ['whiteoakinvestors.com'],
}
NOREPLY = re.compile(r'no-?reply|donotreply|do-not-reply|mailer|outreach|transactional|newsletter|maportal|gift', re.I)
SIDE = re.compile(r'(?<![a-z])(nfo|sif|qsif|dynasif|gift|altiva|annexure|invoice|pms|aif|portfolio|trail fee|long[- ]short|investment strateg\w*)(?![a-z])', re.I)
EXCL_Q = '-AIF -PMS -qsif -DynaSIF -GIFT -NFO -Altiva -Annexure -invoice -"Trail Fee"'


def _addrs(v):
    return [a.strip().strip('<>') for a in re.findall(r'[\w.+-]+@[\w.-]+', v or '')]


CONTACT_TO = {'UTI': 'rajiv.s@uti.co.in'}   # fixed To address per AMC, given by the person (14 Dec)


@app.get('/api/contact')
def contact():
    amc = request.args.get('amc', '')
    fixed = CONTACT_TO.get(amc)
    if fixed:
        try:
            got = contact_lookup(amc)
            got = got if isinstance(got, dict) else {}
        except Exception:
            got = {}
        return jsonify(to=[fixed], cc=[a for a in got.get('cc', []) if a.lower() != fixed], subject=got.get('subject', ''))
    r = contact_lookup(amc)
    return (jsonify(r[0]), r[1]) if isinstance(r, tuple) else jsonify(r)


def contact_lookup(amc):
    doms = AMC_DOMAINS.get(amc)
    if not doms:
        return {'to': [], 'cc': [], 'subject': ''}
    rt = S.get('gmail_rt')
    if not rt:
        return {'error': 'gmail_not_connected'}, 400
    tok = G.access_token(rt, A.CLIENT_ID, A.CLIENT_SECRET)
    q = '{' + ' '.join(f'from:{d} cc:{d} to:{d}' for d in doms) + '} subject:(brokerage OR commission OR remuneration OR structure) ' + EXCL_Q
    ids = G.list_ids(tok, f'label:"{LABEL}" ' + q, 25) or G.list_ids(tok, q + ' in:anywhere', 25)
    ok = lambda a: any(a.lower().endswith('@' + d) or a.lower().endswith('.' + d) for d in doms) and not NOREPLY.search(a)
    best = None
    for mid in ids:
        h = G.headers(tok, mid)
        if re.match(r'\s*fwd?:', h.get('subject', ''), re.I):   # our own forwards to other people
            continue
        frm = [a for a in _addrs(h.get('from')) if ok(a)]
        rest = [a for a in _addrs(h.get('to')) + _addrs(h.get('cc')) if ok(a)]
        if not frm and not rest:
            continue
        cand = {'to': (frm or rest)[:1], 'cc': [a for a in (frm + rest)[1:] if a not in (frm or rest)[:1]][:3], 'subject': h.get('subject', '')}
        if not SIDE.search(cand['subject']) or re.search(r'mutual fund', cand['subject'], re.I):   # never reply on an AIF / PMS / SIF-only / NFO thread
            best = cand; break
    return best or {'to': [], 'cc': [], 'subject': ''}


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



# ---------- Whitelist upload (NGEN "Compare Export" CSV); reminder to refresh it every 3 months is shown in the tool ----------
WL_PFX = [('aditya birla', 'ABSL'), ('axis', 'AXIS'), ('bandhan', 'BANDHAN'), ('baroda bnp', 'BBNP'), ('bank of india', 'BOI'),
          ('canara', 'CANARA'), ('dsp', 'DSP'), ('edelweiss', 'EDEL'), ('franklin', 'FRANKLIN'), ('templeton', 'FRANKLIN'), ('hdfc', 'HDFC'),
          ('helios', 'HELIOS'), ('hsbc', 'HSBC'), ('icici', 'ICICI'), ('invesco', 'INVESCO'), ('iti ', 'ITI'), ('jm ', 'JM'), ('kotak', 'KOTAK'),
          ('mahindra', 'MAHINDRA'), ('mirae', 'MIRAE'), ('motilal', 'MOTILAL'), ('nippon', 'NIPPON'), ('pgim', 'PGIM'), ('parag parikh', 'PPFAS'),
          ('quant', 'QUANT'), ('sbi', 'SBI'), ('sundaram', 'SUNDARAM'), ('tata', 'TATA'), ('union', 'UNION'), ('uti', 'UTI'),
          ('whiteoak', 'WHITEOAK'), ('360 one', '360ONE'), ('abakkus', 'ABAKKUS')]


@app.post('/api/whitelist')
def whitelist_upload():
    import csv, io, difflib
    f = request.files.get('file')
    if not f:
        return jsonify(error='Choose the NGEN CSV file first.'), 400
    text = f.read().decode('utf-8-sig', 'ignore')
    rows = list(csv.reader(io.StringIO(text)))
    hi = next((i for i, r in enumerate(rows) if any(c.strip().lower() == 'fund name' for c in r)), None)
    if hi is None:
        return jsonify(error='This does not look like an NGEN export: no "Fund Name" column.'), 400
    fc = [c.strip().lower() for c in rows[hi]].index('fund name')
    ac = next((i for i, c in enumerate(rows[hi]) if c.strip().lower() == 'amficode'), None)
    out, miss = {}, []
    cur = S.get('whitelist') or WHITELIST   # earlier matches (incl. hand-checked ones) win
    prev = {}
    for c_, xs in cur.get('schemes', {}).items():
        for x in xs:
            for k in (x.get('amfi'), x.get('ngen')):
                if k:
                    prev[k] = (c_, x['name'])
    for r in rows[hi + 1:]:
        if len(r) <= fc or not r[fc].strip():
            continue
        fn = r[fc].strip()
        clean = re.sub(r'\s*[-–]?\s*(regular|reg)\b.*$', '', fn, flags=re.I)
        clean = re.sub(r'\s*\((g|growth)\)\s*$', '', clean, flags=re.I).strip(' -')
        clean = re.sub(r'^icici pru\b(?!dential)', 'ICICI Prudential', clean, flags=re.I)
        amc = next((c for p_, c in WL_PFX if (clean.lower() + ' ').startswith(p_)), None)
        hit = None
        amfi = r[ac].strip() if ac is not None and ac < len(r) else ''
        if prev.get(amfi) or prev.get(fn):
            amc, hit = prev.get(amfi) or prev.get(fn)
        elif amc and amc in BASE['amcs']:
            ex = existing_names(amc)
            hit = N.match(amc, [clean], ex).get(clean)
            if not hit:
                ks = {N.kk(amc, e): e for e in ex}
                best = difflib.get_close_matches(N.kk(amc, clean), list(ks), n=1, cutoff=0.8)
                hit = ks[best[0]] if best else None
        if hit:
            out.setdefault(amc, []).append({'name': hit, 'amfi': amfi, 'ngen': fn})
        else:
            miss.append(fn)
    if not out:
        return jsonify(error='No scheme in this file matched the tracker.', unmatched=miss), 400
    wl = {'source': f'NGEN export ({f.filename})', 'schemes': out, 'uploadedAt': time.time(), 'by': me()['email'], 'unmatched': miss}
    S.put('whitelist', wl)
    return jsonify(matched=sum(len(v) for v in out.values()), unmatched=miss)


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
