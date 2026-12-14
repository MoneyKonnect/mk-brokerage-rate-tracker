"""Read-only Gmail access for the info@ mailbox, using the refresh token saved when info@ connected Gmail."""
import base64, re
import requests

API = 'https://gmail.googleapis.com/gmail/v1/users/me'


def access_token(refresh_token, client_id, client_secret):
    r = requests.post('https://oauth2.googleapis.com/token', data={
        'refresh_token': refresh_token, 'client_id': client_id, 'client_secret': client_secret,
        'grant_type': 'refresh_token'}, timeout=15)
    r.raise_for_status()
    return r.json()['access_token']


def _get(tok, path, **params):
    r = requests.get(API + path, headers={'Authorization': 'Bearer ' + tok}, params=params, timeout=30)
    r.raise_for_status()
    return r.json()


def list_ids(tok, query, limit=50):
    j = _get(tok, '/messages', q=query, maxResults=limit)
    return [m['id'] for m in j.get('messages', [])]


def _walk(part, out):
    if part.get('filename') and part.get('body', {}).get('attachmentId'):
        out['att'].append((part['filename'], part.get('mimeType', ''), part['body']['attachmentId']))
    elif part.get('mimeType') == 'text/plain' and part.get('body', {}).get('data'):
        out['text'] += base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', 'ignore')
    elif part.get('mimeType') == 'text/html' and part.get('body', {}).get('data'):
        html = base64.urlsafe_b64decode(part['body']['data']).decode('utf-8', 'ignore')
        out['raw'] += html
        if out['text']:
            return
        html = re.sub(r'</(tr|p|div|br)>', '\n', html, flags=re.I)
        html = re.sub(r'</t[dh]>', '  ', html, flags=re.I)
        out['html'] += re.sub(r'<[^>]+>', '', html)
    for p in part.get('parts', []) or []:
        _walk(p, out)


def message(tok, mid):
    j = _get(tok, '/messages/' + mid, format='full')
    hdr = {h['name'].lower(): h['value'] for h in j['payload'].get('headers', [])}
    out = {'att': [], 'text': '', 'html': '', 'raw': ''}
    _walk(j['payload'], out)
    return {'id': mid, 'subject': hdr.get('subject', ''), 'from': hdr.get('from', ''), 'date': hdr.get('date', ''),
            'internalDate': int(j.get('internalDate', 0)), 'attachments': out['att'],
            'text': out['text'] or out['html'], 'html': out['raw']}


def attachment(tok, mid, att_id):
    j = _get(tok, f'/messages/{mid}/attachments/{att_id}')
    return base64.urlsafe_b64decode(j['data'])


def headers(tok, mid):
    """Only the address and subject headers of one message (metadata, no body)."""
    r = requests.get(API + '/messages/' + mid, headers={'Authorization': 'Bearer ' + tok}, timeout=30,
                     params=[('format', 'metadata')] + [('metadataHeaders', h) for h in ('From', 'To', 'Cc', 'Subject', 'Date')])
    r.raise_for_status()
    j = r.json()
    return {h['name'].lower(): h['value'] for h in j.get('payload', {}).get('headers', [])} | {'internalDate': int(j.get('internalDate', 0))}
