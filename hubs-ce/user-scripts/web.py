#!/usr/bin/env python3
"""Pagina /script: scrivere script, e per gli admin approvarli. Non esegue nulla."""
import base64, glob, hashlib, json, math, os, re, secrets, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HUBS = os.environ['HUBS_URL']
DIR = '/var/lib/hubs-scripts/scripts'
LOGS = '/var/lib/hubs-scripts/logs'
COPIES = '/var/www/hubs-oggetti'
TYPES = {'model/gltf-binary': 'glb', 'image/png': 'png', 'image/jpeg': 'jpg', 'image/gif': 'gif', 'image/webp': 'webp',
         'video/mp4': 'mp4', 'video/webm': 'webm', 'audio/mpeg': 'mp3', 'application/pdf': 'pdf'}
MAX_PER_USER, MAX_TOTAL, MAX_CODE = 10, 500, 20_000
lock = threading.Lock()


def digest(room, code, lang='python', obj=None):
    # l'approvazione vale per questa stanza, questo testo, questo linguaggio e questo oggetto
    head = room if lang == 'python' else f'{lang}:{room}'
    if obj:
        head += ' ' + json.dumps(obj, sort_keys=True)
    return hashlib.sha256(f'{head}\n{code}'.encode()).hexdigest()


def hubs(path, token):
    req = urllib.request.Request(HUBS + path, headers={'Authorization': 'Bearer ' + token})
    return urllib.request.urlopen(req, timeout=15)


def identify(token):
    """Chi e': Hubs accetta la ricerca delle 'proprie stanze' solo se il token e' valido e l'id e' il suo."""
    part = token.split('.')[1]
    account = str(int(json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))['sub']))
    rooms, cursor = {}, '1'
    for _ in range(5):
        r = json.load(hubs(f'/api/v1/media/search?source=rooms&filter=created&user={account}&cursor={cursor}', token))
        rooms.update({e['id']: e.get('name') or e['id'] for e in r['entries']})
        cursor = r['meta'].get('next_cursor')
        if not cursor:
            break
    try:
        hubs('/api/postgrest/accounts?limit=0', token).close()
        admin = True
    except urllib.error.HTTPError:
        admin = False
    return {'account': account, 'admin': admin, 'rooms': rooms}


def load():
    found = {}
    for path in glob.glob(f'{DIR}/*.json'):
        with open(path) as f:
            found[os.path.basename(path)[:-5]] = json.load(f)
    return found


def store(sid, d):
    tmp = f'{DIR}/{sid}.tmp'
    with open(tmp, 'w') as f:
        json.dump(d, f)
    os.replace(tmp, f'{DIR}/{sid}.json')


def permanent(src):
    """I file caricati in Hubs scadono: se ne tiene una copia. Solo dal proprio server."""
    if not re.fullmatch(re.escape(HUBS) + r'/files/[0-9a-f-]{36}\.[a-z0-9]{1,5}(\?token=[0-9a-f]+)?', src):
        return src
    with urllib.request.urlopen(src, timeout=30) as r:
        ext = TYPES.get(r.headers.get_content_type())
        data = r.read(25_000_001)
    if not ext or len(data) > 25_000_000:
        raise ValueError('file non supportato o piu\' grande di 25 MB')
    name = f'{hashlib.sha256(data).hexdigest()[:32]}.{ext}'
    used = sum(e.stat().st_size for e in os.scandir(COPIES))
    if not os.path.exists(f'{COPIES}/{name}'):
        if used + len(data) > 1_000_000_000:
            raise ValueError('spazio per gli oggetti esaurito')
        with open(f'{COPIES}/{name}', 'wb') as f:
            f.write(data)
        os.chmod(f'{COPIES}/{name}', 0o644)
    return f'{HUBS}/oggetti/{name}'


def target(o):
    if o is None:
        return None
    def triple(v, low, high):
        x, y, z = (round(float(a), 3) for a in v)
        assert all(math.isfinite(a) and low <= a <= high for a in (x, y, z))
        return [x, y, z]
    src = str(o['src'])
    assert src.startswith('https://') and len(src) < 1000
    return {'src': permanent(src), 'position': triple(o['position'], -1000, 1000),
            'rotation': triple(o['rotation'], -360, 360), 'scale': triple(o['scale'], 0.01, 20)}


def view(sid, d):
    try:
        with open(f'{LOGS}/{sid}.log') as f:
            tail = f.read()[-2000:]
    except OSError:
        tail = ''
    lang = d.get('lang', 'python')
    mark = digest(d['room'], d['code'], lang, d.get('object'))
    return {'id': sid, 'object': d.get('object'), 'lang': lang, 'room': d['room'], 'room_name': d['room_name'], 'code': d['code'], 'author': d['author'],
            'approved': d.get('approved') == mark, 'hash': mark, 'log': tail}


