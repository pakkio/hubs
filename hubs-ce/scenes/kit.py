#!/usr/bin/env python3
"""Kit per Spoke: 40 pezzi di architettura, 10 rocce e un pacchetto di suoni, con anteprime.
Uso: kit.py [cartella di uscita]   (predefinita /var/www/hubs-kit)"""
import json, math, os, random, struct, sys, wave
from PIL import Image, ImageDraw

OUT = sys.argv[1] if len(sys.argv) > 1 else '/var/www/hubs-kit'

# ---------- geometria: solidi convessi; il verso delle facce si calcola da solo ----------
def sub(a, b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])
def dot(a, b): return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]
def cross(a, b): return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])
def unit(a):
    l = math.sqrt(dot(a, a)) or 1
    return (a[0]/l, a[1]/l, a[2]/l)
def mean(p): return tuple(sum(v[i] for v in p) / len(p) for i in range(3))

def solid(color, faces):
    c = mean([v for f in faces for v in f])
    tris = []
    for f in faces:
        for i in range(1, len(f) - 1):
            a, b, d = f[0], f[i], f[i+1]
            n = cross(sub(b, a), sub(d, a))
            if dot(n, n) < 1e-12: continue
            if dot(n, sub(mean((a, b, d)), c)) < 0: b, d = d, b
            tris.append((color, a, b, d))
    return tris

def prism(color, poly, z0, z1):
    """Poligono convesso nel piano XY, estruso lungo Z."""
    a = [(x, y, z0) for x, y in poly]; b = [(x, y, z1) for x, y in poly]
    return solid(color, [a, b] + [[a[i], a[i-1], b[i-1], b[i]] for i in range(len(poly))])

def box(color, x0, y0, z0, x1, y1, z1):
    return prism(color, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], z0, z1)

def tube(color, y0, y1, r0, r1, n=16, cx=0, cz=0):
    ring = lambda y, r: [(cx + r*math.cos(2*math.pi*i/n), y, cz + r*math.sin(2*math.pi*i/n)) for i in range(n)]
    a, b = ring(y0, r0), ring(y1, r1)
    return solid(color, [a, b] + [[a[i], a[i-1], b[i-1], b[i]] for i in range(n)])

def arc(color, r0, r1, a0, a1, z0, z1, cy=0, n=10):
    """Arco in piedi (piano XY), in gradi."""
    out = []
    for i in range(n):
        p, q = (math.radians(a0 + (a1-a0)*k/n) for k in (i, i+1))
        out += prism(color, [(r0*math.cos(p), cy+r0*math.sin(p)), (r1*math.cos(p), cy+r1*math.sin(p)),
                             (r1*math.cos(q), cy+r1*math.sin(q)), (r0*math.cos(q), cy+r0*math.sin(q))], z0, z1)
    return out

def ring_floor(color, r0, r1, a0, a1, y0, y1, n=10):
    """Settore piatto di corona circolare (pavimenti e muri curvi)."""
    out = []
    for i in range(n):
        p, q = (math.radians(a0 + (a1-a0)*k/n) for k in (i, i+1))
        pts = [(r0*math.cos(p), r0*math.sin(p)), (r1*math.cos(p), r1*math.sin(p)),
               (r1*math.cos(q), r1*math.sin(q)), (r0*math.cos(q), r0*math.sin(q))]
        lo = [(x, y0, z) for x, z in pts]; hi = [(x, y1, z) for x, z in pts]
        out += solid(color, [lo, hi] + [[lo[k], lo[k-1], hi[k-1], hi[k]] for k in range(4)])
    return out

# ---------- architettura: modulo 4 m, altezza 3 m, origine al centro della base ----------
PLASTER, BRICK, STONE, WOOD, DARK, TILE, MARBLE, GLASS, ROOF, METAL, GRASS = (
    '#d9d3c5', '#a85a42', '#9a958c', '#9c6b3f', '#5a3d28', '#c9c2b2', '#ece8e0', '#8fc3d9', '#8e3b32', '#4a4e55', '#6f8f4e')
T = .1  # mezzo spessore dei muri

def wall(color, w=4, h=3): return box(color, -w/2, 0, -T, w/2, h, T)

