#!/usr/bin/env python3
"""Fornitori per Spoke: Wikimedia Commons, Openverse, Poly Haven (senza chiave) e, con chiave, Pixabay, Freesound e GIPHY (le GIF non vengono salvate).
Spoke accetta file solo dal proprio dominio: si scaricano qui (e si conservano).
/media/<fornitore>/search.json?s=PAROLE,CATEGORIA    elenco nel formato "asset manifest"
/media/f/<nome>                                      file trovato da una ricerca
/media/haven/<id>/<percorso>                         modello di Poly Haven e le sue texture"""
import hashlib, html, ipaddress, json, os, re, shutil, socket, threading, time, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CACHE = os.environ['STATE_DIRECTORY']
UA = 'hubs-assets/1.0'
MAX_FILE, MAX_CACHE = 80_000_000, 4_000_000_000
TYPES = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/gif': 'gif', 'image/webp': 'webp', 'video/webm': 'webm',
         'video/mp4': 'mp4', 'audio/mpeg': 'mp3', 'audio/ogg': 'ogg', 'audio/wav': 'wav',
         'model/gltf+json': 'gltf', 'application/octet-stream': 'bin'}
MIME = {v: k for k, v in TYPES.items()}
memo, calls, lock = {}, [], threading.Lock()


def public(url):
    """Solo https verso indirizzi pubblici: nessuna richiesta verso il server stesso o la rete interna."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != 'https' or not u.hostname:
        raise ValueError('indirizzo non ammesso')
    for info in socket.getaddrinfo(u.hostname, u.port or 443):
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise ValueError('indirizzo non pubblico')
    return url


class Redirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


opener = urllib.request.build_opener(Redirects)


wikimedia = threading.Semaphore(2)      # Wikimedia rifiuta le raffiche di richieste


def request(url, headers={}):
    req = urllib.request.Request(public(url), headers={'User-Agent': UA, 'Accept': 'application/json, */*', **headers})
    slow = (urllib.parse.urlsplit(url).hostname or '').endswith('.wikimedia.org')
    for attempt in range(2):
        try:
            if not slow:
                return opener.open(req, timeout=60)
            with wikimedia:
                return opener.open(req, timeout=60)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 1:       # un solo nuovo tentativo: insistere peggiora il blocco
                raise
            time.sleep(5)


def api(url, keep=3600, headers={}):
    now = time.time()
    with lock:
        if url in memo and now - memo[url][0] < keep:
            return memo[url][1]
        calls[:] = [t for t in calls if now - t < 60]
        if len(calls) >= 40:
            raise OverflowError
        calls.append(now)
    with request(url, headers) as r:
        data = json.loads(r.read(20_000_000))
    with lock:
        if len(memo) > 300:
            memo.clear()
        memo[url] = (now, data)
    return data


def write(path, text):
    tmp = f'{path}.{threading.get_ident()}'
    with open(tmp, 'w') as f:
        f.write(text)
    os.replace(tmp, path)


def register(url, ext):
    name = f'{hashlib.sha256(url.encode()).hexdigest()[:32]}.{ext}'
    if not os.path.exists(f'{CACHE}/{name}.url'):
        write(f'{CACHE}/{name}.url', url)
    return name


def used():
    total = 0
    for e in os.scandir(CACHE):
        try:
            total += e.stat().st_size
        except FileNotFoundError:
            pass
    return total


def download(name):
    path = f'{CACHE}/{name}'
    if not os.path.exists(path):
        with open(f'{path}.url') as f:
            url = f.read()
        if used() > MAX_CACHE or shutil.disk_usage(CACHE).free < 10_000_000_000:
            raise ValueError('spazio esaurito')
        tmp, size = f'{path}.{threading.get_ident()}', 0
        try:
            with request(url) as r, open(tmp, 'wb') as f:
                if r.headers.get_content_type() == 'text/html':
                    raise ValueError('pagina web al posto del file')
                while chunk := r.read(262144):
                    size += len(chunk)
                    if size > MAX_FILE:
                        raise ValueError('file troppo grande')
                    f.write(chunk)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
    return path


def plain(value):
    return html.unescape(re.sub(r'<[^>]+>', '', str(value or ''))).strip()


def asset(kind, label, url, ext, thumb=None):
    name = register(url, ext)
    ident = f'/media/f/{register(thumb, "jpg")}' if thumb else name
    return {'id': ident, 'label': label[:120], 'url': f'/media/f/{name}', 'type': kind, 'tags': []}


def commons(kind, words):
    ftype = {'Image': 'bitmap', 'Video': 'video', 'Audio': 'audio'}[kind]
    words = words or {'Image': 'painting', 'Video': 'nature', 'Audio': 'birds'}[kind]
    prop, p = ('imageinfo', 'ii') if kind == 'Image' else ('videoinfo', 'vi')
    query = {'action': 'query', 'format': 'json', 'generator': 'search', 'gsrsearch': f'{words} filetype:{ftype}',
             'gsrnamespace': 6, 'gsrlimit': 32, 'prop': prop,
             p + 'prop': 'url|mime|size|extmetadata' + ('|derivatives' if p == 'vi' else ''), p + 'urlwidth': 1280 if kind == 'Image' else 250}
    pages = api('https://commons.wikimedia.org/w/api.php?' + urllib.parse.urlencode(query)).get('query', {}).get('pages', {})
    found = []
    for page in sorted(pages.values(), key=lambda x: x.get('index', 0)):
        info = (page.get(prop) or [{}])[0]
        meta = info.get('extmetadata', {})
        who = plain(meta.get('Artist', {}).get('value'))[:40] or '?'
        label = f"{page['title'][5:].rsplit('.', 1)[0][:50]} - {who} ({plain(meta.get('LicenseShortName', {}).get('value')) or '?'})"
        thumb = info.get('thumburl')
        if kind == 'Image':
            ext = TYPES.get(info.get('mime'))
            url = thumb or info.get('url')
            if ext in ('jpg', 'png', 'gif', 'webp') or (url and info.get('mime') == 'image/tiff'):
                small = url.replace('/1280px-', '/250px-') if '/1280px-' in url else url
                found.append(asset(kind, label, url, ext or 'jpg', small))
            continue
        options = []
        for d in info.get('derivatives', []):
            mime = d.get('type', '').split(';')[0]
            if (kind == 'Video' and mime in ('video/webm', 'video/mp4')) or (kind == 'Audio' and mime == 'audio/mpeg'):
                options.append((abs((d.get('height') or 480) - 480), d['src'], TYPES[mime]))
        # il file originale e' preferito: quelli convertiti vengono spesso rifiutati ai programmi
        original = TYPES.get({'application/ogg': 'audio/ogg', 'audio/x-wav': 'audio/wav'}.get(info.get('mime'), info.get('mime')))
        playable = ('webm', 'mp4') if kind == 'Video' else ('mp3', 'ogg', 'wav')
        if original in playable and info.get('size', MAX_FILE) < 30_000_000:
            options.append((-1, info['url'], original))
        if options:
            _, url, ext = min(options)
            found.append(asset(kind, label, url, ext, thumb if kind == 'Video' else None))
    return found


def openverse(words):
    query = {'q': words or 'art', 'page_size': 20, 'format': 'json'}
    found = []
    for r in api('https://api.openverse.org/v1/images/?' + urllib.parse.urlencode(query)).get('results', []):
        ext = {'jpg': 'jpg', 'jpeg': 'jpg', 'png': 'png', 'gif': 'gif', 'webp': 'webp'}.get(
            (r.get('filetype') or r['url'].rsplit('.', 1)[-1]).lower())
        if ext and r['url'].startswith('https://'):
            licence = f"CC {r.get('license', '').upper()} {r.get('license_version') or ''}".strip()
            found.append(asset('Image', f"{plain(r.get('title'))[:50]} - {plain(r.get('creator'))[:40] or '?'} ({licence})",
                               r['url'], ext, r.get('thumbnail')))
    return found


def secret(name):
    with open(os.path.join(os.environ['CREDENTIALS_DIRECTORY'], name)) as f:
        return f.read().strip()


def freesound(words):
    query = {'query': words or 'ambience', 'page_size': 32, 'fields': 'id,name,username,license,previews,images'}
    # la chiave viaggia in un'intestazione, che non segue gli eventuali rinvii verso i file
    found = []
    for r in api('https://freesound.org/apiv2/search/text/?' + urllib.parse.urlencode(query),
                 headers={'Authorization': 'Token ' + secret('freesound')}).get('results', []):
        url = (r.get('previews') or {}).get('preview-hq-mp3')
        if url:
            m = re.search(r'licenses/([a-z+-]+)|publicdomain/zero', r.get('license', ''))
            licence = 'CC0' if m and not m.group(1) else f'CC {m.group(1).upper()}' if m else '?'
            found.append(asset('Audio', f"{r.get('name', r['id'])[:50]} - {r.get('username', '?')} ({licence})",
                               url, 'mp3', (r.get('images') or {}).get('waveform_m')))
    return found


def giphy(words):
    query = {'api_key': secret('giphy'), 'limit': 25, 'rating': 'g'}
    if words:
        query['q'] = words
    base = 'https://api.giphy.com/v1/gifs/' + ('search' if words else 'trending')
    relay = f"https://{os.environ['CORS_HOST']}/"
    found = []
    # le condizioni di GIPHY non permettono copie: le GIF passano dal relay di Hubs senza essere salvate
    for g in api(base + '?' + urllib.parse.urlencode(query)).get('data', []):
        images = g.get('images', {})
        options = [(int(i.get('size') or 0), i['url']) for i in (images.get('original'), images.get('downsized_medium')) if i and i.get('url')]
        still = (images.get('fixed_width_still') or {}).get('url')
        if options and still:
            found.append({'id': relay + still, 'label': f"{g.get('title') or g['id']} - {g.get('username') or 'GIPHY'}"[:120],
                          'url': min(options)[1], 'type': 'Image', 'tags': []})
    return found


def pixabay(kind, words):
    key = secret('pixabay')
    query = {'key': key, 'q': words or 'nature', 'per_page': 32, 'safesearch': 'true'}
    base = 'https://pixabay.com/api/' + ('videos/' if kind == 'Video' else '')
    found = []
    # le condizioni di Pixabay chiedono di conservare le risposte per 24 ore e di non collegare i file al loro sito
    for h in api(base + '?' + urllib.parse.urlencode(query), 86400).get('hits', []):
        label = f"{h.get('tags') or h.get('name') or h['id']} - {h.get('user', '?')} (Pixabay)"
        if kind == 'Image':
            url = h.get('largeImageURL')
            if url:
                ext = url.rsplit('.', 1)[-1].lower()
                found.append(asset(kind, label, url, ext if ext in ('jpg', 'png') else 'jpg', h.get('previewURL')))
        else:
            v = h.get('videos', {}).get('tiny') or {}
            if v.get('url'):
                found.append(asset(kind, label, v['url'], 'mp4', v.get('thumbnail')))
    return found


HAVEN = ['furniture', 'props', 'nature', 'decorative', 'electronics', 'food', 'industrial', 'vehicles']


def haven(words, category):
    everything = api('https://api.polyhaven.com/assets?t=models', 86400)
    want = HAVEN[int(category)] if category else ''
    hits = []
    for ident, a in everything.items():
        text = ' '.join([ident, a.get('name', '')] + a.get('categories', []) + a.get('tags', [])).lower()
        if all(w in text for w in words.lower().split()) and want in text:
            hits.append((-a.get('download_count', 0), ident, a))
    found = []
    for _, ident, a in sorted(hits, key=lambda h: h[:2])[:32]:
        thumb = register(f'https://cdn.polyhaven.com/asset_img/thumbs/{ident}.png?width=256&height=256', 'png')
        found.append({'id': f'/media/f/{thumb}', 'label': f"{a.get('name', ident)} - {', '.join(a.get('authors', {}))[:40]} (CC0)",
                      'url': f'/media/haven/{ident}/model.gltf', 'type': 'Model', 'tags': []})
    return found


def haven_file(ident, rel):
    index = f'{CACHE}/haven-{ident}.json'
    if not os.path.exists(index):
        g = api(f'https://api.polyhaven.com/files/{ident}')['gltf']['1k']['gltf']
        files = {'model.gltf': register(g['url'], 'gltf')}
        for path, f in g.get('include', {}).items():
            files[path] = register(f['url'], path.rsplit('.', 1)[-1].lower())
        write(index, json.dumps(files))
    with open(index) as f:
        return download(json.load(f)[rel])


PROVIDERS = {'commons-images': lambda w, c: commons('Image', w), 'commons-video': lambda w, c: commons('Video', w),
             'commons-audio': lambda w, c: commons('Audio', w), 'openverse': lambda w, c: openverse(w), 'haven': haven,
             'pixabay-images': lambda w, c: pixabay('Image', w), 'pixabay-video': lambda w, c: pixabay('Video', w),
             'freesound': lambda w, c: freesound(w),
             'giphy': lambda w, c: giphy(w)}


class Handler(BaseHTTPRequestHandler):
    timeout = 120

    def head(self, code, ctype, length, cache, extra=()):
        self.send_response(code)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(length)), ('Cache-Control', cache),
                     ('Access-Control-Allow-Origin', '*'), ('X-Content-Type-Options', 'nosniff'), *extra):
            self.send_header(k, v)
        self.end_headers()

    def file(self, path, name, body):
        size = os.path.getsize(path)
        start, end, code, extra = 0, size - 1, 200, [('Accept-Ranges', 'bytes')]
        m = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers.get('Range', ''))
        if m and (m.group(1) or m.group(2)):          # video e audio chiedono pezzi del file
            if m.group(1):
                start, end = int(m.group(1)), min(int(m.group(2) or size - 1), size - 1)
            else:
                start = max(0, size - int(m.group(2)))
            if start > end:
                return self.head(416, 'text/plain', 0, 'no-store', [('Content-Range', f'bytes */{size}')])
            code = 206
            extra.append(('Content-Range', f'bytes {start}-{end}/{size}'))
        with open(path, 'rb') as f:
            ctype = MIME.get(name.rsplit('.', 1)[-1].lower(), 'application/octet-stream')
            if name.endswith(('.jpg', '.png')):       # le miniature possono avere un formato diverso dal nome
                magic = f.read(12)
                ctype = 'image/png' if magic[:4] == b'\x89PNG' else 'image/webp' if magic[8:12] == b'WEBP' else 'image/gif' if magic[:3] == b'GIF' else 'image/jpeg'
            self.head(code, ctype, end - start + 1, 'public, max-age=31536000', extra)
            f.seek(start)
            left = end - start + 1
            while body and left > 0:
                chunk = f.read(min(262144, left))
                self.wfile.write(chunk)
                left -= len(chunk)

    def do_GET(self, body=True):
        url = urllib.parse.urlsplit(self.path)
        try:
            if m := re.fullmatch(r'/media/f/([0-9a-f]{32}\.[a-z0-9]{2,5})', url.path):
                return self.file(download(m.group(1)), m.group(1), body)
            if m := re.fullmatch(r'/media/haven/([A-Za-z0-9_]+)/((?:textures/)?[A-Za-z0-9_.-]+)', url.path):
                return self.file(haven_file(m.group(1), m.group(2)), m.group(2), body)
            if (m := re.fullmatch(r'/media/([a-z-]+)/search\.json', url.path)) and m.group(1) in PROVIDERS:
                words, _, category = urllib.parse.parse_qs(url.query).get('s', [','])[0].rpartition(',')
                category = category if category in [str(i) for i in range(len(HAVEN))] else ''
                data = json.dumps({'assets': PROVIDERS[m.group(1)](words.strip()[:60], category), 'tags': []}).encode()
                self.head(200, 'application/json', len(data), 'no-store')
                if body:
                    self.wfile.write(data)
                return
            self.head(404, 'text/plain', 0, 'no-store')
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            print('errore:', url.path[:80], type(e).__name__, str(e)[:150], flush=True)
            self.head(429 if isinstance(e, OverflowError) else 502, 'text/plain', 0, 'no-store')

    def do_HEAD(self):
        self.do_GET(body=False)

    def log_message(self, *a):
        pass


ThreadingHTTPServer.request_queue_size = 64
ThreadingHTTPServer(('127.0.0.1', 9414), Handler).serve_forever()
