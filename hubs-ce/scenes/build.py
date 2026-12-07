"""Genera i GLB delle stanze di Hubs, con anteprime e manifest, in out/."""
import io, json, math, os, struct
from PIL import Image, ImageDraw, ImageFont

import os
BASE = os.path.dirname(os.path.abspath(__file__))
OUT = f'{BASE}/out'; os.makedirs(OUT, exist_ok=True)
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf'
UP = (0, 1, 0)

def add(a, b): return tuple(x + y for x, y in zip(a, b))
def sub(a, b): return tuple(x - y for x, y in zip(a, b))
def mul(a, s): return tuple(x * s for x in a)
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def lin(c):  # colore sRGB esadecimale -> lineare
    v = [int(c[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]

class Scene:
    def __init__(self):
        self.bin = bytearray(); self.views = []; self.acc = []; self.mats = []; self.matid = {}
        self.images = []; self.textures = []; self.meshes = []; self.nodes = []; self.groups = {}

    def view(self, data, target=None):
        while len(self.bin) % 4: self.bin.append(0)
        v = {'buffer': 0, 'byteOffset': len(self.bin), 'byteLength': len(data)}
        if target: v['target'] = target
        self.bin += data; self.views.append(v); return len(self.views) - 1

    def color(self, hexc, glow=False, unlit=False):
        key = (hexc, glow, unlit)
        if key not in self.matid:
            m = {'name': hexc, 'pbrMetallicRoughness': {'baseColorFactor': lin(hexc) + [1], 'metallicFactor': 0, 'roughnessFactor': .9}}
            if glow: m['emissiveFactor'] = lin(hexc)
            if unlit: m['extensions'] = {'KHR_materials_unlit': {}}
            self.matid[key] = len(self.mats); self.mats.append(m)
        return self.matid[key]

    def picture(self, img):
        b = io.BytesIO(); img.save(b, 'JPEG', quality=86)
        self.images.append({'mimeType': 'image/jpeg', 'bufferView': self.view(b.getvalue())})
        self.textures.append({'source': len(self.images) - 1})
        self.mats.append({'pbrMetallicRoughness': {'baseColorTexture': {'index': len(self.textures) - 1}, 'metallicFactor': 0},
                          'extensions': {'KHR_materials_unlit': {}}})
        return len(self.mats) - 1

    def tri(self, mat, pts, n, uvs, group='visibile'):
        g = self.groups.setdefault((group, mat), ([], [], [], []))
        P, N, T, I = g; base = len(P)
        P.extend(pts); N.extend([n] * len(pts)); T.extend(uvs)
        for k in range(1, len(pts) - 1):
            a, b, c = 0, k, k + 1
            if dot(cross(sub(pts[b], pts[a]), sub(pts[c], pts[a])), n) < 0: b, c = c, b
            I.extend([base + a, base + b, base + c])

    def quad(self, mat, pts, n, group='visibile'):
        self.tri(mat, pts, n, [(0, 1), (1, 1), (1, 0), (0, 0)], group)

    def rect(self, mat, c, n, w, h, off=0.0):
        """Rettangolo verticale su una parete; n punta verso la stanza."""
        r = cross(mul(n, -1), UP); c = add(c, mul(n, off))
        a, b = mul(r, w / 2), (0, h / 2, 0)
        self.quad(mat, [sub(sub(c, a), b), sub(add(c, a), b), add(add(c, a), b), add(sub(c, a), b)], n)

    def box(self, mat, c, size, yaw=0.0):
        sx, sy, sz = (s / 2 for s in size)
        rx, rz = (math.cos(yaw), 0, -math.sin(yaw)), (math.sin(yaw), 0, math.cos(yaw))
        def p(x, y, z): return add(add(add(c, mul(rx, x * sx)), (0, y * sy, 0)), mul(rz, z * sz))
        faces = [(rz, [(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]), (mul(rz,-1), [(1,-1,-1),(-1,-1,-1),(-1,1,-1),(1,1,-1)]),
                 (rx, [(1,-1,1),(1,-1,-1),(1,1,-1),(1,1,1)]), (mul(rx,-1), [(-1,-1,-1),(-1,-1,1),(-1,1,1),(-1,1,-1)]),
                 (UP, [(-1,1,1),(1,1,1),(1,1,-1),(-1,1,-1)]), ((0,-1,0), [(-1,-1,-1),(1,-1,-1),(1,-1,1),(-1,-1,1)])]
        for n, f in faces: self.quad(mat, [p(*v) for v in f], n)

    def node(self, name, pos=(0, 0, 0), yaw=0.0, comps=None, mesh=None):
        n = {'name': name, 'translation': list(pos), 'rotation': [0, math.sin(yaw / 2), 0, math.cos(yaw / 2)]}
        if comps: n['extensions'] = {'MOZ_hubs_components': comps}
        if mesh is not None: n['mesh'] = mesh
        self.nodes.append(n)

    def light(self, pos, color='#ffe2b8', intensity=2.5, rng=11):
        self.node(f'luce-{len(self.nodes)}', pos, comps={'point-light': {'color': color, 'intensity': intensity, 'range': rng, 'decay': 1, 'castShadow': False}})

    def base_lights(self):
        self.node('ambiente', comps={'ambient-light': {'color': '#fff4e6', 'intensity': .8}})
        self.node('cielo', (0, 4, 0), comps={'hemisphere-light': {'skyColor': '#ffffff', 'groundColor': '#6b5a4a', 'intensity': .8}})

    def spawn(self, pos, facing):
        self.node(f'ingresso-{len(self.nodes)}', pos, math.atan2(*facing), {'waypoint': {
            'canBeSpawnPoint': True, 'canBeOccupied': False, 'canBeClicked': False, 'willDisableMotion': False,
            'willDisableTeleporting': False, 'snapToNavMesh': True, 'willMaintainInitialOrientation': False}})

    def chair(self, x, z, facing, color='#7a2f2f'):
        yaw = math.atan2(*facing); l = math.hypot(*facing); fx, fz = facing[0] / l, facing[1] / l
        m, leg = self.color(color), self.color('#2b2b2b')
        self.box(m, (x, .45, z), (.55, .08, .5), yaw)
        self.box(m, (x - fx * .27, .78, z - fz * .27), (.55, .6, .07), yaw)
        self.box(leg, (x, .21, z), (.12, .42, .12), yaw)
        nid = f'posto-{len(self.nodes)}'
        self.node(nid, (x, -.4, z), yaw, {'networked': {'id': nid}, 'waypoint': {
            'canBeSpawnPoint': False, 'canBeOccupied': True, 'canBeClicked': True, 'willDisableMotion': True,
            'willDisableTeleporting': False, 'snapToNavMesh': False, 'willMaintainInitialOrientation': False}})

    def screen(self, c, n, w):
        h = w * 9 / 16
        self.rect(self.color('#15171c'), c, n, w + .2, h + .2, .02)
        self.rect(self.color('#d9dde3', unlit=True), c, n, w, h, .04)
        self.node('schermo', add(c, mul(n, .16)), math.atan2(n[0], n[2]), {'media-frame': {
            'bounds': {'x': w, 'y': h, 'z': .2}, 'mediaType': 'all', 'scaleToBounds': True,
            'align': {'x': 'center', 'y': 'center', 'z': 'center'}}})

    def portrait(self, key, title, author, c, n, height=1.8):
        img = Image.open(f'{BASE}/img/{key}.jpg').convert('RGB')
        w = height * img.width / img.height
        if w > 2.2: height, w = height * 2.2 / w, 2.2
        self.rect(self.color('#b48a3c'), c, n, w + .24, height + .24, .02)
        self.rect(self.color('#2a1d12'), c, n, w + .08, height + .08, .03)
        self.rect(self.picture(img), c, n, w, height, .04)
        label = Image.new('RGB', (768, 192), '#efe6d2'); d = ImageDraw.Draw(label)
        for text, y, size in ((title, 62, 46), (author, 134, 36)):
            f = ImageFont.truetype(FONT, size)
            while d.textlength(text, font=f) > 730: size -= 2; f = ImageFont.truetype(FONT, size)
            d.text((384, y), text, font=f, fill='#231a10', anchor='mm')
        self.rect(self.picture(label), (c[0], c[1] - height / 2 - .38, c[2]), n, .96, .24, .04)
        top = add((c[0], c[1] + height / 2 + .3, c[2]), mul(n, .15))
        self.box(self.color('#fff1cc', glow=True), top, (w * .7, .06, .1), math.atan2(n[0], n[2]))

    def floor(self, poly, nav, floor_color, ceil_color, h):
        fm, cm = self.color(floor_color), self.color(ceil_color)
        uv = [(0, 0)] * len(poly)
        self.tri(fm, [(x, 0, z) for x, z in poly], UP, uv)
        self.tri(cm, [(x, h, z) for x, z in poly], (0, -1, 0), uv)
        self.tri(self.color('#00ff00'), [(x, .01, z) for x, z in nav], UP, uv, group='nav-mesh')
        self.tri(self.color('#ff0000'), [(x, 0, z) for x, z in poly], UP, uv, group='collisione')

    def room(self, w, d, h, wall, floor_color):
        x, z = w / 2, d / 2
        self.floor([(-x, -z), (x, -z), (x, z), (-x, z)], [(-x+.4, -z+.4), (x-.4, -z+.4), (x-.4, z-.4), (-x+.4, z-.4)], floor_color, '#f4efe6', h)
        for c, n, width in (((0, h/2, -z), (0, 0, 1), w), ((0, h/2, z), (0, 0, -1), w),
                            ((-x, h/2, 0), (1, 0, 0), d), ((x, h/2, 0), (-1, 0, 0), d)):
            self.rect(self.color(wall), c, n, width, h)
            self.rect(self.color('#3b2c20'), (c[0], .1, c[2]), n, width, .2, .01)

    def save(self, path):
        for (group, mat), (P, N, T, I) in self.groups.items():
            def acc(data, fmt, ctype, atype, count, target, extra=None):
                a = {'bufferView': self.view(struct.pack(f'<{len(data)}{fmt}', *data), target), 'componentType': ctype, 'count': count, 'type': atype}
                a.update(extra or {}); self.acc.append(a); return len(self.acc) - 1
            flat = lambda L: [v for p in L for v in p]
            bounds = {'min': [min(p[i] for p in P) for i in range(3)], 'max': [max(p[i] for p in P) for i in range(3)]}
            prim = {'attributes': {'POSITION': acc(flat(P), 'f', 5126, 'VEC3', len(P), 34962, bounds),
                                   'NORMAL': acc(flat(N), 'f', 5126, 'VEC3', len(N), 34962),
                                   'TEXCOORD_0': acc(flat(T), 'f', 5126, 'VEC2', len(T), 34962)},
                    'indices': acc(I, 'I', 5125, 'SCALAR', len(I), 34963), 'material': mat}
            self.meshes.append({'primitives': [prim]})
            comps = None
            if group == 'nav-mesh': comps = {'nav-mesh': {}, 'visible': {'visible': False}}
            if group == 'collisione': comps = {'trimesh': {}, 'visible': {'visible': False}}
            self.node(f'{group}-{mat}', comps=comps, mesh=len(self.meshes) - 1)
        while len(self.bin) % 4: self.bin.append(0)
        doc = {'asset': {'version': '2.0', 'generator': 'hubs-ce-scenes'}, 'scene': 0,
               'scenes': [{'nodes': list(range(len(self.nodes)))}], 'nodes': self.nodes, 'meshes': self.meshes,
               'materials': self.mats, 'accessors': self.acc, 'bufferViews': self.views, 'buffers': [{'byteLength': len(self.bin)}],
               'extensionsUsed': ['MOZ_hubs_components', 'KHR_materials_unlit'],
               'extensions': {'MOZ_hubs_components': {'version': 4}}}
        if self.images: doc['images'] = self.images; doc['textures'] = self.textures
        j = json.dumps(doc).encode(); j += b' ' * (-len(j) % 4)
        with open(path, 'wb') as f:
            f.write(struct.pack('<III', 0x46546C67, 2, 28 + len(j) + len(self.bin)))
            f.write(struct.pack('<II', len(j), 0x4E4F534A) + j)
            f.write(struct.pack('<II', len(self.bin), 0x004E4942) + self.bin)

ART = {k: (k, t, a) for k, t, a in json.load(open(f'{BASE}/img/index.json'))}

def gallery(keys, wall, floor_color):
    s = Scene(); s.room(16, 10, 4.5, wall, floor_color); s.base_lights()
    spots = [((x, 2.2, -5), (0, 0, 1)) for x in (-5.4, -1.8, 1.8, 5.4)] + [((-8, 2.2, -.5), (1, 0, 0)), ((8, 2.2, -.5), (-1, 0, 0))]
    for key, (c, n) in zip(keys, spots): s.portrait(*ART[key], c, n)
    for x in (-4, 0, 4): s.light((x, 3.6, -3))
    s.light((0, 3.8, 2.5), '#ffffff', 1.5)
    for x in (-3, 3): s.box(s.color('#5a3d28'), (x, .25, 0), (2.2, .5, .6))
    for x in (-1.5, 0, 1.5): s.spawn((x, 0, 3.5), (0, -1))
    return s

def general():
    s = Scene(); s.room(18, 14, 4.5, '#d8d2c4', '#8a6a4a'); s.base_lights()
    s.screen((0, 2.4, -7), (0, 0, 1), 5.5)
    for x in (-5, 5):
        for z in (-3.5, 3.5): s.light((x, 3.7, z), intensity=2)
    s.box(s.color('#3d5a80'), (0, .012, 0), (7, .02, 7))
    s.box(s.color('#5a3d28'), (0, .4, 0), (1.4, .08, 1.4))
    s.box(s.color('#2b2b2b'), (0, .2, 0), (.2, .4, .2))
    for i in range(10):
        a = math.radians(i * 36 + 18); x, z = 2.7 * math.cos(a), 2.7 * math.sin(a)
        s.chair(x, z, (-x, -z), '#2f5d50')
    for key, (c, n) in zip(('monalisa', 'galileo'), (((-9, 2.2, 0), (1, 0, 0)), ((9, 2.2, 0), (-1, 0, 0)))):
        if key in ART: s.portrait(*ART[key], c, n)
    for x in (-1.5, 0, 1.5): s.spawn((x, 0, 5.5), (0, -1))
    return s

def conference():
    s = Scene(); R, H, N = 12.0, 5.5, 40
    arc = lambda r: [(r * math.cos(math.pi * i / N), r * math.sin(math.pi * i / N)) for i in range(N + 1)]
    s.floor(arc(R), [(x, max(z, .4)) for x, z in arc(R - .4)], '#4a3b52', '#eee9e0', H)
    s.base_lights()
    s.rect(s.color('#2f3e56'), (0, H / 2, 0), (0, 0, 1), 2 * R, H)
    pts = arc(R)
    for i, (p, q) in enumerate(zip(pts, pts[1:])):
        mx, mz = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2; l = math.hypot(mx, mz)
        s.quad(s.color('#cfc6b8' if i % 4 else '#9c7b55'), [(p[0], 0, p[1]), (q[0], 0, q[1]), (q[0], H, q[1]), (p[0], H, p[1])], (-mx / l, 0, -mz / l))
    s.box(s.color('#6b4a30'), (0, .02, 1.5), (7, .04, 2.6))
    s.box(s.color('#3b2618'), (-2.8, .6, 2.2), (.8, 1.2, .5))
    s.screen((0, 3.0, 0), (0, 0, 1), 7)
    for r, count in ((5.0, 8), (7.0, 12), (9.0, 16)):
        half = count // 2
        gap = math.asin(1.0 / r)  # corridoio centrale di 2 m
        for side in (-1, 1):
            for i in range(half):
                off = gap + i * (math.radians(68) - gap) / (half - 1)
                a = math.pi / 2 + side * off; x, z = r * math.cos(a), r * math.sin(a)
                s.chair(x, z, (-x, -z))
    for a in (30, 70, 110, 150):
        s.light((8 * math.cos(math.radians(a)), 4.6, 8 * math.sin(math.radians(a))), intensity=2, rng=12)
    s.light((0, 4.5, 2.5), '#ffffff', 2.5, 9)
    for x in (-.6, 0, .6): s.spawn((x, 0, 10.8), (0, -1))
    return s

def thumb(path, name, keys, plan):
    im = Image.new('RGB', (1920, 1080), '#2b2530'); d = ImageDraw.Draw(im)
    d.text((960, 130), name, font=ImageFont.truetype(FONT, 100), fill='#f4ead5', anchor='mm')
    if keys:
        pics = [Image.open(f'{BASE}/img/{k}.jpg') for k in keys[:4]]
        for p in pics: p.thumbnail((400, 640))
        x = (1920 - sum(p.width + 40 for p in pics) + 40) // 2
        for p in pics:
            d.rectangle((x - 10, 330, x + p.width + 10, 350 + p.height), fill='#b48a3c'); im.paste(p, (x, 340)); x += p.width + 40
    else:
        d.rectangle((660, 270, 1260, 300), fill='#d9dde3')
        rows = ((200, 8), (300, 12), (400, 16)) if plan == 'arco' else ((280, 10),)
        for r, n in rows:
            for i in range(n):
                a = math.pi * (.12 + .76 * i / (n - 1)) if plan == 'arco' else 2 * math.pi * i / n
                x, y = 960 + r * 1.5 * math.cos(a), (380 if plan == 'arco' else 660) + r * math.sin(a) * (1.4 if plan == 'arco' else 1)
                d.ellipse((x - 24, y - 24, x + 24, y + 24), fill='#d98c5f')
    im.save(path, quality=88)

A = ['monalisa', 'ermellino', 'castiglione', 'durer', 'urbino', 'simonetta']
B = ['perla', 'vangogh', 'rembrandt', 'galileo', 'newton', 'mozart']
ROOMS = [
    ('generale', 'Sala Generale', 'Sala di incontro con schermo e posti in cerchio', general(), [], 'cerchio', 24),
    ('rinascimento', 'Galleria del Rinascimento', 'Sei ritratti del Rinascimento', gallery(A, '#7c2f33', '#5b4331'), A, '', 24),
    ('volti', 'Galleria dei Volti', 'Sei ritratti dal Seicento a Van Gogh', gallery(B, '#2f4a5c', '#6a5039'), B, '', 24),
    ('conferenze', 'Sala Conferenze', 'Sala a semicerchio con 36 posti e schermo', conference(), [], 'arco', 50),
]
manifest = []
for key, name, desc, scene, keys, plan, size in ROOMS:
    scene.save(f'{OUT}/{key}.glb'); thumb(f'{OUT}/{key}.jpg', name, keys, plan)
    json.dump({'nota': 'scena generata da script, non modificabile in Spoke'}, open(f'{OUT}/{key}.spoke', 'w'))
    manifest.append([key, name, desc, size])
    seats = sum(n['name'].startswith('posto-') for n in scene.nodes)
    print(f"{name}: {os.path.getsize(f'{OUT}/{key}.glb') // 1024} KB, posti {seats}, luci {sum(n['name'].startswith('luce') for n in scene.nodes)}")
open(f'{OUT}/manifest.tsv', 'w').write(''.join('\t'.join(map(str, r)) + '\n' for r in manifest))