def holed(color, holes):
    """Muro 4x3 con aperture (x0, x1, y0, y1), ordinate da sinistra."""
    out, x = [], -2
    for x0, x1, y0, y1 in holes:
        out += box(color, x, 0, -T, x0, 3, T)
        if y0 > 0: out += box(color, x0, 0, -T, x1, y0, T)
        out += box(color, x0, y1, -T, x1, 3, T)
        x = x1
    return out + box(color, x, 0, -T, 2, 3, T)

def window(holes):
    out = holed(PLASTER, holes)
    for x0, x1, y0, y1 in holes:
        m = (x0+x1)/2
        out += box(GLASS, x0, y0, -.02, x1, y1, .02) + box(DARK, m-.03, y0, -.05, m+.03, y1, .05)
        out += box(STONE, x0-.1, y0-.08, -.16, x1+.1, y0, .16)
    return out

def arch_wall(color):
    out = box(color, -2, 0, -T, -1, 3, T) + box(color, 1, 0, -T, 2, 3, T)
    for i in range(12):
        p, q = (math.pi*k/12 for k in (i, i+1))
        out += prism(color, [(math.cos(p), 1.5+math.sin(p)), (math.cos(p), 3), (math.cos(q), 3), (math.cos(q), 1.5+math.sin(q))], -T, T)
    return out

def stairs(color, steps=15, w=2, rise=3, run=4, rail=False):
    out = []
    for i in range(steps):
        out += box(color, -w/2, 0, run/2 - run*(i+1)/steps, w/2, rise*(i+1)/steps, run/2 - run*i/steps)
        if rail and i % 3 == 1:
            z = run/2 - run*(i+.5)/steps
            out += box(METAL, w/2-.1, rise*(i+1)/steps, z-.03, w/2-.04, rise*(i+1)/steps+1, z+.03)
    return out

def spiral():
    out = tube(METAL, 0, 3.2, .15, .15, 12)
    for i in range(16):
        out += ring_floor(WOOD, .15, 1.5, i*22.5, i*22.5+24, i*.1875, i*.1875+.19, 2)
    return out

def column(color, h=3, r=.25, capital=True):
    out = tube(color, .2, h-.2, r, r*.85)
    if capital:
        out += box(color, -r*1.5, 0, -r*1.5, r*1.5, .2, r*1.5) + box(color, -r*1.5, h-.2, -r*1.5, r*1.5, h, r*1.5)
    return out

def railing(color, w=4):
    out = box(color, -w/2, .95, -.05, w/2, 1.05, .05)
    for i in range(int(w*4)+1):
        x = -w/2 + i*.25
        out += box(color, max(-w/2, x-.025), 0, -.025, min(w/2, x+.025), .95, .025)
    return out

def door(color, frame):
    return (box(frame, -.75, 0, -.12, -.6, 2.35, .12) + box(frame, .6, 0, -.12, .75, 2.35, .12) +
            box(frame, -.6, 2.2, -.12, .6, 2.35, .12) + box(color, -.6, 0, -.04, .6, 2.2, .04) +
            box('#d4af37', .38, 1.0, -.09, .48, 1.1, .09))

def gable(color, w=4, h=1.5, d=4): return prism(color, [(-w/2, 0), (w/2, 0), (0, h)], -d/2, d/2)

ARCH = []  # (categoria, nome, triangoli)
def a(cat, name, tris): ARCH.append((cat, name, tris))

a('Muri', 'Muro intonaco', wall(PLASTER))
a('Muri', 'Muro mattoni', wall(BRICK) + [t for y in range(1, 12) for t in box('#c9a08c', -2, y*.25-.01, -T-.005, 2, y*.25+.01, T+.005)])
a('Muri', 'Muro pietra', wall(STONE))
a('Muri', 'Mezzo muro', wall(PLASTER, 2))
a('Muri', 'Muretto', wall(STONE, 4, 1) + box(MARBLE, -2.05, 1, -.16, 2.05, 1.1, .16))
a('Muri', 'Angolo', box(PLASTER, -2, 0, -2, 2, 3, -1.8) + box(PLASTER, -2, 0, -1.8, -1.8, 3, 2))
a('Muri', 'Muro curvo', ring_floor(PLASTER, 3.8, 4, 225, 315, 0, 3, 14))
a('Muri', 'Muro in vetro', [t for x in (-2, -.7, .6, 1.9) for t in box(METAL, x, 0, -.06, x+.1, 3, .06)] + box(METAL, -2, 0, -.06, 2, .1, .06) + box(METAL, -2, 2.9, -.06, 2, 3, .06) + box(GLASS, -1.95, .1, -.01, 1.95, 2.9, .01))

