"""Gira DENTRO il contenitore: esegue lo script dell'utente e parla col gestore via stdin/stdout."""
import asyncio, itertools, json, sys, traceback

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
CALLBACKS = ('on_start', 'on_join', 'on_enter', 'on_leave', 'on_chat', 'on_timer', 'on_tick', 'on_grab', 'on_approach')


async def main():
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=2**20)
    await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), sys.stdin)
    ns = {'__name__': 'script'}
    try:
        first = json.loads(await reader.readline())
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
