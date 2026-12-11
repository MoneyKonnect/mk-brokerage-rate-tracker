"""Google sign-in limited to one email domain, with a signed session cookie."""
import base64, hashlib, hmac, json, os, time, secrets
from urllib.parse import urlencode
import requests

CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '')
CLIENT_SECRET = os.environ.get('GOOGLE_CLIENT_SECRET', '')
SECRET = os.environ.get('SESSION_SECRET', '')
DOMAIN = os.environ.get('ALLOWED_DOMAIN', 'moneykonnect.in').lower()
GMAIL_ACCOUNT = os.environ.get('GMAIL_ACCOUNT', 'info@moneykonnect.in').lower()
GMAIL_SCOPE = 'https://www.googleapis.com/auth/gmail.readonly'


def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip('=')


def _unb64(s):
    return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))


def sign(data, ttl=60 * 60 * 24 * 7):
    body = _b64(json.dumps({**data, 'exp': int(time.time()) + ttl}).encode())
    sig = _b64(hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).digest())
    return body + '.' + sig


def verify(token):
    try:
        body, sig = token.split('.')
        good = _b64(hmac.new(SECRET.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(sig, good):
            return None
        data = json.loads(_unb64(body))
        return data if data.get('exp', 0) > time.time() else None
    except Exception:
        return None


def login_url(redirect_uri, state, gmail=False):
    q = {'client_id': CLIENT_ID, 'redirect_uri': redirect_uri, 'response_type': 'code', 'state': state,
         'scope': 'openid email' + (' ' + GMAIL_SCOPE if gmail else ''), 'hd': DOMAIN}
    if gmail:
        q.update({'access_type': 'offline', 'prompt': 'consent', 'login_hint': GMAIL_ACCOUNT})
    return 'https://accounts.google.com/o/oauth2/v2/auth?' + urlencode(q)


def exchange(code, redirect_uri):
    r = requests.post('https://oauth2.googleapis.com/token', data={
        'code': code, 'client_id': CLIENT_ID, 'client_secret': CLIENT_SECRET,
        'redirect_uri': redirect_uri, 'grant_type': 'authorization_code'}, timeout=15)
    r.raise_for_status()
    tok = r.json()
    # id_token comes straight from Google's token endpoint over TLS, so its claims can be read directly
    claims = json.loads(_unb64(tok['id_token'].split('.')[1]))
    return tok, claims


def allowed(claims):
    email = (claims.get('email') or '').lower()
    return claims.get('email_verified') and email.endswith('@' + DOMAIN) and claims.get('hd', '').lower() == DOMAIN


def new_state():
    return secrets.token_urlsafe(16)
