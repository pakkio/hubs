#!/usr/bin/env python3
"""Avvia, in un contenitore senza rete, ogni script approvato e fa da tramite con la stanza.
Tutto cio' che arriva dallo script o dai suoi file e' considerato non fidato."""
import asyncio, glob, grp, hashlib, importlib.util, json, math, os, re, stat, sys, time, types

BASE = '/var/lib/hubs-scripts'
LANGS = {'python': ('python:3.13-alpine', 'shim.py', ['python3', '-I', '-u']),
         'lua': ('hubs-lua:1', 'shim.lua', ['lua5.4'])}
MAX_RUNNING = 30
sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location('runner', '/opt/hubs-bots/runner.py')
runner = importlib.util.module_from_spec(spec); spec.loader.exec_module(runner)
GID = grp.getgrnam('hubsscript').gr_gid


def digest(room, code, lang='python', obj=None):
    # l'approvazione vale per questa stanza, questo testo, questo linguaggio e questo oggetto
    head = room if lang == 'python' else f'{lang}:{room}'
    if obj:
        head += ' ' + json.dumps(obj, sort_keys=True)
    return hashlib.sha256(f'{head}\n{code}'.encode()).hexdigest()


def log(sid, text):
    path = f'{BASE}/logs/{sid}.log'          # cartella scrivibile solo da root
    big = os.path.exists(path) and os.path.getsize(path) > 50_000
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | (os.O_TRUNC if big else os.O_APPEND), 0o640)
    os.fchown(fd, 0, GID)
    with os.fdopen(fd, 'w') as f:
        f.write(time.strftime('%H:%M:%S ') + str(text)[:800].rstrip() + '\n')


def approved():
    found = {}
    for path in sorted(glob.glob(f'{BASE}/scripts/*.json')):
        sid = os.path.basename(path)[:-5]
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd) as f:
                assert stat.S_ISREG(os.fstat(f.fileno()).st_mode)
                d = json.loads(f.read(100_000))
            assert re.fullmatch(r'[a-f0-9]{12}', sid) and re.fullmatch(r'[A-Za-z0-9]{7}', d['room'])
            lang = d.get('lang', 'python')
            if lang in LANGS and d.get('approved') == digest(d['room'], d['code'], lang, d.get('object')):
                found[sid] = d
        except Exception:
            continue
    return dict(list(found.items())[:MAX_RUNNING])


def triple(v, limit=1000):
    x, y, z = (float(a) for a in v)
    assert all(math.isfinite(a) and abs(a) <= limit for a in (x, y, z))
    return (x, y, z)


def size(v):
    if isinstance(v, (list, tuple)):
        v = triple(v, 20)
        assert all(a > 0 for a in v)
        return v
    v = float(v)
    assert 0.01 <= v <= 20
    return v


def box(name, lang):
    """Il contenitore isolato, uguale per l'esecuzione e per il debug."""
    image, shim, interpreter = LANGS[lang]
    return ['docker', 'run', '--rm', '-i', '--name', name, '--label', 'hubs-script=1', '--network', 'none', '--read-only',
            '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--pids-limit', '32', '--memory', '96m',
            '--memory-swap', '96m', '--cpus', '0.2', '--cpu-shares', '128', '--ulimit', 'nofile=64', '--user', '65534:65534', '--log-driver', 'none',
            '-v', f'/opt/hubs-scripts/{shim}:/{shim}:ro', image, *interpreter, f'/{shim}']


def read_json(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd) as f:
        assert stat.S_ISREG(os.fstat(f.fileno()).st_mode)
        return json.loads(f.read(1_000_000))


def write_trace(sid, result):
    tmp = f'{BASE}/logs/{sid}.trace.tmp'      # cartella scrivibile solo da root
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_TRUNC, 0o640)
    os.fchown(fd, 0, GID)
    with os.fdopen(fd, 'w') as f:
        json.dump(result, f)
    os.replace(tmp, f'{BASE}/logs/{sid}.trace')


def debug_requests(seen):
    """Richieste di debug non ancora eseguite. web.py ha gia' controllato chi le fa."""
    for path in sorted(glob.glob(f'{BASE}/scripts/*.debug')):
        sid = os.path.basename(path)[:-6]
        try:
            assert re.fullmatch(r'[a-f0-9]{12}', sid)
            req = read_json(path)
            if req['nonce'] in seen:
                continue
            try:
                done = read_json(f'{BASE}/logs/{sid}.trace')['nonce']
            except FileNotFoundError:
                done = None
            d = read_json(f'{BASE}/scripts/{sid}.json')
            lang = d.get('lang', 'python')
            if done != req['nonce'] and lang in LANGS and req['hash'] == digest(d['room'], d['code'], lang, d.get('object')):
                yield sid, d, req
        except Exception:
            continue


async def debug(sid, data, req):
    name, trace = f'hubs-debug-{sid}', []

    async def collect():
        size = 0
        while line := await proc.stdout.readline():
            size += len(line)
            if size > 500_000 or len(trace) >= 1500:
                trace.append({'log': 'traccia troppo lunga: interrotta'})
                return
            m = json.loads(line)
            if isinstance(m, dict):
                trace.append(m)

    proc = None
    try:
        proc = await asyncio.create_subprocess_exec(*box(name, data.get('lang', 'python')), stdin=-1, stdout=-1, stderr=-3, limit=2**16)
        proc.stdin.write((json.dumps({'code': data['code'], 'object': data.get('object'), 'debug': req['events']}) + '\n').encode())
        proc.stdin.close()
        await asyncio.wait_for(collect(), 20)
    except asyncio.TimeoutError:
        trace.append({'log': 'tempo scaduto (20 s): ciclo infinito o attesa troppo lunga?'})
    except Exception as e:
        trace.append({'log': f'debug fallito: {type(e).__name__} {e}'[:800]})
    finally:
        await (await asyncio.create_subprocess_exec('docker', 'rm', '-f', name, stdout=-3, stderr=-3)).wait()
        if proc:
            await proc.wait()
        write_trace(sid, {'nonce': req['nonce'], 'trace': trace})


