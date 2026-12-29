#!/usr/bin/env python3
"""Pagina /script: scrivere script, e per gli admin approvarli. Non esegue nulla."""
import base64, glob, hashlib, json, math, os, re, secrets, threading, urllib.error, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HUBS = os.environ['HUBS_URL']
DIR = '/var/lib/hubs-scripts/scripts'
LOGS = '/var/lib/hubs-scripts/logs'
ROOMS = '/var/lib/hubs-scripts/rooms.json'
SCENES = '/var/lib/hubs-scripts/scenes.json'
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


EVENTS = ('join', 'enter', 'leave', 'chat', 'timer', 'tick', 'grab', 'approach')


def events(text):
    """Una riga per evento: "enter", "chat !ciao", "grab"..."""
    found = []
    for line in str(text).split('\n'):
        name, _, rest = line.strip().partition(' ')
        name = name.removeprefix('on_')
        if not name:
            continue
        if name not in EVENTS or len(found) >= 20:
            raise ValueError(f'evento non valido: {name[:20]} (massimo 20; validi: {", ".join(EVENTS)})')
        found.append({'event': 'on_' + name, 'text': rest[:500]})
    return found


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
        return 200, {'message': 'Salvato. In attesa di approvazione.', 'id': sid}
    if not d:
        return 404, 'Script inesistente.'
    if kind == 'debug':
        mark = digest(d['room'], d['code'], d.get('lang', 'python'), d.get('object'))
        # il debug esegue il codice: l'autore solo sul testo gia' approvato, l'admin su quello che ha visto
        if not (me['admin'] or (mine and d.get('approved') == mark)):
            return 403, 'Puoi fare il debug solo di uno script approvato.'
        if m.get('hash') != mark:
            return 409, "Lo script e' cambiato: ricarica e rileggi."
        try:
            wanted = events(m.get('events', ''))
        except ValueError as e:
            return 400, str(e)
        nonce = secrets.token_hex(8)
        with open(f'{DIR}/{sid}.tmp', 'w') as f:
            json.dump({'nonce': nonce, 'hash': mark, 'events': wanted}, f)
        os.replace(f'{DIR}/{sid}.tmp', f'{DIR}/{sid}.debug')
        return 200, {'message': 'Debug in esecuzione...', 'nonce': nonce}
    if kind == 'trace' and (mine or me['admin']):
        try:
            with open(f'{LOGS}/{sid}.trace') as f:
                result = json.load(f)
        except OSError:
            result = {}
        if result.get('nonce') != m.get('nonce'):
            return 200, {'ready': False}
        return 200, {'ready': True, 'trace': result['trace']}
    if kind == 'delete' and (mine or me['admin']):
        os.remove(f'{DIR}/{sid}.json')
        if os.path.exists(f'{DIR}/{sid}.debug'):
            os.remove(f'{DIR}/{sid}.debug')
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
<style>body{font:15px system-ui;background:#2b2530;color:#f4ead5;max-width:860px;margin:20px auto;padding:0 12px}textarea{width:100%;box-sizing:border-box;height:300px;font:13px monospace;border-radius:6px;padding:8px}pre{background:#1b1720;padding:8px;border-radius:6px;overflow:auto;max-height:260px}button,select{font:inherit;padding:7px 12px;margin:4px 4px 4px 0;border-radius:6px;border:0}button{background:#b48a3c;color:#1b140a;font-weight:600}section{border-top:1px solid #555;margin-top:18px;padding-top:8px}a{color:#f4ead5}
.ed{position:relative;height:300px;background:#1b1720;border-radius:6px}.ed pre,.ed textarea{position:absolute;inset:0;margin:0;padding:8px;border:0;font:13px/18px monospace;white-space:pre;tab-size:4;box-sizing:border-box;width:100%;height:100%;max-height:none;letter-spacing:0}.ed pre{overflow:hidden;pointer-events:none}.ed textarea{background:transparent;color:transparent;caret-color:#fff;overflow:auto;resize:none}
.k{color:#e8a2d0}.s{color:#a8d58a}.c{color:#8d8596;font-style:italic}.n{color:#8fc7f0}.f{color:#f0c674}
#dbg{background:#2b2d30;color:#dfe1e5;border:1px solid #43454a;border-radius:8px;padding:8px}#dbg h3{margin:0 0 6px;font-size:14px}
#bar{display:flex;flex-wrap:wrap;gap:2px;align-items:center;background:#1e1f22;border-radius:6px;padding:3px;position:sticky;top:0;z-index:2}#bar button{background:transparent;color:#dfe1e5;font-weight:400;font-size:13px;margin:0;padding:5px 8px;cursor:pointer}#bar button:hover{background:#393b40}#bar button:disabled{opacity:.35;cursor:default}#bar kbd{font:11px system-ui;color:#868a91;margin-left:5px}#bar i{font-style:normal;margin-right:4px}#bar .go i{color:#6aab73}#bar .halt i{color:#db5c5c}#bar u{width:1px;height:20px;background:#43454a;margin:0 4px}
#pos{display:block;font-size:13px;color:#868a91;margin:4px 2px}
#src{font:13px/20px monospace;background:#1e1f22;color:#bcbec4;border-radius:6px;overflow:auto;max-height:340px;padding:4px 0}#src div{white-space:pre;display:flex;min-height:20px}#src b{width:52px;flex:none;display:flex;justify-content:flex-end;align-items:center;gap:6px;padding-right:8px;margin-right:8px;border-right:1px solid #393b40;color:#6f737a;font-weight:400;cursor:pointer;user-select:none}#src b:hover::before{content:'';width:11px;height:11px;border-radius:50%;background:#db5c5c66}#src b.bp::before{content:'';width:11px;height:11px;border-radius:50%;background:#db5c5c}#src div.brk{background:#40252b}#src div.cur{background:#2e436e}#src div.frm{background:#33415c80}
#panes{display:grid;grid-template-columns:1fr 2fr;gap:6px;margin-top:6px}@media(max-width:600px){#panes{grid-template-columns:1fr}}.pane{background:#1e1f22;border-radius:6px;padding:6px 8px;overflow:auto;max-height:240px;font:13px/19px monospace}.pane h4{margin:0 0 4px;font:600 12px system-ui;color:#868a91}
#frames div{cursor:pointer;padding:0 4px;border-radius:4px;white-space:nowrap}#frames div.sel{background:#2e436e}#vars summary{cursor:pointer;color:#868a91}#vars div{padding-left:16px;white-space:pre-wrap;overflow-wrap:anywhere}#vars em{font-style:normal;color:#c77dbb}#vars .ch{background:#373b57}
#out{white-space:pre-wrap;margin:6px 0 0;background:#1e1f22;min-height:40px}#dbg textarea{height:80px;background:#1e1f22;color:#dfe1e5;border:1px solid #43454a}#dbg summary{cursor:pointer;margin-top:6px}.v{color:#7fe0d0;font-style:italic}
</style>
<p><a href="/stanze">Elenco delle stanze</a></p><h1>Script Python o Lua per le tue stanze</h1><p id="msg">Carico...</p><p id="target"></p>
<div id="editor" hidden><select id="lang"><option value="python">Python</option><option value="lua">Lua</option></select> <select id="room"></select> <input id="other" placeholder="codice stanza (admin)" hidden>
<div class="ed"><pre aria-hidden="true" id="paint"></pre><textarea id="code" spellcheck="false" wrap="off" autocapitalize="off" autocomplete="off"></textarea></div><button id="save">Salva e chiedi approvazione</button><button id="ok" hidden>Approva ed esegui</button><button id="new">Nuovo</button></div>
<section id="dbg" hidden><h3 id="dbgname"></h3>
<div id="bar" role="toolbar">
<button id="rerun" class="go" title="Riesegui il debug (Shift+F9)"><i>⟳</i>Riesegui<kbd>⇧F9</kbd></button>
<button id="resume" class="go" title="Riprendi fino alla prossima interruzione (F9)"><i>▶</i>Riprendi<kbd>F9</kbd></button>
<button id="stop" class="halt" title="Termina il debug (Ctrl+F2)"><i>■</i>Stop<kbd>Ctrl F2</kbd></button><u></u>
<button id="over" title="Passo sopra: riga successiva senza entrare nelle funzioni (F8)"><i>↷</i>Passo sopra<kbd>F8</kbd></button>
<button id="into" title="Entra nella funzione (F7)"><i>↓</i>Entra<kbd>F7</kbd></button>
<button id="out1" title="Esci dalla funzione (Shift+F8)"><i>↑</i>Esci<kbd>⇧F8</kbd></button>
<button id="back" title="Torna al passo precedente (Alt+Shift+F8)"><i>↶</i>Indietro<kbd>Alt⇧F8</kbd></button><u></u>
<button id="nobp" title="Togli tutte le interruzioni"><i>⊘</i>Togli interruzioni</button>
<button id="close" title="Chiudi il debugger"><i>✕</i>Chiudi</button></div>
<span id="pos"></span><div id="src"></div>
<div id="panes"><div class="pane"><h4>Frames</h4><div id="frames"></div></div><div class="pane"><h4>Variabili</h4><div id="vars"></div></div></div>
<pre id="out" class="pane"></pre>
<details><summary>Eventi simulati</summary><p>Stanza simulata: nulla arriva in quella vera. on_start parte da solo; gli altri eventi uno per riga (enter, chat !ciao, grab, approach, timer, tick, join, leave). Poi premi Riesegui.</p>
<textarea id="events" spellcheck="false">enter
chat !ciao</textarea></details>
<p><small>Clic a sinistra di una riga per un'interruzione (Ctrl+F8 sulla riga corrente).</small></p></section>
<p id="filter" hidden></p>
<div id="list"></div>
<script nonce="NONCE">
const $ = id => document.getElementById(id);
const creds = (JSON.parse(localStorage.getItem('___hubs_store') || '{}').credentials) || {};
const author = (creds.email || '').split('@')[0];
let current = null, me = null, only = null;
const EXAMPLE = 'NAME = "Guida"\n\nasync def on_enter(room, user):\n    await room.say(f"Benvenuto, {user.name}!")\n\nasync def on_chat(room, user, text):\n    if text == "!ciao":\n        await room.say("Ciao!")\n';
const LUA = 'NAME = "Guida"\n\nfunction on_enter(room, user)\n  room:say("Benvenuto, " .. user.name .. "!")\nend\n\nfunction on_chat(room, user, text)\n  if text == "!ciao" then room:say("Ciao!") end\nend\n';
const OBJ_PY = 'async def on_grab(room, obj, user):\n    await room.say(f"{user.name} ha toccato l\'oggetto")\n    await obj.release()\n';
const OBJ_LUA = 'function on_grab(room, obj, user)\n  room:say(user.name .. " ha toccato l\'oggetto")\n  obj:release()\nend\n';
// il pulsante Script nel menu dell'oggetto passa qui i suoi dati
let target = null;
try { if (location.hash.startsWith('#obj=')) target = JSON.parse(decodeURIComponent(location.hash.slice(5))); } catch (e) {}
const here = (location.hash.match(/^#room=([A-Za-z0-9]{7})$/) || [])[1] || (target && target.room) || null;
only = here;
const example = () => $('lang').value === 'lua' ? (target ? OBJ_LUA : LUA) : (target ? OBJ_PY : EXAMPLE);
async function api(body) {
  const r = await fetch('/script/api', { method: body ? 'POST' : 'GET', headers: { Authorization: 'Bearer ' + creds.token, 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const j = await r.json();
  if (!r.ok) throw new Error(j.message);
  return j;
}
const SYNTAX = {
  lua: { words: 'and break do else elseif end false for function goto if in local nil not or repeat return then true until while',
         comment: /--\[(=*)\[[\s\S]*?(?:\]\1\]|$)|--.*/, string: /\[(=*)\[[\s\S]*?(?:\]\2\]|$)/ },
  python: { words: 'False None True and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield',
            comment: /#.*/, string: /[rbf]?(?:"""[\s\S]*?(?:"""|$)|\'\'\'[\s\S]*?(?:\'\'\'|$))/ } };
// restituisce le righe, ognuna come lista di [classe, testo]; mai innerHTML
function tokens(code, lang) {
  const x = SYNTAX[lang], words = new Set(x.words.split(' '));
  const re = new RegExp('(' + x.comment.source + ')|(' + x.string.source.replace('\\2', lang === 'lua' ? '\\3' : '\\2') + '|"(?:\\\\.|[^"\\\\\\n])*"?|\'(?:\\\\.|[^\'\\\\\\n])*\'?)|(\\b\\d+(?:\\.\\d+)?\\b)|([A-Za-z_]\\w*)(?=(\\s*\\()?)', 'g');
  const lines = [[]];
  const add = (cls, text) => text.split('\n').forEach((part, i) => { if (i) lines.push([]); if (part) lines.at(-1).push([cls, part]); });
  let at = 0, m;
  while ((m = re.exec(code))) {
    add('', code.slice(at, m.index)); at = re.lastIndex;
    const g = m.slice(1), text = m[0];
    const word = g.at(-2), call = g.at(-1), number = g.at(-3), comment = g[0];
    add(comment !== undefined ? 'c' : word !== undefined ? (words.has(word) ? 'k' : call !== undefined ? 'f' : '') : number !== undefined ? 'n' : 's', text);
  }
  add('', code.slice(at));
  return lines;
}
const spans = parts => parts.map(([cls, text]) => { const e = document.createElement('span'); if (cls) e.className = cls; e.textContent = text; return e; });
function colour(node, code, lang) {
  node.replaceChildren(...tokens(code, lang).flatMap((line, i) => [...(i ? ['\n'] : []), ...spans(line)]));
  return node;
}
const paint = () => { colour($('paint'), $('code').value + '\n ', $('lang').value); scroll(); };
const scroll = () => { $('paint').scrollTop = $('code').scrollTop; $('paint').scrollLeft = $('code').scrollLeft; };
$('code').oninput = () => { $('ok').hidden = true; paint(); };
$('code').onscroll = scroll;

// debugger: la traccia e' registrata per intero, poi la si percorre con i comandi di IntelliJ
let debugged = null, steps = [], outputs = [], step = 0, frame = 0, run = 0, breaks = new Set();
const saved = {};  // interruzioni di ogni script
function openDebugger(s) {
  debugged = s; breaks = saved[s.id] || (saved[s.id] = new Set());
  // eventi proposti: quelli che lo script definisce
  const found = ['enter', 'chat', 'grab', 'approach', 'timer', 'leave'].filter(e => s.code.includes('on_' + e));
  $('events').value = found.map(e => e === 'chat' ? 'chat !ciao' : e === 'grab' ? 'grab\ngrab' : e).join('\n');
  $('dbg').hidden = false;
  $('dbgname').textContent = 'Debug: ' + s.room_name + ' (' + s.lang + ')';
  $('src').replaceChildren(...tokens(s.code, s.lang).map((line, i) => {
    const row = el('div'), num = el('b', i + 1);
    num.onclick = () => toggle(i + 1);
    row.append(num, ...spans(line));
    return row;
  }));
  marks();
  $('dbg').scrollIntoView();
  start();
}
function marks() {
  [...$('src').children].forEach((row, i) => { row.children[0].classList.toggle('bp', breaks.has(i + 1)); row.classList.toggle('brk', breaks.has(i + 1)); });
}
function toggle(line) { breaks.has(line) ? breaks.delete(line) : breaks.add(line); marks(); }
const depth = s => s.stack.length || 1;
// Python segnala due volte la stessa riga al ritorno: non e' una nuova interruzione
const hit = i => breaks.has(steps[i].line) && !(debugged.lang === 'python' && i && steps[i - 1].line === steps[i].line && depth(steps[i - 1]) === depth(steps[i]));
function until(test) {
  for (let i = step + 1; i < steps.length; i++) if (hit(i) || test(steps[i])) return show(i);
  show(steps.length);
}
const live = () => step < steps.length;
function group(title, values, before) {
  const d = el('details'), entries = Object.entries(values || {});
  d.open = true;
  d.append(el('summary', title));
  for (const [k, v] of entries) {
    const row = el('div');
    row.append(el('em', k), el('span', ' = ' + v));
    if (before && before[k] !== v) row.className = 'ch';
    d.append(row);
  }
  if (!entries.length) d.append(el('div', '-'));
  return d;
}
function show(n, f = 0) {
  step = Math.max(0, Math.min(n, steps.length));
  frame = f;
  const s = steps[step], prev = steps[step - 1], done = steps.length && !s;
  const top = s && (s.stack[0] || { where: s.where, line: s.line });
  const sel = s && (s.stack[frame] || top);
  [...$('src').children].forEach((row, i) => {
    row.classList.toggle('cur', !!s && i + 1 === s.line);
    row.classList.toggle('frm', !!s && frame > 0 && i + 1 === sel.line);
  });
  $('src').querySelector('.v')?.remove();
  const locals = s ? (frame ? sel.locals : s.locals) : null;
  const row = s && $('src').children[sel.line - 1];
  if (row) {
    const words = new Set(debugged.code.split('\n')[sel.line - 1].match(/[A-Za-z_]\w*/g));
    const seen = Object.entries({ ...s.globals, ...locals }).filter(([k]) => words.has(k) && k !== 'room');
    if (seen.length) { const e = el('span', '   ⟵ ' + seen.map(([k, v]) => k + ' = ' + v).join(', ')); e.className = 'v'; row.append(e); }
    row.scrollIntoView({ block: 'nearest' });
  }
  $('frames').replaceChildren(...(s ? (s.stack.length ? s.stack : [top]) : []).map((fr, i) => {
    const e = el('div', fr.where + ':' + fr.line);
    if (i === frame) e.className = 'sel';
    e.onclick = () => show(step, i);
    return e;
  }));
  const same = prev && depth(prev) === depth(s || prev) && prev.where === (s && s.where);
  $('vars').replaceChildren(...(s ? [group('Locals', locals, !frame && same ? prev.locals : null), group('Globals', s.globals, prev && prev.globals)] : []));
  $('pos').textContent = s ? 'In pausa alla riga ' + s.line + ' di ' + s.where + ' — passo ' + (step + 1) + ' di ' + steps.length : done ? 'Esecuzione terminata.' : '';
  // uscite prodotte dalle righe gia' eseguite
  $('out').textContent = outputs.filter(o => done || !steps.length || o.at < step).map(o => o.text).join('\n');
  for (const id of ['resume', 'stop', 'over', 'into', 'out1']) $(id).disabled = !live();
  $('back').disabled = step === 0;
}
function load(trace) {
  steps = []; outputs = [];
  for (const m of trace) {
    if (m.step) steps.push(m.step);
    else outputs.push({ at: steps.length - 1, text: m.log !== undefined ? String(m.log) : JSON.stringify(m) });
  }
  // come in IntelliJ ci si ferma alla prima interruzione; senza interruzioni, alla prima riga
  step = 0;
  const first = steps.findIndex((_, i) => hit(i));
  show(first < 0 ? 0 : first);
}
async function start() {
  const mine = ++run, id = debugged.id;
  steps = []; outputs = [];
  show(0);
  $('pos').textContent = 'Debug in esecuzione...';
  try {
    const j = await api({ action: 'debug', id, hash: debugged.hash, events: $('events').value });
    for (let i = 0; i < 40 && mine === run; i++) {
      await new Promise(done => setTimeout(done, 1000));
      const r = await api({ action: 'trace', id, nonce: j.nonce });
      if (r.ready) { if (mine === run) load(r.trace); return; }
    }
    if (mine === run) $('pos').textContent = 'Nessuna risposta: il servizio hubs-scripts e\' attivo?';
  } catch (e) { if (mine === run) $('pos').textContent = e.message; }
}
const COMMANDS = {
  rerun: () => start(),
  resume: () => live() && until(() => false),
  stop: () => { run++; show(steps.length); },
  over: () => { if (live()) { const d = depth(steps[step]); until(s => depth(s) <= d); } },
  into: () => live() && show(step + 1),
  out1: () => { if (live()) { const d = depth(steps[step]); until(s => depth(s) < d); } },
  back: () => show(step - 1),
  nobp: () => { breaks.clear(); marks(); },
  close: () => { run++; $('dbg').hidden = true; },
};
for (const [id, fn] of Object.entries(COMMANDS)) $(id).onclick = fn;
document.onkeydown = e => {
  if ($('dbg').hidden) return;
  const key = (e.ctrlKey ? 'C-' : '') + (e.altKey ? 'A-' : '') + (e.shiftKey ? 'S-' : '') + e.key;
  const id = { F7: 'into', F8: 'over', 'S-F8': 'out1', 'A-S-F8': 'back', F9: 'resume', 'S-F9': 'rerun', 'C-F2': 'stop' }[key];
  if (id) { e.preventDefault(); COMMANDS[id](); }
  else if (key === 'C-F8' && steps[step]) { e.preventDefault(); toggle(steps[step].line); }
};

function el(tag, text) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; return e; }
function button(label, fn) { const b = el('button', label); b.onclick = fn; return b; }
async function act(body) {
  try { const j = await api(body); if (body.action === 'save') current = j.id; await refresh(); $('msg').textContent = j.message; } catch (e) { $('msg').textContent = e.message; }
}
async function approveAll(list) {
  let done = 0, error = '';
  for (const s of list) {
    try { await api({ action: 'approve', id: s.id, hash: s.hash }); done++; } catch (e) { error = e.message; }
  }
  await refresh();
  $('msg').textContent = 'Approvati ' + done + ' script su ' + list.length + (error ? ' — ' + error : ': partono tra pochi secondi.');
}
async function refresh() {
  const j = await api(); me = j.me;
  $('msg').textContent = me.admin ? 'Sei admin: leggi bene uno script prima di approvarlo.' : 'Gli script partono dopo l\'approvazione di un admin.';
  $('room').replaceChildren(...Object.entries(me.rooms).map(([id, name]) => { const o = el('option', name + ' (' + id + ')'); o.value = id; return o; }));
  $('other').hidden = !me.admin;
  $('editor').hidden = false;
  if (here && !target) { if (here in me.rooms) $('room').value = here; else if (me.admin) $('other').value = here; }
  if (target) {
    $('target').textContent = 'Script per l\'oggetto: ' + target.src.split('?')[0] + ' — nella stanza compare una sua copia: dopo l\'approvazione elimina l\'originale.';
    if (target.room in me.rooms) $('room').value = target.room; else if (me.admin) $('other').value = target.room;
  }
  const open = j.scripts.find(s => s.id === current);
  $('ok').hidden = !(me.admin && open && !open.approved && open.code === $('code').value);
  $('ok').onclick = () => act({ action: 'approve', id: open.id, hash: open.hash });
  const shown = j.scripts.filter(s => !only || s.room === only);
  $('filter').hidden = !here;
  $('filter').replaceChildren(el('span', only ? 'Script di questa stanza: ' + shown.length + ' ' : 'Tutti gli script '));
  if (here) $('filter').append(button(only ? 'Mostra tutti' : 'Solo questa stanza', () => { only = only ? null : here; refresh(); }));
  // in attesa per primi, con un solo tasto per approvarli tutti (quelli mostrati, con il testo mostrato)
  shown.sort((a, b) => a.approved - b.approved);
  const waiting = shown.filter(s => !s.approved);
  if (me.admin && waiting.length) {
    $('filter').hidden = false;
    $('filter').append(button('Approva tutti (' + waiting.length + ')', () => confirm('Approvare ed eseguire ' + waiting.length + ' script?') && approveAll(waiting)));
  }
  $('list').replaceChildren(...shown.map(s => {
    const box = el('section');
    if (s.object) box.append(el('div', 'oggetto: ' + s.object.src.split('?')[0]));
    box.append(el('h3', s.room_name + ' — ' + (s.lang === 'lua' ? 'Lua' : 'Python') + ' — ' + (s.approved ? 'approvato' : 'in attesa')), el('div', 'autore: ' + (s.author || '?') + ' (account ' + s.owner + ')'), colour(el('pre'), s.code, s.lang));
    if (s.log) box.append(el('pre', s.log));
    if (s.owner === me.account) box.append(button('Modifica', () => { current = s.id; $('lang').value = s.lang; $('code').value = s.code; $('room').value = s.room; paint(); refresh(); scrollTo(0, 0); }));
    if (me.admin && !s.approved) box.append(button('Approva ed esegui', () => act({ action: 'approve', id: s.id, hash: s.hash })));
    if (me.admin || s.approved) box.append(button('Debug', () => openDebugger(s)));
    if (s.approved) box.append(button('Ferma', () => act({ action: 'stop', id: s.id })));
    box.append(button('Elimina', () => confirm('Eliminare lo script?') && act({ action: 'delete', id: s.id })));
    return box;
  }));
}
$('save').onclick = () => act({ action: 'save', id: current, room: $('other').value.trim() || $('room').value, code: $('code').value, lang: $('lang').value, object: current ? null : target, author });
$('new').onclick = () => { $('ok').hidden = true; current = null; target = null; $('target').textContent = ''; $('code').value = example(); paint(); };
// cambiando linguaggio si sostituisce solo un esempio non modificato
$('lang').onchange = () => { if ([EXAMPLE, LUA, OBJ_PY, OBJ_LUA, ''].includes($('code').value)) $('code').value = example(); paint(); };
$('code').value = example();
paint();
function signin() { const a = el('a', 'Accedi'); a.href = '/accesso'; $('msg').replaceChildren(a, ' per scrivere script, poi torna qui.'); }
if (!creds.token) signin(); else refresh().catch(signin);
</script></html>'''


def rooms_for(me):
    # l'admin vede tutte le stanze; gli altri le proprie e quelle pubbliche
    with open(ROOMS) as f:
        rooms = json.load(f)
    return [{'sid': r['sid'], 'slug': r['slug'], 'name': r['name'], 'description': r['description'], 'created': r['created'],
             'creator': r['creator'] or f"account {r['owner']}", 'mine': r['owner'] == me['account'], 'image': r.get('image')}
            for r in rooms if me['admin'] or r['owner'] == me['account'] or r['public']]


ROOMS_PAGE = r'''<!doctype html><html lang="it"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Stanze</title>
<style>body{font:15px system-ui;background:#2b2530;color:#f4ead5;max-width:860px;margin:20px auto;padding:0 12px}input,select{font:inherit;padding:7px;margin:4px 8px 4px 0;border-radius:6px;border:0}li{list-style:none;border-top:1px solid #555;padding:10px 0}ul{padding:0}a{color:#f0c674;margin-right:12px}small{display:block;color:#b9aec2}li{display:flow-root}li img{float:left;width:176px;height:99px;object-fit:cover;border-radius:8px;margin:0 14px 0 0;background:#443c4a}</style>
<h1>Stanze</h1><p><a href="/mie-scene"><button type="button">Mie scene</button></a></p><p id="msg">Carico...</p>
<div id="tools" hidden><input id="word" type="search" placeholder="filtra per parola"><select id="creator"></select>
<select id="sort"><option value="new">Data: più recenti</option><option value="old">Data: più vecchie</option><option value="az">Nome: A-Z</option><option value="za">Nome: Z-A</option></select>
<label><input id="mine" type="checkbox"> solo le mie</label></div>
<ul id="list"></ul>
<script nonce="NONCE">
const $ = id => document.getElementById(id);
const creds = (JSON.parse(localStorage.getItem('___hubs_store') || '{}').credentials) || {};
let rooms = [], admin = false;
function el(tag, text) { const e = document.createElement(tag); if (text !== undefined) e.textContent = text; return e; }
function link(text, href) { const a = el('a', text); a.href = href; return a; }
const plain = t => t.toLowerCase().normalize('NFD').replace(/\p{M}/gu, '');
function show() {
  const words = plain($('word').value).split(/\s+/).filter(Boolean), who = $('creator').value, order = $('sort').value;
  const found = rooms.filter(r => words.every(w => plain(r.name + ' ' + r.description).includes(w)) && (!who || r.creator === who) && (!$('mine').checked || r.mine));
  found.sort((a, b) => order === 'az' ? a.name.localeCompare(b.name, 'it') : order === 'za' ? b.name.localeCompare(a.name, 'it') :
    order === 'old' ? a.created.localeCompare(b.created) : b.created.localeCompare(a.created));
  $('msg').textContent = found.length + ' stanze su ' + rooms.length;
  $('list').replaceChildren(...found.map(r => {
    const li = el('li');
    if (r.image) { const i = el('img'); i.src = r.image; i.alt = ''; i.loading = 'lazy'; li.append(i); }
    li.append(link(r.name, '/' + r.sid + '/' + r.slug));
    const direct = '/' + r.sid + '/' + r.slug + '?vr_entry_type=';
    li.append(link('▶ entra subito', direct + '2d_now'), link('visore VR', direct + 'vr_now'));
    if (admin || r.mine) li.append(link('script', '/script#room=' + r.sid));
    li.append(el('small', r.creator + ' · ' + new Date(r.created + 'Z').toLocaleDateString('it-IT') + (r.description ? ' · ' + r.description : '')));
    return li;
  }));
}
function signin() { $('msg').replaceChildren(link('Accedi', '/accesso'), ' per vedere le stanze, poi torna qui.'); }
async function start() {
  const r = await fetch('/stanze/api', { headers: { Authorization: 'Bearer ' + creds.token } });
  const j = await r.json();
  if (r.status === 401) return signin();
  if (!r.ok) throw new Error(j.message);
  rooms = j.rooms; admin = j.admin;
  $('creator').replaceChildren(...['', ...[...new Set(rooms.map(x => x.creator))].sort()].map(c => { const o = el('option', c || 'Tutti i creatori'); o.value = c; return o; }));
  $('tools').hidden = false;
  for (const id of ['word', 'creator', 'sort', 'mine']) $(id).oninput = show;
  show();
}
if (!creds.token) signin(); else start().catch(e => { $('msg').textContent = e.message || 'Errore.'; });
</script></html>'''


def scenes_for(me):
    # l'admin vede tutte le scene; gli altri solo le proprie
    with open(SCENES) as f:
        scenes = json.load(f)
    return [{'sid': r['sid'], 'slug': r['slug'], 'name': r['name'], 'description': r['description'], 'created': r['created'],
             'creator': r['creator'] or f"account {r['owner']}", 'mine': r['owner'] == me['account'], 'image': r.get('image'),
             'project': r.get('project') if r['owner'] == me['account'] else None, 'rooms': r.get('rooms', []) if r['owner'] == me['account'] else []}
            for r in scenes if me['admin'] or r['owner'] == me['account']]


# la pagina delle scene e' quella delle stanze, con "solo le mie" gia' spuntato
SCENES_PAGE = ROOMS_PAGE
for old, new in (('<title>Stanze</title>', '<title>Mie scene</title>'),
                 ('<h1>Stanze</h1><p><a href="/mie-scene"><button type="button">Mie scene</button></a></p>', '<p><a href="/stanze">Stanze</a><a href="/spoke">Spoke</a></p><h1>Scene</h1>'),
                 ('type="checkbox">', 'type="checkbox" checked>'),
                 ("' stanze su '", "' scene su '"), ('per vedere le stanze', 'per vedere le scene'),
                 ("fetch('/stanze/api'", "fetch('/mie-scene/api'"), ('rooms = j.rooms;', 'rooms = j.scenes;'),
                 ("'/' + r.sid + '/' + r.slug", "'/scenes/' + r.sid + '/' + r.slug"),
                 ("    if (admin || r.mine) li.append(link('script', '/script#room=' + r.sid));\n", ''),
                 ("    li.append(link('▶ entra subito', direct + '2d_now'), link('visore VR', direct + 'vr_now'));\n", '')):
    assert old in SCENES_PAGE, old
    SCENES_PAGE = SCENES_PAGE.replace(old, new)
old = "    li.append(el('small', r.creator"
assert old in SCENES_PAGE
SCENES_PAGE = SCENES_PAGE.replace(old, "    if (r.project) li.append(link('✎ modifica in Spoke', '/spoke/projects/' + r.project));\n"
                                  "    for (const h of r.rooms) li.append(link('script: ' + h.name, '/script#room=' + h.sid));\n" + old)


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
        if self.path == '/mie-scene/api':
            me = self.who()
            if not me:
                return
            try:
                return self.reply(200, {'scenes': scenes_for(me), 'admin': me['admin']})
            except OSError:
                return self.reply(503, {'message': 'Elenco non ancora disponibile: riprova tra un minuto.'})
        if self.path == '/stanze/api':
            me = self.who()
            if not me:
                return
            try:
                return self.reply(200, {'rooms': rooms_for(me), 'admin': me['admin']})
            except OSError:
                return self.reply(503, {'message': 'Elenco non ancora disponibile: riprova tra un minuto.'})
        if self.path.rstrip('/') in ('/script', '/stanze', '/mie-scene'):
            nonce = secrets.token_urlsafe(16)
            page = {'/script': PAGE, '/stanze': ROOMS_PAGE, '/mie-scene': SCENES_PAGE}[self.path.rstrip('/')]
            return self.reply(200, page.replace('NONCE', nonce), 'text/html',
                              f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'")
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
        self.reply(code, text if isinstance(text, dict) else {'message': text})

    def log_message(self, *a):
        pass


ThreadingHTTPServer(('127.0.0.1', 9412), Handler).serve_forever()