a('Porte', 'Muro con porta', holed(PLASTER, [(-.7, .7, 0, 2.3)]))
a('Porte', 'Muro con porta doppia', holed(PLASTER, [(-1.3, 1.3, 0, 2.5)]))
a('Porte', 'Muro con arco', arch_wall(PLASTER))
a('Porte', 'Porta legno', door(WOOD, DARK))
a('Porte', 'Porta metallo', door('#8a9099', METAL))
a('Porte', 'Arco in pietra', box(STONE, -1.4, 0, -.25, -1, 2, .25) + box(STONE, 1, 0, -.25, 1.4, 2, .25) + arc(STONE, 1, 1.4, 0, 180, -.25, .25, 2, 14))

a('Finestre', 'Muro con finestra', window([(-.8, .8, 1, 2.3)]))
a('Finestre', 'Muro con due finestre', window([(-1.5, -.4, 1, 2.3), (.4, 1.5, 1, 2.3)]))
a('Finestre', 'Muro con vetrata', window([(-1.6, 1.6, .3, 2.7)]))
a('Finestre', 'Muro con feritoia', window([(-.15, .15, 1, 2.4)]))

a('Pavimenti', 'Pavimento legno', [t for i in range(8) for t in box(WOOD if i % 2 else '#8a5a32', -2+i*.5, -.1, -2, -1.5+i*.5, 0, 2)])
a('Pavimenti', 'Pavimento piastrelle', [t for i in range(4) for j in range(4) for t in box(TILE if (i+j) % 2 else '#6d675d', -2+i, -.1, -2+j, -1+i, 0, -1+j)])
a('Pavimenti', 'Pavimento marmo', box(MARBLE, -2, -.1, -2, 2, 0, 2))
a('Pavimenti', 'Prato', box(GRASS, -2, -.1, -2, 2, 0, 2))
a('Pavimenti', 'Pavimento tondo', tube(TILE, -.1, 0, 2, 2, 32))
a('Pavimenti', 'Pavimento triangolare', solid(WOOD, [[(-2, y, -2), (2, y, -2), (-2, y, 2)] for y in (-.1, 0)] + [[(-2, -.1, -2), (2, -.1, -2), (2, 0, -2), (-2, 0, -2)], [(2, -.1, -2), (-2, -.1, 2), (-2, 0, 2), (2, 0, -2)], [(-2, -.1, 2), (-2, -.1, -2), (-2, 0, -2), (-2, 0, 2)]]))

a('Colonne', 'Colonna classica', column(MARBLE))
a('Colonne', 'Pilastro quadrato', box(STONE, -.25, 0, -.25, .25, 3, .25))
a('Colonne', 'Colonna spezzata', column(MARBLE, 1.3, .3, False) + box(MARBLE, -.45, 0, -.45, .45, .2, .45))
a('Colonne', 'Obelisco', box(STONE, -.6, 0, -.6, .6, .3, .6) + tube(STONE, .3, 3.6, .4, .24, 4) + tube('#d4af37', 3.6, 4, .24, .001, 4))
a('Colonne', 'Trave', box(DARK, -2, 2.75, -.12, 2, 3, .12))

a('Scale', 'Scala dritta', stairs(STONE))
a('Scale', 'Scala con ringhiera', stairs(WOOD, rail=True))
a('Scale', 'Gradini bassi', stairs(STONE, 4, 4, .6, 1.6))
a('Scale', 'Scala a chiocciola', spiral())
a('Scale', 'Rampa', prism(STONE, [(-2, 0), (2, 0), (2, 1.5)], -1, 1))

