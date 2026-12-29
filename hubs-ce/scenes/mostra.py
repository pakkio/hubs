"""La Mostra per Hubs: i nove quadri della galleria di Hyperfy, ognuno con la sua scheda accanto.
Prende immagini e schede da /root/hyperfy/examples (galleria.lua e quadri/), usa la classe Scene di build.py.
Uso: python3 mostra.py   (scrive out-mostra/: mostra.glb, mostra.jpg, mostra.spoke, manifest.tsv, schede/)"""
import os, re
from PIL import Image, ImageDraw, ImageFont

exec(open('/root/hubs-ce-scenes/build.py').read().split('\nART = ')[0])  # Scene, add, mul, ... senza generare le altre stanze

HY = '/root/hyperfy/examples'
OUT = '/root/hubs-ce-scenes/out-mostra'
os.makedirs(f'{OUT}/schede', exist_ok=True)
WEB = '/var/www/hubs-kit/mostra'                     # servito come https://hubs.example.org/kit/mostra/
URL = 'https://hubs.example.org/kit/mostra'
os.makedirs(WEB, exist_ok=True)
FD = '/usr/share/fonts/truetype/dejavu/'

# ---------- 1. i dati, letti da galleria.lua ----------
lua = open(f'{HY}/galleria.lua', encoding='utf-8').read()
QUADRI = [{'titolo': t, 'autore': a, 'scheda': s.strip()} for t, a, s in re.findall(
    r'titolo = "([^"]+)", autore = "([^"]+)".*?scheda = \[====\[(.*?)\]====\]', lua, re.S)]
assert len(QUADRI) == 9, len(QUADRI)

# ---------- 2. la scheda: markdown semplice -> immagine ----------
GOLD, INK, SOFT, PAPER, RULE = '#8a6416', '#2a2118', '#6b5a48', '#f5eee0', '#d8cbb2'
W, H, M = 1040, 1440, 56

def font(size, bold=False): return ImageFont.truetype(FD + ('DejaVuSerif-Bold.ttf' if bold else 'DejaVuSerif.ttf'), size)

def runs(text):
    """'a **b**, c' -> parole, ognuna lista di pezzi (testo, grassetto): la virgola resta attaccata."""
    out, bold = [], False
    for tok in text.split():
        word = []
        for k, piece in enumerate(tok.split('**')):
            if k: bold = not bold
            piece = piece.replace('*', '')
            if piece: word.append((piece, bold))
        if word: out.append(word)
    return out

def blocks(md):
    """Righe markdown -> blocchi (tipo, contenuto)."""
    out = []
    for line in md.splitlines():
        s = line.strip()
        if not s or re.fullmatch(r'\|[\s|:-]*\|', s): continue          # vuote, intestazione vuota, separatore
        if s.startswith('# '): out.append(('h1', s[2:]))
        elif s.startswith('## '): out.append(('h2', s[3:]))
        elif s.startswith('|'): out.append(('row', [c.strip() for c in s.strip('|').split('|')]))
        elif s.startswith('- '): out.append(('li', ('•', s[2:])))
        elif re.match(r'\d+\. ', s): n, t = s.split(' ', 1); out.append(('li', (n, t)))
        elif s.startswith('> '): out.append(('quote', s[2:]))
        elif s.startswith('*') and s.endswith('*') and not s.startswith('**'): out.append(('sub', s.strip('*')))
        else: out.append(('p', s))
    return out

