import json, os, time, urllib.parse, urllib.request
from PIL import Image, ImageDraw, ImageFont
W = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'img'); os.makedirs(W, exist_ok=True)
# chiave, etichetta, autore, file su Wikimedia Commons
P = [
 ('monalisa','Mona Lisa','Leonardo da Vinci','Mona Lisa, by Leonardo da Vinci, from C2RMF retouched.jpg'),
 ('castiglione','Baldassare Castiglione','Raffaello','Baldassare Castiglione, by Raffaello Sanzio, from C2RMF retouched.jpg'),
 ('ermellino',"Dama con l'ermellino",'Leonardo da Vinci','Lady with an Ermine - Leonardo da Vinci (adjusted levels).jpg'),
 ('durer','Autoritratto, 1500','Albrecht Durer','Albrecht Dürer - 1500 self-portrait (High resolution and detail).jpg'),
 ('urbino','Federico da Montefeltro','Piero della Francesca','Piero della Francesca 044.jpg'),
 ('simonetta','Ritratto di giovane donna','Sandro Botticelli','Sandro Botticelli 069.jpg'),
 ('perla',"Ragazza con l'orecchino di perla",'Johannes Vermeer','1665 Girl with a Pearl Earring.jpg'),
 ('vangogh','Autoritratto, 1889','Vincent van Gogh','Vincent van Gogh - Self-Portrait - Google Art Project.jpg'),
 ('rembrandt','Autoritratto','Rembrandt','Rembrandt van Rijn - Self-Portrait - Google Art Project.jpg'),
 ('galileo','Galileo Galilei','Justus Sustermans','Justus Sustermans - Portrait of Galileo Galilei, 1636.jpg'),
 ('newton','Isaac Newton','Godfrey Kneller','GodfreyKneller-IsaacNewton-1689.jpg'),
 ('mozart','W. A. Mozart','Barbara Krafft','Wolfgang-amadeus-mozart 1.jpg'),
]
ok = []
for key, title, author, name in P:
    out = f'{W}/{key}.jpg'
    if not os.path.exists(out):
        url = 'https://commons.wikimedia.org/wiki/Special:FilePath/' + urllib.parse.quote(name) + '?width=960'
        for attempt in range(3):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'scene-builder/1.0'}), timeout=40) as r:
                    data = r.read(15_000_000)
                open(out + '.raw', 'wb').write(data)
                im = Image.open(out + '.raw').convert('RGB'); im.thumbnail((1024, 1024)); im.save(out, quality=86)
                os.remove(out + '.raw'); break
            except Exception as e:
                print(key, 'tentativo', attempt + 1, type(e).__name__, getattr(e, 'code', ''))
                time.sleep(5 * (attempt + 1))
        time.sleep(2)
    if os.path.exists(out): ok.append((key, title, author))
json.dump(ok, open(f'{W}/index.json', 'w'))
sheet = Image.new('RGB', (1500, 360 * ((len(ok) + 4) // 5)), '#222')
d = ImageDraw.Draw(sheet); f = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 16)
for i, (k, t, a) in enumerate(ok):
    im = Image.open(f'{W}/{k}.jpg'); im.thumbnail((290, 320)); x, y = (i % 5) * 300, (i // 5) * 360
    sheet.paste(im, (x + 5, y + 5)); d.text((x + 5, y + 335), f'{k}: {t}', font=f, fill='white')
sheet.save(f'{W}/sheet.jpg', quality=80)
print(len(ok), 'ritratti su', len(P))
