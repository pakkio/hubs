"""Modelli per l'escape room: lampada spenta, lampada accesa (con luce vera), porta."""
import os
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'build.py')).read().split('\nART = ')[0]
exec(src)
OUT = '/var/www/hubs-modelli'

for name, on in (('lampada-spenta', False), ('lampada-accesa', True)):
    s = Scene()
    metal = s.color('#3a3a3a')
    s.box(metal, (0, .03, 0), (.36, .06, .36))
    s.box(metal, (0, .3, 0), (.06, .5, .06))
    s.box(s.color('#ffd873', glow=True, unlit=True) if on else s.color('#6d6558'), (0, .62, 0), (.46, .3, .46))
    if on:
        s.light((0, .62, 0), '#ffd27a', 6, 8)
    s.save(f'{OUT}/{name}.glb')

s = Scene()
s.box(s.color('#6b4226'), (0, 1.1, 0), (1.1, 2.2, .08))
for z in (.05, -.05):
    for y in (.6, 1.6):
        s.box(s.color('#82532f'), (0, y, z), (.8, .75, .02))
    s.box(s.color('#d4af37'), (.38, 1.1, z * 1.6), (.12, .08, .06))
s.save(f'{OUT}/porta.glb')