def draw_card(md, scale):
    im = Image.new('RGB', (W, H), PAPER); d = ImageDraw.Draw(im)
    d.rectangle((10, 10, W - 11, H - 11), outline=GOLD, width=4)
    S = lambda v: max(10, round(v * scale))
    y = M

    def para(text, x0, size, color, bold_all=False, width=None):
        nonlocal y
        width = width or (W - M - x0)
        f, fb = font(S(size)), font(S(size), True)
        line, lw, space = [], 0, d.textlength(' ', font=f)
        pick = lambda b: fb if b or bold_all else f
        def flush():
            nonlocal y, line, lw
            x = x0
            for word in line:
                for piece, b in word:
                    d.text((x, y), piece, font=pick(b), fill=color); x += d.textlength(piece, font=pick(b))
                x += space
            y += S(size) * 1.38; line, lw = [], 0
        for word in runs(text):
            ww = sum(d.textlength(piece, font=pick(b)) for piece, b in word)
            if line and lw + ww > width: flush()
            line.append(word); lw += ww + space
        if line: flush()

    for kind, c in blocks(md):
        if kind == 'h1':
            para(c, M, 46, GOLD, True); y += S(4)
        elif kind == 'sub':
            para(c, M, 27, SOFT); y += S(6)
            d.line((M, y, W - M, y), fill=GOLD, width=2); y += S(14)
        elif kind == 'h2':
            y += S(12); para(c.upper(), M, 25, GOLD, True); y += S(2)
        elif kind == 'row':
            k, v = (c + [''])[:2]
            f = font(S(24), True); d.text((M, y), k, font=f, fill=GOLD)
            yy = y; para(v, M + 230, 24, INK); y = max(y, yy + S(24) * 1.38)
            d.line((M, y - S(5), W - M, y - S(5)), fill=RULE, width=1)
        elif kind == 'li':
            mark, t = c; d.text((M + 6, y), mark, font=font(S(25), True), fill=GOLD)
            para(t, M + 44, 25, INK); y += S(5)
        elif kind == 'quote':
            y += S(10); top = y
            para(c, M + 26, 25, SOFT)
            d.rectangle((M, top, M + 7, y - S(6)), fill=GOLD)
        else:
            y += S(4); para(c, M, 25, INK); y += S(6)
    return im, y

def card(md):
    for scale in [1.5 - .04 * i for i in range(26)]:   # il testo più grande che ci sta
        im, end = draw_card(md, scale)
        if end < H - M: return im
    return im

# ---------- 2b. la scheda completa in HTML, aperta cliccando il quadro ----------
import html as H_
def inline(t):
    t = H_.escape(t)
    t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', t)
    return re.sub(r'\*(.+?)\*', r'<i>\1</i>', t)

def page(i, q):
    body, lst, rows = [], None, []
    def close():
        nonlocal lst, rows
        if lst: body.append(f'</{lst}>'); lst = None
        if rows: body.append('<table>' + ''.join(rows) + '</table>'); rows = []
    for kind, c in blocks(q['scheda']):
        if kind != 'row' and rows: close()
        if kind != 'li' and lst: close()
        if kind == 'h1': body.append(f'<h1>{inline(c)}</h1>')
        elif kind == 'sub': body.append(f'<p class="sub">{inline(c)}</p>')
        elif kind == 'h2': body.append(f'<h2>{inline(c)}</h2>')
        elif kind == 'row': rows.append('<tr>' + ''.join(f'<td>{inline(x)}</td>' for x in c[:2]) + '</tr>')
        elif kind == 'li':
            tag = 'ul' if c[0] == '•' else 'ol'
            if not lst: lst = tag; body.append(f'<{tag}>')
            body.append(f'<li>{inline(c[1])}</li>')
        elif kind == 'quote': body.append(f'<blockquote>{inline(c)}</blockquote>')
        else: body.append(f'<p>{inline(c)}</p>')
    close()
    css = ('body{margin:0;background:#1c1713;color:#f2ead8;font:20px/1.5 Georgia,serif}'
           '.w{display:flex;flex-wrap:wrap;min-height:100vh}.img{flex:1 1 420px;background:#111;display:flex;align-items:center;justify-content:center}'
           '.img img{max-width:100%;max-height:100vh}.t{flex:1 1 420px;padding:24px 36px;max-width:760px}'
           'h1{color:#d4af37;margin:0}h2{color:#d4af37;font-size:22px;text-transform:uppercase;letter-spacing:.05em;margin:24px 0 6px}'
           '.sub{color:#bfb39c;font-style:italic;margin-top:2px}table{border-collapse:collapse}td{padding:3px 16px 3px 0;border-bottom:1px solid #4a3f33}'
           'td:first-child{color:#d4af37}blockquote{margin:20px 0;padding-left:14px;border-left:4px solid #d4af37;font-style:italic}')
    return (f'<!DOCTYPE html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{H_.escape(q["titolo"])}</title><style>{css}</style></head><body><div class="w"><div class="img">'
            f'<img src="q{i}.jpg" alt="{H_.escape(q["titolo"])}"></div><div class="t">{"".join(body)}</div></div></body></html>')

