#!/usr/bin/env python3
"""Esegue i bot di Hubs: ogni file .py in /etc/hubs-bots e' un bot in una stanza.

Nello script:
    ROOM = "abc1234"      # codice della stanza, dal suo indirizzo (obbligatorio)
    NAME = "Guida"        # nome mostrato
    EVERY = 600           # secondi tra due on_timer (facoltativo)
    async def on_start(room): ...
    async def on_join(room, user): ...        # qualcuno arriva (anche solo in anticamera)
    async def on_enter(room, user): ...       # qualcuno entra nella stanza
    async def on_leave(room, user): ...
    async def on_chat(room, user, text): ...
    async def on_timer(room): ...

Oggetti (immagini, video, PDF, modelli .glb da un indirizzo pubblico):
    obj = await room.spawn(url, position=(0, 1.5, 0), rotation=(0, 0, 0), scale=1, radius=1.5)
    await obj.set(position=..., rotation=..., scale=...)     # rotazione in gradi
    await obj.remove()
    obj.position, obj.rotation, obj.held_by (utente che l'ha preso, o None)
    await obj.release()                # il bot riprende il controllo
    async def on_grab(room, obj, user): ...       # qualcuno prende l'oggetto
    async def on_approach(room, obj, user): ...   # qualcuno si avvicina entro radius metri
    TICK = 0.2                          # on_tick(room, secondi) mentre c'e' gente
Si usa:  await room.say("testo"),  room.users,  user.name,  user.id,  user.position
"""
import asyncio, collections, glob, importlib.util, itertools, json, math, os, secrets, sys, time, traceback
import websockets

URL = os.environ['HUBS_URL'].replace('https', 'wss') + '/socket/websocket?vsn=2.0.0'


class User:
    def __init__(self, sid, meta):
        self.id = sid
        self.name = (meta.get('profile') or {}).get('displayName') or 'ospite'
        self.in_room = meta.get('presence') == 'room'
        self.position = None


def vec(v):
    x, y, z = v
    return {'x': float(x), 'y': float(y), 'z': float(z)}


class Obj:
    def __init__(self, room, url, position, rotation, scale, radius):
        self.room, self.url, self.radius = room, url, radius
        self.id = secrets.token_hex(4)[:7]
        self.position, self.rotation = tuple(position), tuple(rotation)
        self.scale = scale
        self.held_by, self.near = None, set()
        self.owner_time = time.time() * 1000

    def data(self, first):
        scale = self.scale if isinstance(self.scale, (tuple, list)) else (self.scale,) * 3
        components = {'0': vec(self.position), '1': vec(self.rotation), '2': vec(scale)}
        if first:
            components['3'] = {'src': self.url, 'resolve': True, 'fitToBox': True, 'animate': True, 'fileIsOwned': False}
        d = {'networkId': self.id, 'owner': self.room.me, 'creator': self.room.me, 'lastOwnerTime': self.owner_time,
             'template': '#interactable-media', 'persistent': False, 'parent': None, 'components': components}
        if first:
            d['isFirstSync'] = True
        return d

    async def sync(self, first=False):
        msg = {'dataType': 'u', 'data': self.data(first)}
        if first:
            await self.room.push('naf', msg)
        else:
            await self.room.push('nafr', {'naf': json.dumps(msg)})

    async def set(self, position=None, rotation=None, scale=None):
        if position is not None: self.position = tuple(position)
        if rotation is not None: self.rotation = tuple(rotation)
        if scale is not None: self.scale = scale
        if self.held_by is None:          # non strappare l'oggetto di mano a qualcuno
            await self.sync()

    async def release(self):
        self.held_by, self.owner_time = None, time.time() * 1000
        await self.sync()

    async def remove(self):
        if self.room.objects.pop(self.id, None):
            await self.room.push('naf', {'dataType': 'r', 'data': {'networkId': self.id}})