a('Tetti', 'Tetto a due falde', gable(ROOF))
a('Tetti', 'Tetto a piramide', tube(ROOF, 0, 2, 2.83, .001, 4))
a('Tetti', 'Cupola', [t for i in range(6) for t in tube(MARBLE, 2*math.sin(i*math.pi/12), 2*math.sin((i+1)*math.pi/12), 2*math.cos(i*math.pi/12), max(.001, 2*math.cos((i+1)*math.pi/12)), 24)])

a('Altro', 'Ringhiera', railing(METAL))
a('Altro', 'Balcone', box(STONE, -2, -.15, 0, 2, 0, 1.4) + [(c, (p[0], p[1], p[2]+1.35), (q[0], q[1], q[2]+1.35), (r[0], r[1], r[2]+1.35)) for c, p, q, r in railing(METAL)])
a('Altro', 'Palco', box(DARK, -2, 0, -1.5, 2, .45, 1.5) + box(WOOD, -2.05, .45, -1.55, 2.05, .5, 1.55))

# ---------- rocce: sfere irregolari, sempre uguali a ogni generazione ----------
def rock(seed, color, sx, sy, sz, jitter=.28):
    rnd = random.Random(seed)
    t = (1 + 5 ** .5) / 2
    verts = [unit(v) for v in [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]]
    faces = [(0,11,5),(0,5,1),(0,1,7),(0,7,10),(0,10,11),(1,5,9),(5,11,4),(11,10,2),(10,7,6),(7,1,8),(3,9,4),(3,4,2),(3,2,6),(3,6,8),(3,8,9),(4,9,5),(2,4,11),(6,2,10),(8,6,7),(9,8,1)]
    cache = {}
    def mid(i, j):
        k = (min(i, j), max(i, j))
        if k not in cache:
            cache[k] = len(verts); verts.append(unit(tuple((verts[i][n]+verts[j][n])/2 for n in range(3))))
        return cache[k]
    for _ in range(1):
        faces = [f for i, j, k in faces for f in ((i, mid(i, j), mid(k, i)), (j, mid(j, k), mid(i, j)), (k, mid(k, i), mid(j, k)), (mid(i, j), mid(j, k), mid(k, i)))]
    pts = []
    for v in verts:
        r = 1 + rnd.uniform(-jitter, jitter)
        pts.append((v[0]*r*sx, max(v[1]*r, -.35)*sy, v[2]*r*sz))
    low = min(p[1] for p in pts)
    pts = [(x, y - low, z) for x, y, z in pts]
    return [(color, pts[i], pts[j], pts[k]) for i, j, k in faces]

ROCKS = [('Rocce', n, rock(i + 7, c, *s)) for i, (n, c, s) in enumerate([
    ('Sasso', '#8d8a84', (.3, .25, .35)), ('Masso', '#77736c', (1, .8, .9)), ('Macigno grande', '#6f6a63', (2.2, 1.8, 2)),
    ('Lastra piatta', '#8a857b', (1.6, .3, 1.2)), ('Guglia', '#7b7268', (.6, 2.2, .6)), ('Roccia lunga', '#837d72', (2.4, .7, .8)),
    ('Roccia rossa', '#9a5b43', (1.1, 1, 1)), ('Roccia chiara', '#b5ad9c', (.9, .9, 1.1)), ('Roccia scura', '#4f4c49', (1.3, 1.1, 1))])]
ROCKS.append(('Rocce', 'Gruppo di sassi', [(c, *[(p[0]+dx, p[1], p[2]+dz) for p in pts]) for seed, dx, dz, s in ((31, 0, 0, .6), (32, .8, .3, .35), (33, -.6, .5, .25)) for c, *pts in rock(seed, '#827d74', s, s*.8, s)]))

