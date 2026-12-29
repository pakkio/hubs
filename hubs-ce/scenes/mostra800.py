"""La seconda stanza: nove quadri dell'Ottocento, stessa sala di mostra.py.
Uso: python3 mostra800.py scarica   (prende le immagini da Wikimedia Commons in arte800/quadri)
     python3 mostra800.py           (scrive out-mostra800/ e /var/www/hubs-kit/mostra800/)"""
import json, os, shutil, sys, time, urllib.parse, urllib.request

BASE = '/root/hubs-ce-scenes'
DATI = f'{BASE}/arte800'

# titolo, autore, file su Commons, tecnica, misure, dove, racconto, da guardare, curiosità
Q = [
 ('Il 3 maggio 1808', 'Francisco Goya, 1814', 'El Tres de Mayo, by Francisco de Goya, from Prado thin black margin.jpg',
  'olio su tela', '268 × 347 cm', 'Museo del Prado, Madrid',
  'La notte della **repressione francese** dopo la rivolta di Madrid: i soldati di Napoleone fucilano i civili catturati.',
  [('La camicia bianca', 'l\'uomo a braccia alzate è la fonte di luce del quadro.'), ('Il plotone', 'di spalle, senza volto: una macchina più che persone.'), ('La lanterna', 'illumina le vittime e lascia i carnefici in ombra.')],
  'Goya lo dipinse sei anni dopo i fatti. Ha ispirato Manet per L\'esecuzione di Massimiliano e Picasso per Massacro in Corea.'),
 ('La zattera della Medusa', 'Théodore Géricault, 1818-1819', 'JEAN LOUIS THÉODORE GÉRICAULT - La Balsa de la Medusa (Museo del Louvre, 1818-19).jpg',
  'olio su tela', '491 × 716 cm', 'Museo del Louvre, Parigi',
  'Nel 1816 la fregata **Méduse** naufragò al largo della Mauritania. Circa 150 persone finirono su una zattera: ne sopravvissero una quindicina.',
  [('Le due piramidi', 'i corpi salgono dalla morte, a sinistra, fino alla speranza, a destra.'), ('La nave all\'orizzonte', 'un punto minuscolo, l\'Argus.'), ('Il vento', 'gonfia la vela e spinge la zattera lontano dalla salvezza.')],
  'Per studiare i corpi Géricault si fece portare nello studio parti anatomiche dagli ospedali.'),
 ('La Libertà che guida il popolo', 'Eugène Delacroix, 1830', 'La Liberté guidant le peuple - Eugène Delacroix - Musée du Louvre Peintures RF 129 - après restauration 2024.jpg',
  'olio su tela', '260 × 325 cm', 'Museo del Louvre, Parigi',
  'Celebra le **Tre Gloriose** giornate di luglio 1830, che rovesciarono re Carlo X.',
  [('La donna', 'è un\'allegoria, ma sta sulle barricate come una popolana.'), ('Il tricolore', 'i tre colori ritornano nei vestiti dell\'uomo ai suoi piedi.'), ('La folla', 'borghesi, operai e un ragazzo con due pistole.')],
  'La figura è diventata il volto della Francia, la Marianne, ed è finita anche sulle banconote da 100 franchi.'),
 ('La valorosa Téméraire', 'J. M. W. Turner, 1839', 'The Fighting Temeraire, JMW Turner, National Gallery.jpg',
  'olio su tela', '91 × 122 cm', 'National Gallery, Londra',
  'Un vecchio veliero che combatté a **Trafalgar** viene trainato da un rimorchiatore a vapore verso la demolizione.',
  [('Il veliero', 'chiaro, quasi un fantasma.'), ('Il rimorchiatore', 'scuro e basso: il mondo nuovo.'), ('Il tramonto', 'metà del quadro è cielo, e chiude un\'epoca.')],
  'Dal 2020 compare sul retro della banconota da 20 sterline, insieme all\'autoritratto di Turner.'),
 ('Le spigolatrici', 'Jean-François Millet, 1857', 'Jean-François Millet - Gleaners - Google Art Project 2.jpg',
  'olio su tela', '84 × 112 cm', 'Museo d\'Orsay, Parigi',
  'Tre contadine raccolgono le **spighe rimaste** dopo la mietitura, un diritto concesso ai più poveri.',
  [('I tre gesti', 'chinarsi, raccogliere, rialzarsi.'), ('Il fondo', 'il raccolto abbondante, lontano da loro.'), ('La luce', 'bassa e calda, dà alle figure il peso di statue.')],
  'Al Salon del 1857 alcuni critici ci videro una minaccia sociale.'),
 ('Il bacio', 'Francesco Hayez, 1859', 'El Beso (Pinacoteca de Brera, Milán, 1859).jpg',
  'olio su tela', '112 × 88 cm', 'Pinacoteca di Brera, Milano',
  'Due giovani in abiti medievali si salutano con un bacio. È l\'immagine del **Romanticismo italiano** e del Risorgimento.',
  [('L\'abito azzurro', 'una seta dipinta con riflessi straordinari.'), ('Il piede sul gradino', 'lui sta per partire.'), ('L\'ombra', 'oltre l\'arco, forse qualcuno ascolta.')],
  'I colori degli abiti sono stati letti come un omaggio all\'alleanza fra Italia e Francia.'),
 ('Colazione sull\'erba', 'Édouard Manet, 1863', 'Edouard Manet - Luncheon on the Grass - Google Art Project.jpg',
  'olio su tela', '208 × 265 cm', 'Museo d\'Orsay, Parigi',
  'Una donna nuda siede con due uomini vestiti alla moda. Rifiutato dal Salon, fu esposto al **Salon des Refusés**.',
  [('Lo sguardo', 'lei guarda dritto chi osserva.'), ('La natura morta', 'il cesto rovesciato in primo piano.'), ('La profondità', 'la bagnante sullo sfondo è troppo grande per la distanza.')],
  'La composizione del gruppo viene da un\'incisione di Marcantonio Raimondi su disegno di Raffaello.'),
 ('Ballo al Moulin de la Galette', 'Pierre-Auguste Renoir, 1876', 'Renoir, Pierre-Auguste - Dance at Le Moulin de la Galette, 1876.jpg',
  'olio su tela', '131 × 175 cm', 'Museo d\'Orsay, Parigi',
  'Una domenica pomeriggio di **festa a Montmartre**: si balla, si chiacchiera, si beve.',
  [('Le macchie di sole', 'filtrano tra le foglie e cadono su abiti e volti.'), ('Il movimento', 'le coppie si sfocano mentre danzano.'), ('Gli amici', 'molti modelli erano conoscenti del pittore.')],
  'Fu comprato dal pittore e collezionista Gustave Caillebotte, che poi lo lasciò allo Stato francese.'),
 ('Una domenica alla Grande Jatte', 'Georges Seurat, 1884-1886', 'A Sunday on La Grande Jatte, Georges Seurat, 1884.jpg',
  'olio su tela', '208 × 308 cm', 'Art Institute, Chicago',
  'I parigini passeggiano su un\'isola della Senna. È il manifesto del **puntinismo**.',
  [('I punti', 'colori puri accostati, che l\'occhio mescola a distanza.'), ('La bambina in bianco', 'al centro, guarda verso di te.'), ('La scimmietta', 'al guinzaglio della signora in primo piano a destra.')],
  'Seurat vi lavorò circa due anni, con decine di studi preparatori. Morì a soli 31 anni.'),
]