# ---------- 3. la stanza ----------
class Mostra(Scene):
    def plaque(self, c, n, title, author):
        label = Image.new('RGB', (768, 192), '#efe6d2'); d = ImageDraw.Draw(label)
        for text, y, size in ((title, 62, 46), (author, 134, 34)):
            f = font(size)
            while d.textlength(text, font=f) > 730: size -= 2; f = font(size)
            d.text((384, y), text, font=f, fill='#231a10', anchor='mm')
        self.rect(self.picture(label), c, n, .96, .24, .04)

    def exhibit(self, i, q, c, n):
        """Quadro a sinistra, scheda a destra (guardando la parete); c = centro del gruppo a 2 m."""
        r = cross(mul(n, -1), UP)                       # verso destra di chi guarda la parete
        img = Image.open(f'{HY}/quadri/q{i}.jpg').convert('RGB'); img.thumbnail((1280, 1280))
        h = 1.75; w = h * img.width / img.height
        if w > 2.0: h, w = h * 2.0 / w, 2.0
        cw, ch, gap = 1.3, 1.8, .3
        pc = add(c, mul(r, -(cw + gap) / 2)); pc = (pc[0], 2.05, pc[2])
        sc = add(c, mul(r, (w + gap) / 2)); sc = (sc[0], 1.75, sc[2])
        # quadro con cornice dorata
        self.rect(self.color('#b48a3c'), pc, n, w + .22, h + .22, .02)
        self.rect(self.color('#2a1d12'), pc, n, w + .08, h + .08, .03)
        self.rect(self.picture(img), pc, n, w, h, .04)   # copia nella scena: si vede subito, anche prima del caricamento
        # il quadro cliccabile: immagine di Hubs con link alla scheda completa
        img.save(f'{WEB}/q{i}.jpg', quality=88)
        open(f'{WEB}/scheda{i}.html', 'w', encoding='utf-8').write(page(i, q))
        nid = f'quadro-{i}'
        self.node(nid, add(pc, mul(n, .06)), math.atan2(n[0], n[2]), {
            'networked': {'id': nid},
            'image': {'src': f'{URL}/q{i}.jpg', 'controls': True, 'projection': 'flat', 'alphaMode': 'opaque'},
            'link': {'href': f'{URL}/scheda{i}.html'}})
        self.nodes[-1]['scale'] = [max(w, h)] * 3
        self.plaque((pc[0], pc[1] - h / 2 - .36, pc[2]), n, q['titolo'], q['autore'])
        # scheda su un leggio a parete
        im = card(q['scheda']); im.save(f'{OUT}/schede/scheda{i}.jpg', quality=90)
        self.rect(self.color('#3b2c20'), sc, n, cw + .1, ch + .1, .02)
        self.rect(self.picture(im), sc, n, cw, ch, .035)
        # striscia luminosa sopra il quadro
        self.box(self.color('#fff1cc', glow=True), add((pc[0], pc[1] + h / 2 + .28, pc[2]), mul(n, .15)), (w * .7, .06, .1), math.atan2(n[0], n[2]))

LAMP = (-3.2, .9, 3.4)   # sopra la colonna; lo script lampada.lua la mette qui

