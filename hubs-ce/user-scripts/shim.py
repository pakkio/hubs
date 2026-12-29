"""Gira DENTRO il contenitore: esegue lo script dell'utente e parla col gestore via stdin/stdout."""
import asyncio, itertools, json, os, sys, traceback, types

out = sys.stdout


def send(msg):
    out.write(json.dumps(msg) + '\n'); out.flush()


class Printer:
    pending = ''

    def write(self, text):
        # una riga del registro per ogni riga stampata
        *lines, rest = (self.pending + text).split('\n')
        self.pending = rest[-500:]
        for line in lines:
            if line.strip():
                send({'log': line[:500]})
        return len(text)

    def flush(self):
        pass


sys.stdout = sys.stderr = Printer()


class User:
    def __init__(self, d):
        self.id, self.name, self.in_room = d['id'], d['name'], d['in_room']
        self.position = tuple(d['position']) if d['position'] else None


class Obj:
    def __init__(self, key, position, rotation, scale):
        self.id, self.position, self.rotation, self.scale, self.held_by = key, position, rotation, scale, None

    async def set(self, position=None, rotation=None, scale=None):
        if position is not None: self.position = tuple(position)
        if rotation is not None: self.rotation = tuple(rotation)
        if scale is not None: self.scale = scale
        send({'cmd': 'set', 'id': self.id, 'position': position, 'rotation': rotation, 'scale': scale})

    async def release(self):
        self.held_by = None
        send({'cmd': 'release', 'id': self.id, 'position': self.position})

    async def remove(self):
        room.objects.pop(self.id, None)
        send({'cmd': 'remove', 'id': self.id})


class Room:
    def __init__(self):
        self.users, self.objects, self.keys = {}, {}, itertools.count(1)

    async def say(self, text):
        send({'cmd': 'say', 'text': str(text)[:500]})

    async def spawn(self, url, position=(0, 1.5, 0), rotation=(0, 0, 0), scale=1, radius=1.5):
        o = Obj(next(self.keys), tuple(position), tuple(rotation), scale)
        self.objects[o.id] = o
        send({'cmd': 'spawn', 'id': o.id, 'url': url, 'position': o.position, 'rotation': o.rotation, 'scale': scale, 'radius': radius})
        return o


room = Room()
MAX_STEPS = 1000
steps = 0


def short(v):
    try:
        if isinstance(v, User): return f'User({v.name})'
        if isinstance(v, Obj): return f'Obj#{v.id} pos={v.position}'
        if isinstance(v, Room): return 'room'
        return repr(v)[:120]
    except Exception:
        return '?'


def visible(d):
    return {str(k)[:40]: short(v) for k, v in list(d.items())[:40]
            if not str(k).startswith('__') and not callable(v) and not isinstance(v, types.ModuleType)}


async def debug(code, target, events):
    """Esegue lo script in una stanza finta, registrando ogni riga con le sue variabili."""
    ns = {'__name__': 'script'}

    def trace(frame, kind, arg):
        global steps
        if frame.f_code.co_filename != 'script':
            return None
        if kind in ('line', 'return'):
            steps += 1
            if steps > MAX_STEPS:
                send({'log': f'interrotto dopo {MAX_STEPS} passi'})
                os._exit(0)
            here = {} if frame.f_locals is ns or frame.f_code.co_name == '<module>' else visible(frame.f_locals)
            stack, f = [], frame
            while f and f.f_code.co_filename == 'script' and len(stack) < 15:
                entry = {'where': f.f_code.co_name, 'line': f.f_lineno}
                if stack and f.f_code.co_name != '<module>':
                    entry['locals'] = visible(f.f_locals)
                stack.append(entry)
                f = f.f_back
            send({'step': {'stack': stack, 'line': frame.f_lineno, 'where': frame.f_code.co_name, 'locals': here, 'globals': visible(ns)}})
        return trace

    user = User({'id': 'u1', 'name': 'Prova', 'in_room': True, 'position': [0, 1.6, 0]})
    room.users = {user.id: user}
    try:
        compiled = compile(code, 'script', 'exec')
        sys.settrace(trace)
        exec(compiled, ns)
        if target:
            room.object = await room.spawn(target['src'], target['position'], target['rotation'], target['scale'])
        for e in [{'event': 'on_start'}] + events:
            name, fn = e['event'], ns.get(e['event'])
            if not callable(fn):
                if name != 'on_start':
                    send({'log': f'{name}: non definita'})
                continue
            args = []
            if name in ('on_join', 'on_enter', 'on_leave'):
                args = [user]
            elif name == 'on_chat':
                args = [user, e.get('text', '')]
            elif name == 'on_tick':
                args = [1.0]
            elif name in ('on_grab', 'on_approach'):
                obj = next(iter(room.objects.values()), None)
                if not obj:
                    send({'log': f'{name}: nessun oggetto nella stanza'})
                    continue
                obj.held_by = user if name == 'on_grab' else None
                args = [obj, user]
            send({'log': '> ' + name})
            await fn(room, *args)
    except BaseException:
        send({'log': traceback.format_exc(limit=-12)[-2000:]})
    finally:
        sys.settrace(None)
CALLBACKS = ('on_start', 'on_join', 'on_enter', 'on_leave', 'on_chat', 'on_timer', 'on_tick', 'on_grab', 'on_approach')


async def main():
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=2**20)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    ns = {'__name__': 'script'}
    try:
        first = json.loads(await reader.readline())
        if 'debug' in first:
            return await debug(first['code'], first.get('object'), first['debug'])
        exec(compile(first['code'], 'script', 'exec'), ns)
    except BaseException:
        return send({'log': traceback.format_exc(limit=3)[-800:]})
    target = first.get('object')
    if target:                       # script di un oggetto: lo si crea e lo si mette in room.object
        user_start = ns.get('on_start')

        async def on_start(room):
            room.object = await room.spawn(target['src'], target['position'], target['rotation'], target['scale'])
            if user_start:
                await user_start(room)
        ns['on_start'] = on_start
    send({'hello': {'callbacks': [c for c in CALLBACKS if callable(ns.get(c))],
                    'NAME': str(ns.get('NAME', 'Bot'))[:30], 'EVERY': ns.get('EVERY'), 'TICK': ns.get('TICK')}})
    while line := await reader.readline():
        m = json.loads(line)
        room.users = {u['id']: User(u) for u in m['users']}
        for key, d in m['objects'].items():
            o = room.objects.get(int(key))
            if o:
                o.position = tuple(d['position'])
                o.held_by = room.users.get(d['held_by'])
        args = []
        for kind, value in m['args']:
            args.append(User(value) if kind == 'user' else room.objects.get(value) if kind == 'obj' else value)
        try:
            await ns[m['event']](room, *args)
        except BaseException:
            send({'log': traceback.format_exc(limit=3)[-800:]})


asyncio.run(main())