def action(me, m):
    kind, sid = m.get('action'), str(m.get('id') or '')
    scripts = load()
    d = scripts.get(sid)
    mine = d and d['owner'] == me['account']
    if kind == 'save':
        room, code, lang = str(m.get('room', '')), str(m.get('code', '')), m.get('lang', 'python')
        if lang not in ('python', 'lua'):
            return 400, 'Linguaggio non valido.'
        if sid and not mine:
            return 403, 'Puoi modificare solo i tuoi script.'
        if not re.fullmatch(r'[A-Za-z0-9]{7}', room) or (room not in me['rooms'] and not me['admin']):
            return 403, 'Puoi usare solo le stanze create da te.'
        if not code.strip() or len(code) > MAX_CODE:
            return 400, 'Script vuoto o troppo lungo.'
        if not sid:
            if len(scripts) >= MAX_TOTAL or sum(s['owner'] == me['account'] for s in scripts.values()) >= MAX_PER_USER:
                return 403, f'Limite raggiunto ({MAX_PER_USER} script a testa).'
            sid = secrets.token_hex(6)
        try:
            # modificando uno script il suo oggetto resta quello
            obj = target(m.get('object')) or (d or {}).get('object')
        except ValueError as e:
            return 400, f'Oggetto non accettato: {e}'
        store(sid, {'owner': me['account'], 'author': str(m.get('author', ''))[:60], 'room': room, 'lang': lang, 'object': obj,
                    'room_name': me['rooms'].get(room, room), 'code': code, 'approved': None})
        return 200, 'Salvato. In attesa di approvazione.'
    if not d:
        return 404, 'Script inesistente.'
    if kind == 'delete' and (mine or me['admin']):
        os.remove(f'{DIR}/{sid}.json')
        return 200, 'Eliminato.'
    if kind == 'stop' and (mine or me['admin']):
        store(sid, {**d, 'approved': None})
        return 200, 'Fermato.'
    if kind == 'approve' and me['admin']:
        # si approva esattamente il testo che l'admin ha visto
        if m.get('hash') != digest(d['room'], d['code'], d.get('lang', 'python'), d.get('object')):
            return 409, "Lo script e' cambiato: ricarica e rileggi."
        store(sid, {**d, 'approved': m['hash']})
        return 200, 'Approvato: parte tra pochi secondi.'
    return 403, 'Non permesso.'


