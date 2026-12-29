"""La terza stanza: nove quadri del primo Novecento (solo opere in pubblico dominio).
Riusa mostra800.py. Uso: python3 mostra900.py scarica | python3 mostra900.py"""
import sys

src = open('/root/hubs-ce-scenes/mostra800.py', encoding='utf-8').read()
a, b = src.index('# titolo, autore, file su Commons'), src.index('def scheda(')

Q = r'''Q = [
 ("Il quarto stato", "Giuseppe Pellizza da Volpedo, 1901", "Quarto Stato.jpg",
  "olio su tela", "293 × 545 cm", "Museo del Novecento, Milano",
  "Una folla di **lavoratori in sciopero** avanza verso chi guarda, calma e compatta.",
  [("I tre in testa", "due uomini e una donna con un bambino in braccio."), ("I gesti", "mani aperte: si discute, non si combatte."), ("La luce", "la folla esce dall'ombra verso il chiaro.")],
  "La modella della donna in primo piano fu Teresa, la moglie del pittore."),
 ("La danza", "Henri Matisse, 1910", "Henri Matisse - Dance II (Hermitage Museum).jpg",
  "olio su tela", "260 × 391 cm", "Museo dell'Ermitage, San Pietroburgo",
  "Cinque figure nude danzano in cerchio, con **tre soli colori**: rosso, blu e verde.",
  [("Il cerchio", "due mani quasi si toccano: il giro si interrompe lì."), ("Il colore", "piatto, senza chiaroscuro."), ("Il ritmo", "i corpi si piegano come in una musica.")],
  "Fu commissionata dal collezionista russo Sergej Ščukin per la sua casa di Mosca."),
 ("La città che sale", "Umberto Boccioni, 1910-1911", "The City Rises by Umberto Boccioni 1910.jpg",
  "olio su tela", "199 × 301 cm", "Museum of Modern Art, New York",
  "Cavalli e uomini in un cantiere della periferia di Milano: il primo grande quadro del **Futurismo**.",
  [("Il cavallo rosso", "un vortice al centro."), ("Le pennellate", "filamenti di colore che danno il movimento."), ("Il fondo", "impalcature e ciminiere.")],
  "Boccioni morì nel 1916, cadendo da cavallo durante un'esercitazione militare."),
 ("I grandi cavalli azzurri", "Franz Marc, 1911", "Large Blue Horses.jpg",
  "olio su tela", "106 × 181 cm", "Walker Art Center, Minneapolis",
  "Tre cavalli **azzurri** fra colline rosse: per Marc il colore esprime un'idea, non la realtà.",
  [("Le curve", "cavalli e colline seguono le stesse linee."), ("L'azzurro", "per il pittore era il colore dello spirito."), ("I musi", "chinati, in quiete.")],
  "Marc fondò con Kandinsky il gruppo del Cavaliere azzurro. Morì a Verdun nel 1916."),
 ("Jeanne Hébuterne", "Amedeo Modigliani, 1918", "Amedeo Modigliani - Portrait of Jeanne Hebuterne, Seated, 1918 - Google Art Project.jpg",
  "olio su tela", "—", "—",
  "La giovane pittrice **Jeanne Hébuterne**, compagna di Modigliani negli ultimi anni.",
  [("Il collo", "lungo e sottile."), ("Il volto", "un ovale semplice, quasi una maschera."), ("La linea", "continua ed elegante.")],
  "Jeanne posò per oltre venti ritratti."),
 ("Quadrato nero", "Kazimir Malevič, 1915", "Kazimir Malevich, 1915, Black Suprematic Square, oil on linen canvas, 79.5 x 79.5 cm, Tretyakov Gallery, Moscow.jpg",
  "olio su tela", "80 × 80 cm", "Galleria Tret'jakov, Mosca",
  "Un quadrato nero su fondo bianco: il manifesto del **Suprematismo**, pittura senza oggetti.",
  [("I bordi", "il quadrato non è perfettamente regolare."), ("Le crepe", "il tempo le ha aperte nella vernice."), ("Il bianco", "è spazio, non sfondo.")],
  "Alla mostra del 1915 fu appeso in alto in un angolo, il posto delle icone nelle case russe."),
 ("Senecio", "Paul Klee, 1922", "Paul Klee, 1922, Senecio, oil on gauze, 40.3 × 37.4 cm, Kunstmuseum Basel.jpg",
  "olio su garza", "40 × 37 cm", "Kunstmuseum, Basilea",
  "Un volto fatto di **cerchi, quadrati e triangoli**, fra ritratto e maschera.",
  [("Gli occhi", "rossi, a due altezze diverse."), ("Le sopracciglia", "un triangolo e un arco."), ("I colori", "caldi, a tasselli.")],
  "Klee insegnò al Bauhaus, la scuola di arte e design di Weimar e Dessau."),
 ("Composizione VIII", "Vasilij Kandinskij, 1923", "Kandinsky - Composition 8, July 1923.jpg",
  "olio su tela", "140 × 201 cm", "Museo Guggenheim, New York",
  "Cerchi, linee e angoli: un quadro **astratto** organizzato come una partitura.",
  [("Il grande cerchio", "in alto a sinistra, scuro con alone."), ("Le griglie", "piccole scacchiere sparse."), ("Gli angoli", "acuti e ottusi, come note diverse.")],
  "Per Kandinskij colori e forme avevano un suono."),
 ("Composizione con rosso, blu e giallo", "Piet Mondrian, 1930", "Piet Mondriaan, 1930 - Mondrian Composition II in Red, Blue, and Yellow.jpg",
  "olio su tela", "46 × 46 cm", "Kunsthaus, Zurigo",
  "Solo **linee nere** e campi di colori primari: l'equilibrio senza simmetria.",
  [("Il rosso", "grande, in alto a destra."), ("Il blu e il giallo", "piccoli, fanno da contrappeso."), ("Le linee", "di spessori diversi.")],
  "Mondrian fu tra i fondatori del movimento De Stijl."),
]


'''
src = src[:a] + Q + src[b:]
for old, new in [
    ("f'{BASE}/arte800'", "f'{BASE}/arte900'"),
    ('out-mostra800', 'out-mostra900'), ('hubs-kit/mostra800', 'hubs-kit/mostra900'), ('kit/mostra800', 'kit/mostra900'),
    ('da Goya a Seurat', 'da Pellizza a Mondrian'),
    ("L\\\\'Ottocento", "Il Novecento"),
    ('mostra800.glb', 'mostra900.glb'), ('mostra800.jpg', 'mostra900.jpg'), ('mostra800.spoke', 'mostra900.spoke'),
    ("'mostra800\\\\tLa Mostra - Ottocento\\\\tNove capolavori dell\\\\'Ottocento", "'mostra900\\\\tLa Mostra - Novecento\\\\tNove capolavori del primo Novecento"),
    ('notturno.mp3', 'ragtime.mp3'),
]:
    assert old in src, old
    src = src.replace(old, new)
exec(compile(src, 'mostra900', 'exec'), {'__name__': '__main__'})