def build():
    s = Mostra(); WX, WZ, HT = 14, 12, 4.5
    s.room(WX, WZ, HT, '#e8e2d6', '#6b4f3a'); s.base_lights()
    x, z = WX / 2, WZ / 2
    spots = ([((u, 0, -z), (0, 0, 1)) for u in (-4.6, 0, 4.6)] +       # parete di fondo, da sinistra
             [((x, 0, u), (-1, 0, 0)) for u in (-3.9, 0, 3.9)] +        # parete destra, dal fondo
             [((-x, 0, u), (1, 0, 0)) for u in (3.9, 0, -3.9)])         # parete sinistra, verso il fondo
    # ordine di visita: sinistra (dall'ingresso), fondo, destra (verso l'ingresso)
    walk = spots[6:9] + spots[0:3] + spots[3:6]
    for i, (c, n) in enumerate(walk):
        s.exhibit(i + 1, QUADRI[i], c, n)
    # titolo della mostra sulla parete d'ingresso, rivolto verso la sala
    t = Image.new('RGB', (1600, 500), '#1c1713'); d = ImageDraw.Draw(t)
    d.rectangle((14, 14, 1585, 485), outline='#d4af37', width=6)
    d.text((800, 150), 'La Mostra', font=font(130, True), fill='#d4af37', anchor='mm')
    d.text((800, 285), 'Nove capolavori, dal Rinascimento a Klimt', font=font(54), fill='#f2ead8', anchor='mm')
    d.text((800, 385), 'Leggi la scheda accanto, o clicca il quadro per aprirla intera', font=font(38), fill='#bfb39c', anchor='mm')
    s.rect(s.picture(t), (0, 3.2, z), (0, 0, -1), 4.8, 1.5, .03)
    # panche al centro e luci sopra le pareti
    for px in (-2.2, 2.2): s.box(s.color('#5a3d28'), (px, .25, .3), (2.4, .5, .6))
    for u in (-4.6, 0, 4.6): s.light((u, 3.9, -z + 2), intensity=2.2, rng=8)
    for u in (-3.9, 3.9):
        s.light((x - 2, 3.9, u), intensity=2, rng=8); s.light((-x + 2, 3.9, u), intensity=2, rng=8)
    s.light((0, 4, 1.5), '#ffffff', 1.5, 12)
    # giradischi: mobile e piatto nella scena, il lettore audio di Hubs sopra (clic = play/pausa per tutti)
    gx, gz = 3.2, 3.4
    s.box(s.color('#5a3d28'), (gx, .45, gz), (1.0, .9, .6))
    s.box(s.color('#2b2b2b'), (gx, .93, gz), (.8, .06, .5))
    s.box(s.color('#111111'), (gx - .08, .975, gz), (.42, .02, .42))
    s.box(s.color('#c0392b'), (gx - .08, .99, gz), (.12, .01, .12))
    s.box(s.color('#b0b0b0'), (gx + .28, 1.0, gz - .05), (.03, .04, .34))
    s.node('giradischi', (gx, 1.45, gz), 0, {
        'networked': {'id': 'giradischi'},
        'audio': {'src': f'{URL}/musica.mp3', 'controls': True, 'autoPlay': False, 'loop': True}})
    s.nodes[-1]['scale'] = [.6] * 3
    # colonna della lampada: la lampada la mette lo script (clic = accesa/spenta)
    s.box(s.color('#d9d3c5'), (LAMP[0], .45, LAMP[2]), (.5, .9, .5))
    for px in (-1.5, 0, 1.5): s.spawn((px, 0, z - 1.6), (0, -1))
    return s

def thumb(path):
    im = Image.new('RGB', (1920, 1080), '#1c1713'); d = ImageDraw.Draw(im)
    d.text((960, 120), 'La Mostra', font=font(100, True), fill='#d4af37', anchor='mm')
    pics = []
    for i in range(1, 10):
        p = Image.open(f'{HY}/quadri/q{i}.jpg').convert('RGB'); p.thumbnail((360, 330)); pics.append(p)
    for row in range(2):
        items = pics[row * 5:(row + 1) * 5] if row == 0 else pics[5:]
        x = (1920 - sum(p.width + 30 for p in items) + 30) // 2
        for p in items:
            y = 230 + row * 410 + (330 - p.height) // 2
            d.rectangle((x - 8, y - 8, x + p.width + 8, y + p.height + 8), fill='#b48a3c'); im.paste(p, (x, y)); x += p.width + 30
    im.save(path, quality=88)

scene = build()
scene.save(f'{OUT}/mostra.glb'); thumb(f'{OUT}/mostra.jpg')
json.dump({'nota': 'scena generata da script, non modificabile in Spoke'}, open(f'{OUT}/mostra.spoke', 'w'))
open(f'{OUT}/manifest.tsv', 'w', encoding='utf-8').write(
    'mostra\tLa Mostra\tNove capolavori con le loro schede, come la galleria di Hyperfy\t24\n')
print(f"mostra.glb {os.path.getsize(f'{OUT}/mostra.glb') // 1024} KB, quadri {len(QUADRI)}")
