#!/usr/bin/env python3
"""Poly Pizza per Spoke: tiene la chiave API sul server e conserva i modelli usati.
/pizza/search.json?s=PAROLE,CATEGORIA   elenco nel formato "asset manifest" di Spoke
/pizza/m/<id>.glb                       il modello, scaricato una volta e poi servito da qui
/pizza/t/<id>.webp                      l'anteprima: Spoke accetta immagini solo dal proprio dominio"""
import json, os, re, shutil, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = open(os.path.join(os.environ['CREDENTIALS_DIRECTORY'], 'key')).read().strip()
CACHE = os.environ['STATE_DIRECTORY']
CATEGORIES = ['Cibo', 'Oggetti sparsi', 'Armi', 'Trasporti', 'Arredi', 'Oggetti', 'Natura', 'Animali', 'Edifici', 'Persone', 'Scene', 'Altro']
UA = 'hubs-assets/1.0'
searches, calls, lock = {}, [], threading.Lock()


def fetch(url, headers, limit):
    with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': UA, **headers}), timeout=30) as r:
        data = r.read(limit + 1)
    if len(data) > limit:
        raise ValueError('troppo grande')
    return data


def search(words, category):
    key = (words, category)
    now = time.time()
    with lock:
        if key in searches and now - searches[key][0] < 3600:
            return searches[key][1]
        calls[:] = [t for t in calls if now - t < 60]
        if len(calls) >= 30:                       # per non consumare la chiave
            raise OverflowError
        calls.append(now)
    query = {'Limit': 32}
    if category != '':
        query['Category'] = int(category)
    elif not words:
        query['Category'] = 4
    path = '/' + urllib.parse.quote(words, safe='') if words else ''
    found = json.loads(fetch(f'https://api.poly.pizza/v1.1/search{path}?{urllib.parse.urlencode(query)}', {'x-auth-token': KEY}, 2_000_000))
    assets = []
    for m in found.get('results', []):
        uid = re.fullmatch(r'https://static\.poly\.pizza/([0-9a-f-]{36})\.glb', m.get('Download', ''))
        if not uid:
            continue
        creator = (m.get('Creator') or {}).get('Username', '?')
        thumb = re.fullmatch(r'https://static\.poly\.pizza/([0-9a-f-]{36})\.webp', m.get('Thumbnail', ''))
        assets.append({'id': f'/pizza/t/{thumb.group(1)}.webp' if thumb else uid.group(1), 'label': f"{m.get('Title', '?')} - {creator} ({m.get('Licence', '?')})",
                       'url': f'm/{uid.group(1)}.glb', 'type': 'Model', 'tags': []})
    manifest = {'name': 'Poly Pizza', 'searchPlaceholder': 'Cerca su Poly Pizza (in inglese)...', 'assets': assets,
                'tags': [{'label': name, 'value': str(i)} for i, name in enumerate(CATEGORIES)]}
    with lock:
        if len(searches) > 500:
            searches.clear()
        searches[key] = (now, manifest)
    return manifest


def used():
    total = 0
    for e in os.scandir(CACHE):
        try:
            total += e.stat().st_size
        except FileNotFoundError:        # temporaneo di un altro scaricamento, gia' rinominato
            pass
    return total


def cached(uid, ext='glb'):
    path = f'{CACHE}/{uid}.{ext}'
    if not os.path.exists(path):
        data = fetch(f'https://static.poly.pizza/{uid}.{ext}', {}, 30_000_000)
        if not (data[:4] == b'glTF' if ext == 'glb' else data[:4] == b'RIFF' and data[8:12] == b'WEBP'):
            raise ValueError('contenuto inatteso')
        if used() + len(data) > 2_000_000_000 or shutil.disk_usage(CACHE).free < 10_000_000_000:
            raise ValueError('spazio esaurito')
        tmp = f'{path}.{threading.get_ident()}'
        with open(tmp, 'wb') as f:
            f.write(data)
        os.replace(tmp, path)
    with open(path, 'rb') as f:
        return f.read()


class Handler(BaseHTTPRequestHandler):
    timeout = 60

    def reply(self, code, data, ctype, cache, body=True):
        self.send_response(code)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(len(data))), ('Cache-Control', cache),
                     ('Access-Control-Allow-Origin', '*'), ('X-Content-Type-Options', 'nosniff')):
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(data)

    def do_GET(self, body=True):
        url = urllib.parse.urlsplit(self.path)
        try:
            m = re.fullmatch(r'/pizza/m/([0-9a-f-]{36})\.glb', url.path)
            if m:
                return self.reply(200, cached(m.group(1)), 'model/gltf-binary', 'public, max-age=31536000', body)
            m = re.fullmatch(r'/pizza/t/([0-9a-f-]{36})\.webp', url.path)
            if m:
                return self.reply(200, cached(m.group(1), 'webp'), 'image/webp', 'public, max-age=31536000', body)
            if url.path == '/pizza/search.json':
                words, _, category = urllib.parse.parse_qs(url.query).get('s', [','])[0].rpartition(',')
                if category not in [''] + [str(i) for i in range(len(CATEGORIES))]:
                    category = ''
                data = json.dumps(search(words.strip()[:60], category)).encode()
                return self.reply(200, data, 'application/json', 'no-store', body)
            self.reply(404, b'non trovato', 'text/plain', 'no-store', body)
        except OverflowError:
            self.reply(429, b'troppe ricerche, riprova tra un minuto', 'text/plain', 'no-store', body)
        except Exception as e:
            print('errore:', type(e).__name__, e, flush=True)
            self.reply(502, b'Poly Pizza non disponibile', 'text/plain', 'no-store', body)

    def do_HEAD(self):                              # Hubs controlla cosi' il tipo di un indirizzo
        self.do_GET(body=False)

    def log_message(self, fmt, *a):
        print(self.command, self.path[:150], a[1] if len(a) > 1 else '', flush=True)


ThreadingHTTPServer(('127.0.0.1', 9413), Handler).serve_forever()