class Room:
    def __init__(self, bot, mod):
        self.bot, self.mod = bot, mod
        self.topic = f'hub:{mod.ROOM}'
        self.users, self.me, self.ws = {}, None, None
        self.refs = itertools.count(2)
        self.sent = collections.deque(maxlen=5)
        self.objects, self.avatars = {}, {}

    async def spawn(self, url, position=(0, 1.5, 0), rotation=(0, 0, 0), scale=1, radius=1.5):
        if len(self.objects) >= 20:
            raise RuntimeError('troppi oggetti (massimo 20 per bot)')
        obj = Obj(self, url, position, rotation, scale, radius)
        self.objects[obj.id] = obj
        await obj.sync(first=True)
        return obj

    async def resync(self):
        # chi entra dopo non ha ricevuto la creazione: la si ripete
        for delay in (1, 5):
            await asyncio.sleep(delay)
            for obj in list(self.objects.values()):
                if obj.held_by is None:
                    await obj.sync(first=True)

    async def network(self, sender, msg):
        """Aggiornamenti di posizione che arrivano dai partecipanti."""
        if msg.get('dataType') == 'um':
            items = msg['data']['d']
        elif msg.get('dataType') == 'u':
            items = [msg['data']]
        else:
            if msg.get('dataType') == 'r':
                self.objects.pop(msg['data'].get('networkId'), None)
            return
        user = self.users.get(sender)
        if not user:
            return
        for d in items:
            nid, pos = d.get('networkId'), (d.get('components') or {}).get('0')
            if str(d.get('template', '')).endswith('remote-avatar'):
                self.avatars[nid] = sender
            obj = self.objects.get(nid)
            if obj and d.get('owner') == sender:
                grabbed, obj.held_by = obj.held_by is None, user
                if pos:
                    obj.position = (pos['x'], pos['y'], pos['z'])
                if grabbed:
                    await self.call('on_grab', obj, user)
            elif self.avatars.get(nid) == sender and pos:
                user.position = (pos['x'], pos['y'], pos['z'])
                for o in list(self.objects.values()):
                    close = math.hypot(user.position[0] - o.position[0], user.position[2] - o.position[2]) < o.radius
                    if close and sender not in o.near:
                        o.near.add(sender)
                        await self.call('on_approach', o, user)
                    elif not close:
                        o.near.discard(sender)

    async def ticker(self):
        step, start = max(0.1, getattr(self.mod, 'TICK', 1)), time.monotonic()
        while True:
            await asyncio.sleep(step)
            if any(u.in_room for u in self.users.values()):
                await self.call('on_tick', time.monotonic() - start)

    def log(self, *a):
        print(f'[{self.bot}]', *a, flush=True)

    async def push(self, event, payload, topic=None):
        await self.ws.send(json.dumps(['1', str(next(self.refs)), topic or self.topic, event, payload]))

    async def say(self, text):
        # freno: al massimo 5 messaggi ogni 10 secondi, per evitare cicli
        if len(self.sent) == 5 and time.monotonic() - self.sent[0] < 10:
            return self.log('messaggio scartato: troppi in poco tempo')
        self.sent.append(time.monotonic())
        await self.push('message', {'type': 'chat', 'body': str(text)[:2000]})

    async def call(self, name, *args):
        fn = getattr(self.mod, name, None)
        if fn:
            try:
                await asyncio.wait_for(fn(self, *args), 30)
            except Exception:
                self.log(f'errore in {name}:\n{traceback.format_exc()}')

    async def update(self, sid, metas):
        if sid == self.me or not metas:
            return
        old, new = self.users.get(sid), User(sid, metas[-1])
        if old:
            new.position = old.position
        self.users[sid] = new
        if old is None:
            await self.call('on_join', new)
        if new.in_room and not (old and old.in_room):
            self.background.add(t := asyncio.create_task(self.resync()))
            t.add_done_callback(self.background.discard)
            await self.call('on_enter', new)

    async def heartbeat(self):
        while True:
            await asyncio.sleep(25)
            await self.ws.send(json.dumps([None, str(next(self.refs)), 'phoenix', 'heartbeat', {}]))

    async def timer(self):
        while True:
            await asyncio.sleep(max(10, getattr(self.mod, 'EVERY', 3600)))
            await self.call('on_timer')

    async def run(self):
        async with websockets.connect(URL, max_size=2**22) as ws:
            self.ws, self.users, ready = ws, {}, False
            self.objects, self.avatars, self.background = {}, {}, set()
            params = {'profile': {'displayName': getattr(self.mod, 'NAME', 'Bot'), 'avatarId': ''},
                      'push_subscription_endpoint': None, 'auth_token': None, 'perms_token': None,
                      'context': {'mobile': False, 'embed': False, 'hmd': False}, 'hub_invite_id': None}
            await ws.send(json.dumps(['1', '1', self.topic, 'phx_join', params]))
            tasks = [asyncio.create_task(self.heartbeat())]
            try:
                async for raw in ws:
                    _, ref, topic, event, data = json.loads(raw)
                    if topic != self.topic:
                        continue
                    if event == 'phx_reply' and ref == '1':
                        if data['status'] != 'ok':
                            raise RuntimeError(f"ingresso rifiutato: {data['response']}")
                        self.me = data['response'].get('session_id')
                    elif event == 'presence_state':
                        # chi c'e' gia' non genera on_join
                        self.users = {s: User(s, v['metas'][-1]) for s, v in data.items() if s != self.me}
                        if not ready:
                            ready = True
                            self.log('collegato')
                            await self.call('on_start')
                            tasks.append(asyncio.create_task(self.timer()))
                            if hasattr(self.mod, 'on_tick'):
                                tasks.append(asyncio.create_task(self.ticker()))
                    elif event in ('naf', 'nafr'):
                        try:
                            msg = json.loads(data['naf']) if event == 'nafr' else data
                            await self.network(data.get('from_session_id'), msg)
                        except (KeyError, TypeError, ValueError):
                            pass
                    elif event == 'presence_diff':
                        for sid, v in data['joins'].items():
                            await self.update(sid, v['metas'])
                        for sid in data['leaves']:
                            if sid not in data['joins'] and sid in self.users:
                                gone = self.users.pop(sid)
                                for o in self.objects.values():
                                    o.near.discard(sid)
                                    if o.held_by and o.held_by.id == sid:
                                        await o.release()
                                await self.call('on_leave', gone)
                    elif event == 'message' and data.get('type') == 'chat' and data.get('session_id') != self.me:
                        user = self.users.get(data.get('session_id'))
                        if user and isinstance(data.get('body'), str):
                            await self.call('on_chat', user, data['body'])
                    elif event in ('phx_close', 'phx_error'):
                        break
            finally:
                for t in tasks:
                    t.cancel()


async def keep(room):
    delay = 5
    while True:
        started = time.monotonic()
        try:
            await room.run()
        except Exception as e:
            room.log('scollegato:', e)
        delay = 5 if time.monotonic() - started > 60 else min(delay * 2, 300)
        await asyncio.sleep(delay)


async def main():
    rooms = []
    for path in sorted(glob.glob('/etc/hubs-bots/*.py')):
        name = os.path.basename(path)[:-3]
        try:
            spec = importlib.util.spec_from_file_location(f'bot_{name}', path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            assert isinstance(mod.ROOM, str)
            rooms.append(Room(name, mod))
        except Exception:
            print(f'[{name}] non caricato:\n{traceback.format_exc()}', flush=True)
    print(f'{len(rooms)} bot caricati', flush=True)
    await asyncio.gather(*(keep(r) for r in rooms), asyncio.sleep(10**9))

sys.dont_write_bytecode = True
if __name__ == '__main__':
    asyncio.run(main())