PAGE = r'''<!doctype html><html lang="it"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Script</title>
<style>body{font:15px system-ui;background:#2b2530;color:#f4ead5;max-width:860px;margin:20px auto;padding:0 12px}textarea{width:100%;box-sizing:border-box;height:300px;font:13px monospace;border-radius:6px;padding:8px}pre{background:#1b1720;padding:8px;border-radius:6px;overflow:auto;max-height:260px}button,select{font:inherit;padding:7px 12px;margin:4px 4px 4px 0;border-radius:6px;border:0}button{background:#b48a3c;color:#1b140a;font-weight:600}section{border-top:1px solid #555;margin-top:18px;padding-top:8px}a{color:#f4ead5}</style>
<h1>Script Python o Lua per le tue stanze</h1><p id="msg">Carico...</p><p id="target"></p>
<div id="editor" hidden><select id="lang"><option value="python">Python</option><option value="lua">Lua</option></select> <select id="room"></select> <input id="other" placeholder="codice stanza (admin)" hidden>
<textarea id="code" spellcheck="false"></textarea><button id="save">Salva e chiedi approvazione</button><button id="new">Nuovo</button></div>
<div id="list"></div>
<script nonce="NONCE">
const $ = id => document.getElementById(id);
const creds = (JSON.parse(localStorage.getItem('___hubs_store') || '{}').credentials) || {};
const author = (creds.email || '').split('@')[0];
let current = null, me = null;
const EXAMPLE = 'NAME = "Guida"\n\nasync def on_enter(room, user):\n    await room.say(f"Benvenuto, {user.name}!")\n\nasync def on_chat(room, user, text):\n    if text == "!ciao":\n        await room.say("Ciao!")\n';
const LUA = 'NAME = "Guida"\n\nfunction on_enter(room, user)\n  room:say("Benvenuto, " .. user.name .. "!")\nend\n\nfunction on_chat(room, user, text)\n  if text == "!ciao" then room:say("Ciao!") end\nend\n';
const OBJ_PY = 'async def on_grab(room, obj, user):\n    await room.say(f"{user.name} ha toccato l\\'oggetto")\n    await obj.release()\n';
const OBJ_LUA = 'function on_grab(room, obj, user)\n  room:say(user.name .. " ha toccato l\\'oggetto")\n  obj:release()\nend\n';
// il pulsante Script nel menu dell'oggetto passa qui i suoi dati
let target = null;
try { if (location.hash.startsWith('#obj=')) target = JSON.parse(decodeURIComponent(location.hash.slice(5))); } catch (e) {}
const example = () => $('lang').value === 'lua' ? (target ? OBJ_LUA : LUA) : (target ? OBJ_PY : EXAMPLE);
async function api(body) {
  const r = await fetch('/script/api', { method: body ? 'POST' : 'GET', headers: { Authorization: 'Bearer ' + creds.token, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.message);
  return j;
}
function el(tag, text) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; return e; }
function button(label, fn) { const b = el('button', label); b.onclick = fn; return b; }
async function act(body) {
  try { const j = await api(body); await refresh(); $('msg').textContent = j.message; } catch (e) { $('msg').textContent = e.message; }
}
async function refresh() {
  const j = await api(); me = j.me;
  $('msg').textContent = me.admin ? 'Sei admin: leggi bene uno script prima di approvarlo.' : 'Gli script partono dopo l\'approvazione di un admin.';
  $('room').replaceChildren(...Object.entries(me.rooms).map(([id, name]) => { const o = el('option', name + ' (' + id + ')'); o.value = id; return o; }));
  $('other').hidden = !me.admin;
  $('editor').hidden = false;
  if (target) {
    $('target').textContent = 'Script per l\'oggetto: ' + target.src.split('?')[0] + ' — nella stanza compare una sua copia: dopo l\'approvazione elimina l\'originale.';
    if (target.room in me.rooms) $('room').value = target.room; else if (me.admin) $('other').value = target.room;
  }
  $('list').replaceChildren(...j.scripts.map(s => {
    const box = el('section');
    if (s.object) box.append(el('div', 'oggetto: ' + s.object.src.split('?')[0]));
    box.append(el('h3', s.room_name + ' — ' + (s.lang === 'lua' ? 'Lua' : 'Python') + ' — ' + (s.approved ? 'approvato' : 'in attesa')), el('div', 'autore: ' + (s.author || '?') + ' (account ' + s.owner + ')'), el('pre', s.code));
    if (s.log) box.append(el('pre', s.log));
    if (s.owner === me.account) box.append(button('Modifica', () => { current = s.id; $('lang').value = s.lang; $('code').value = s.code; $('room').value = s.room; scrollTo(0, 0); }));
    if (me.admin && !s.approved) box.append(button('Approva ed esegui', () => act({ action: 'approve', id: s.id, hash: s.hash })));
    if (s.approved) box.append(button('Ferma', () => act({ action: 'stop', id: s.id })));
    box.append(button('Elimina', () => confirm('Eliminare lo script?') && act({ action: 'delete', id: s.id })));
    return box;
  }));
}
$('save').onclick = () => act({ action: 'save', id: current, room: $('other').value.trim() || $('room').value, code: $('code').value, lang: $('lang').value, object: current ? null : target, author });
$('new').onclick = () => { current = null; target = null; $('target').textContent = ''; $('code').value = example(); };
// cambiando linguaggio si sostituisce solo un esempio non modificato
$('lang').onchange = () => { if ([EXAMPLE, LUA, OBJ_PY, OBJ_LUA, ''].includes($('code').value)) $('code').value = example(); };
$('code').value = example();
function signin() { const a = el('a', 'Accedi'); a.href = '/accesso'; $('msg').replaceChildren(a, ' per scrivere script, poi torna qui.'); }
if (!creds.token) signin(); else refresh().catch(signin);
</script></html>'''


class Handler(BaseHTTPRequestHandler):
    timeout = 30

    def reply(self, code, body, ctype='application/json', csp="default-src 'none'"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        for k, v in (('Content-Type', ctype + '; charset=utf-8'), ('Content-Length', str(len(data))), ('Cache-Control', 'no-store'),
                     ('X-Frame-Options', 'DENY'), ('X-Content-Type-Options', 'nosniff'), ('Content-Security-Policy', csp)):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def who(self):
        auth = self.headers.get('Authorization', '')
        try:
            return identify(re.fullmatch(r'Bearer ([A-Za-z0-9_.\-]{20,2000})', auth).group(1))
        except Exception:
            self.reply(401, {'message': 'Accedi di nuovo da /accesso.'})

    def do_GET(self):
        if self.path.rstrip('/') == '/script':
            nonce = secrets.token_urlsafe(16)
            return self.reply(200, PAGE.replace('NONCE', nonce), 'text/html',
                              f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
        if self.path != '/script/api':
            return self.reply(404, {'message': 'non trovato'})
        me = self.who()
        if me:
            items = [dict(view(i, d), owner=d['owner']) for i, d in load().items() if me['admin'] or d['owner'] == me['account']]
            self.reply(200, {'me': me, 'scripts': items})

    def do_POST(self):
        length = int(self.headers.get('Content-Length') or 0)
        if self.path != '/script/api' or not 0 < length <= 100_000:
            return self.reply(400, {'message': 'richiesta non valida'})
        body = self.rfile.read(length)
        me = self.who()
        if not me:
            return
        try:
            with lock:
                code, text = action(me, json.loads(body))
        except Exception as e:
            print('errore:', type(e).__name__, e, flush=True)
            code, text = 400, 'Richiesta non valida.'
        self.reply(code, {'message': text})

    def log_message(self, *a):
        pass


ThreadingHTTPServer(('127.0.0.1', 9412), Handler).serve_forever()
