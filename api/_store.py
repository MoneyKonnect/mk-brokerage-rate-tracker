"""Tiny key-value store on Upstash Redis (free tier, added from the Vercel Marketplace).
Vercel sets KV_REST_API_URL / KV_REST_API_TOKEN (or UPSTASH_REDIS_REST_URL / _TOKEN)."""
import json, os
import requests

URL = os.environ.get('KV_REST_API_URL') or os.environ.get('UPSTASH_REDIS_REST_URL')
TOKEN = os.environ.get('KV_REST_API_TOKEN') or os.environ.get('UPSTASH_REDIS_REST_TOKEN')


def _cmd(*args):
    r = requests.post(URL, headers={'Authorization': f'Bearer {TOKEN}'}, json=list(args), timeout=15)
    r.raise_for_status()
    return r.json().get('result')


def get(key, default=None):
    v = _cmd('GET', 'bkg:' + key)
    return json.loads(v) if v else default


def put(key, value):
    _cmd('SET', 'bkg:' + key, json.dumps(value, separators=(',', ':')))


def hset(key, field, value):
    _cmd('HSET', 'bkg:' + key, field, json.dumps(value, separators=(',', ':')))


def hdel(key, field):
    _cmd('HDEL', 'bkg:' + key, field)


def hall(key):
    v = _cmd('HGETALL', 'bkg:' + key) or []
    return {v[i]: json.loads(v[i + 1]) for i in range(0, len(v), 2)}