def scheda(t, a, tec, mis, dove, testo, guarda, nota):
    punti = '\n'.join(f'- **{k}**: {v}' for k, v in guarda)
    return (f'# {t}\n*{a}*\n\n## In breve\n| | |\n|---|---|\n| Tecnica | {tec} |\n| Misure | {mis} |\n| Si trova | {dove} |\n\n'
            f'{testo}\n\n## Da guardare\n{punti}\n\n> {nota}\n')


def scarica():
    os.makedirs(f'{DATI}/quadri', exist_ok=True)
    for i, q in enumerate(Q, 1):
        url = 'https://commons.wikimedia.org/wiki/Special:FilePath/' + urllib.parse.quote(q[2].replace(' ', '_')) + '?width=1280'
        req = urllib.request.Request(url, headers={'User-Agent': 'generic-gallery-builder/1.0'})
        with urllib.request.urlopen(req, timeout=60) as r:
            assert r.headers.get_content_type() == 'image/jpeg', r.headers.get_content_type()
            data = r.read(5_000_000)
        with open(f'{DATI}/quadri/q{i}.jpg', 'wb') as f:
            f.write(data)
        print(i, q[0], len(data) // 1024, 'KB')
        time.sleep(3)


def genera():
    # il formato che mostra.py sa leggere
    with open(f'{DATI}/galleria.lua', 'w', encoding='utf-8') as f:
        for t, a, _, *resto in Q:
            f.write(f'{{ titolo = "{t}", autore = "{a}", scheda = [====[\n{scheda(t, a, *resto)}]====] }},\n')
    src = open(f'{BASE}/mostra.py', encoding='utf-8').read()
    for old, new in [
        ("HY = '/root/hyperfy/examples'", f"HY = '{DATI}'"),
        ('/out-mostra\'', '/out-mostra800\''),
        ("'/var/www/hubs-kit/mostra'", "'/var/www/hubs-kit/mostra800'"),
        ("'https://hubs.example.org/kit/mostra'", "'https://hubs.example.org/kit/mostra800'"),
        ("'Nove capolavori, dal Rinascimento a Klimt'", "'Nove capolavori, da Goya a Seurat'"),
        ("'La Mostra', font=font(130", "'L\\'Ottocento', font=font(130"),
        ("'La Mostra', font=font(100", "'L\\'Ottocento', font=font(100"),
        ("/mostra.glb'", "/mostra800.glb'"),
        ("/mostra.jpg'", "/mostra800.jpg'"),
        ("/mostra.spoke'", "/mostra800.spoke'"),
        ("'mostra\\tLa Mostra\\tNove capolavori con le loro schede, come la galleria di Hyperfy\\t24\\n'",
         "'mostra800\\tLa Mostra - Ottocento\\tNove capolavori dell\\'Ottocento con le loro schede\\t24\\n'"),
        ("print(f\"mostra.glb {os.path.getsize(f'{OUT}/mostra.glb')", "print(f\"mostra800.glb {os.path.getsize(f'{OUT}/mostra800.glb')"),
    ]:
        if old.startswith('print'):
            old = old.replace("/mostra.glb'", "/mostra800.glb'")   # già sostituito sopra
        assert old in src, old
        src = src.replace(old, new)
    os.makedirs('/var/www/hubs-kit/mostra800', exist_ok=True)
    shutil.copy(f'{DATI}/notturno.mp3', '/var/www/hubs-kit/mostra800/musica.mp3')
    exec(compile(src, 'mostra800', 'exec'), {'__name__': '__main__'})


if __name__ == '__main__':
    scarica() if sys.argv[1:] == ['scarica'] else genera()