# ---------- scrittura del kit ----------
def linear(c):
    v = [int(c[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return [x/12.92 if x <= .04045 else ((x+.055)/1.055) ** 2.4 for x in v]

def thumbnail(tris, path):
    view = unit((.8, .65, 1)); right = unit(cross((0, 1, 0), view)); up = cross(view, right); light = unit((.4, 1, .7))
    def split(c, a, b, d, depth=0):
        # facce piccole: l'ordinamento per profondita' sbaglia meno
        if depth < 4 and max(dot(sub(p, q), sub(p, q)) for p, q in ((a, b), (b, d), (d, a))) > .6:
            ab, bd, da = mean((a, b)), mean((b, d)), mean((d, a))
            for t in ((a, ab, da), (ab, b, bd), (da, bd, d), (ab, bd, da)):
                yield from split(c, *t, depth=depth+1)
        else:
            yield c, a, b, d
    faces = []
    for c, a, b, d in tris:
        n = unit(cross(sub(b, a), sub(d, a)))
        if dot(n, view) <= 0: continue
        shade = .45 + .55 * max(0, dot(n, light))
        rgb = tuple(int(int(c[i:i+2], 16) * shade) for i in (1, 3, 5))
        faces += [(dot(mean(t[1:]), view), rgb, t[1:]) for t in split(rgb, a, b, d)]
    pts = [(dot(p, right), dot(p, up)) for t in tris for p in t[1:]]
    x0, x1, y0, y1 = min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)
    k = 460 / max(x1 - x0, y1 - y0)
    img = Image.new('RGB', (512, 512), '#2b2d33'); draw = ImageDraw.Draw(img)
    for _, rgb, t in sorted(faces, key=lambda f: f[0]):
        draw.polygon([(256 + (dot(p, right) - (x0+x1)/2) * k, 256 - (dot(p, up) - (y0+y1)/2) * k) for p in t], fill=rgb, outline=rgb)
    img.resize((256, 256), Image.LANCZOS).save(path)

def slug(s): return ''.join(c if c.isalnum() else '-' for c in s.lower())

def write_kit(name, pieces):
    os.makedirs(f'{OUT}/thumbs', exist_ok=True)
    blob, views, accessors, materials, meshes, nodes, colors = bytearray(), [], [], [], [], [], {}
    def accessor(values, fmt, ctype, atype, count, target, bounds=None):
        data = struct.pack(f'<{len(values)}{fmt}', *values)
        views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(data), 'target': target})
        blob.extend(data + b'\0' * (-len(data) % 4))
        accessors.append({'bufferView': len(views)-1, 'componentType': ctype, 'count': count, 'type': atype, **(bounds or {})})
        return len(accessors) - 1
    for cat, title, tris in pieces:
        prims = []
        for color in dict.fromkeys(t[0] for t in tris):
            if color not in colors:
                m = {'name': color, 'pbrMetallicRoughness': {'baseColorFactor': linear(color) + [1], 'metallicFactor': 0, 'roughnessFactor': .9}}
                if color == GLASS: m['alphaMode'] = 'BLEND'; m['pbrMetallicRoughness']['baseColorFactor'][3] = .35
                colors[color] = len(materials); materials.append(m)
            pos, nor, uv = [], [], []
            for _, a, b, d in (t for t in tris if t[0] == color):
                n = unit(cross(sub(b, a), sub(d, a)))
                for p in (a, b, d):
                    pos.append(p); nor.append(n)
                    uv.append((p[0], -p[1]) if abs(n[2]) > .5 else (p[2], -p[1]) if abs(n[0]) > .5 else (p[0], p[2]))
            flat = lambda l: [v for p in l for v in p]
            bounds = {'min': [min(p[i] for p in pos) for i in range(3)], 'max': [max(p[i] for p in pos) for i in range(3)]}
            prims.append({'attributes': {'POSITION': accessor(flat(pos), 'f', 5126, 'VEC3', len(pos), 34962, bounds),
                                         'NORMAL': accessor(flat(nor), 'f', 5126, 'VEC3', len(nor), 34962),
                                         'TEXCOORD_0': accessor(flat(uv), 'f', 5126, 'VEC2', len(uv), 34962)},
                          'indices': accessor(list(range(len(pos))), 'I', 5125, 'SCALAR', len(pos), 34963), 'material': colors[color]})
        meshes.append({'name': title, 'primitives': prims})
        pid = slug(title)
        thumbnail(tris, f'{OUT}/thumbs/{pid}.png')
        nodes.append({'name': title, 'mesh': len(meshes)-1, 'extensions': {'MOZ_hubs_components': {'kit-piece': {
            'id': pid, 'name': title, 'thumbnailUrl': f'thumbs/{pid}.png', 'tags': [cat]}}}})
    with open(f'{OUT}/{name}.bin', 'wb') as f: f.write(blob)
    with open(f'{OUT}/{name}.gltf', 'w') as f:
        json.dump({'asset': {'version': '2.0', 'generator': 'hubs-ce-kit'}, 'extensionsUsed': ['MOZ_hubs_components'],
                   'scene': 0, 'scenes': [{'nodes': list(range(len(nodes)))}], 'nodes': nodes, 'meshes': meshes, 'materials': materials,
                   'accessors': accessors, 'bufferViews': views, 'buffers': [{'uri': f'{name}.bin', 'byteLength': len(blob)}]}, f)
    print(f'{name}: {len(nodes)} pezzi')