class Sandbox:
    def __init__(self, sid, data):
        self.sid, self.data, self.objects = sid, data, {}
        self.logs = 0
        self.proc, self.room, self.budget, self.stamp = None, None, 60.0, time.monotonic()

    def user(self, u):
        return {'id': u.id, 'name': u.name, 'in_room': u.in_room, 'position': u.position}

    def emit(self, event, args):
        if not self.proc or self.proc.stdin.is_closing() or self.proc.stdin.transport.get_write_buffer_size() > 200_000:
            return
        local = {o.id: k for k, o in self.objects.items()}
        out = [('obj', local.get(a.id)) if isinstance(a, runner.Obj) else
               ('user', self.user(a)) if isinstance(a, runner.User) else ('value', a) for a in args]
        msg = {'event': event, 'args': out, 'users': [self.user(u) for u in self.room.users.values()],
               'objects': {k: {'position': o.position, 'held_by': o.held_by.id if o.held_by else None} for k, o in self.objects.items()}}
        self.proc.stdin.write((json.dumps(msg) + '\n').encode())

    async def command(self, m):
        now = time.monotonic()                       # al massimo 30 comandi al secondo
        self.budget, self.stamp = min(60.0, self.budget + (now - self.stamp) * 30), now
        if self.budget < 1:
            return
        self.budget -= 1
        c, key = m.get('cmd'), m.get('id')
        if c == 'say':
            await self.room.say(str(m['text'])[:500])
        elif c == 'spawn' and isinstance(key, int) and key not in self.objects:
            assert len(self.objects) < 10 and str(m['url']).startswith('https://') and len(m['url']) < 1000, 'serve un indirizzo https (massimo 10 oggetti)'
            self.objects[key] = await self.room.spawn(m['url'], triple(m['position']), triple(m['rotation'], 100000),
                                                      size(m['scale']), min(10.0, float(m['radius'])))
        elif key in self.objects:
            o = self.objects[key]
            if c == 'set':
                await o.set(None if m['position'] is None else triple(m['position']),
                            None if m['rotation'] is None else triple(m['rotation'], 100000),
                            None if m['scale'] is None else size(m['scale']))
            elif c == 'release':
                o.position = triple(m['position'])
                await o.release()
            elif c == 'remove':
                del self.objects[key]
                await o.remove()

    async def run(self):
        name = f'hubs-script-{self.sid}'
        await (await asyncio.create_subprocess_exec('docker', 'rm', '-f', name, stdout=-3, stderr=-3)).wait()
        self.proc = await asyncio.create_subprocess_exec(
            *box(name, self.data.get('lang', 'python')), stdin=-1, stdout=-1, stderr=-3, limit=2**16)
        connection = None
        try:
            self.proc.stdin.write((json.dumps({'code': self.data['code'], 'object': self.data.get('object')}) + '\n').encode())
            while True:
                line = await self.proc.stdout.readline()
                if not line:
                    break
                try:
                    m = json.loads(line)
                    if 'log' in m:
                        self.logs += 1
                        if self.logs <= 200:
                            log(self.sid, m['log'])
                    elif 'hello' in m and connection is None:
                        connection = self.connect(m['hello'])
                    elif connection:
                        await self.command(m)
                except Exception as e:
                    log(self.sid, f'comando rifiutato: {type(e).__name__} {e}')
        finally:
            if connection:
                connection.cancel()
            await (await asyncio.create_subprocess_exec('docker', 'rm', '-f', name, stdout=-3, stderr=-3)).wait()
            log(self.sid, 'script fermato')

    def connect(self, hello):
        mod = types.SimpleNamespace(ROOM=self.data['room'], NAME=f"[bot] {hello.get('NAME', '')}"[:36])
        for key, low in (('EVERY', 10.0), ('TICK', 0.2)):
            if isinstance(hello.get(key), (int, float)):
                setattr(mod, key, max(low, float(hello[key])))
        for event in hello.get('callbacks', []):
            if re.fullmatch(r'on_[a-z]+', str(event)):
                async def forward(room, *args, event=event):
                    self.emit(event, args)
                setattr(mod, event, forward)
        sandbox = self

        class Bridge(runner.Room):
            async def run(self):
                sandbox.objects.clear()
                await super().run()

        self.room = Bridge(self.sid, mod)
        log(self.sid, 'script avviato')
        return asyncio.create_task(runner.keep(self.room))


async def main():
    running = {}                                     # id -> (impronta, task)
    debugging, seen = {}, set()                      # id -> task
    while True:
        wanted = approved()
        for sid in list(running):
            mark, task = running[sid]
            if sid not in wanted or wanted[sid]['approved'] != mark:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                del running[sid]
        for sid, data in wanted.items():
            # uno script terminato resta fermo finche' non viene riapprovato
            if sid not in running:
                running[sid] = (data['approved'], asyncio.create_task(Sandbox(sid, data).run()))
        debugging = {sid: t for sid, t in debugging.items() if not t.done()}
        for sid, data, req in debug_requests(seen):
            if len(debugging) < 2 and sid not in debugging:
                seen.add(req['nonce'])
                debugging[sid] = asyncio.create_task(debug(sid, data, req))
        await asyncio.sleep(2)

asyncio.run(main())