# ---------- suoni: sintetizzati qui, quindi senza diritti di terzi ----------
RATE = 22050
def write_sounds():
    os.makedirs(f'{OUT}/suoni', exist_ok=True)
    rnd = random.Random(1)
    sine = lambda f, t: math.sin(2*math.pi*f*t)
    def noise(smooth, gain):
        state = [0.0]
        def f(t):
            state[0] += (rnd.uniform(-1, 1) - state[0]) * smooth
            return state[0] * gain(t)
        return f
    def notes(fs, step, decay):
        return lambda t: sum(sine(f, t - i*step) * math.exp(-(t - i*step)*decay) for i, f in enumerate(fs) if t >= i*step) * .35
    hits = lambda times, f, decay: (lambda t: sum(sine(f, t-s) * math.exp(-(t-s)*decay) for s in times if t >= s) * .7)
    knock = noise(.25, lambda t: sum(math.exp(-(t-s)*35) for s in (0, .25, .5) if t >= s) * 2)
    drops = [(i*.23 + rnd.random()*.15, rnd.uniform(700, 1500)) for i in range(16)]
    sounds = [
        ('Campana', 'Segnali', 4, notes([440, 880, 1320, 1760], 0, 1.1)),
        ('Carillon', 'Segnali', 3, notes([784, 988, 1175, 1568], .35, 2.5)),
        ('Clic', 'Segnali', .15, hits([0], 1800, 60)),
        ('Successo', 'Segnali', 2, notes([523, 659, 784, 1047], .18, 2.2)),
        ('Errore', 'Segnali', .8, lambda t: (1 if sine(110, t) > 0 else -1) * .3),
        ('Bussata', 'Effetti', 1.1, knock),
        ('Battito', 'Effetti', 4, hits([0, .25, 1, 1.25, 2, 2.25, 3, 3.25], 55, 14)),
        ('Passi', 'Effetti', 4, noise(.12, lambda t: math.exp(-(t % .55)*22) * 2.5)),
        ('Vento', 'Ambiente', 8, noise(.03, lambda t: 1.8 + sine(.25, t))),
        ('Pioggia', 'Ambiente', 8, noise(.6, lambda t: .35)),
        ('Gocce', 'Ambiente', 4, lambda t: sum(sine(f*(1+(t-s)*2), t-s) * math.exp(-(t-s)*30) for s, f in drops if t >= s) * .5),
        ('Sottofondo misterioso', 'Ambiente', 8, lambda t: (sine(55, t) + sine(82.5, t)*.6 + sine(110.5, t)*.4) * .25 * (1 + .5*sine(.125, t))),
    ]
    assets = []
    for title, cat, seconds, fn in sounds:
        n = int(RATE * seconds)
        with wave.open(f'{OUT}/suoni/{slug(title)}.wav', 'wb') as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
            w.writeframes(b''.join(struct.pack('<h', int(max(-1, min(1, fn(i/RATE) * min(1, i/200, (n-i)/200))) * 28000)) for i in range(n)))
        assets.append({'id': slug(title), 'label': title, 'url': f'{slug(title)}.wav', 'type': 'Audio', 'tags': [cat]})
    with open(f'{OUT}/suoni/asset-manifest.json', 'w') as f:
        json.dump({'name': 'Suoni', 'assets': assets, 'tags': [{'label': c, 'value': c} for c in ('Segnali', 'Effetti', 'Ambiente')]}, f)
    print(f'suoni: {len(assets)}')

os.makedirs(OUT, exist_ok=True)
write_kit('architettura', ARCH)
write_kit('rocce', ROCKS)
write_sounds()
