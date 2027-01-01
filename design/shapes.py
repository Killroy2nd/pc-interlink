# SPDX-License-Identifier: GPL-3.0-or-later
"""Takes the icons and device pictures out of the design page, so that both apps draw the very same ones.
Writes shared/shapes.json: icons as paths for a line of width 2 in a field of 24, pictures in a field of 48."""
import json, os, re
here = os.path.dirname(os.path.abspath(__file__))
t = open(here + '/index.html').read()
num = lambda e, k, d=0: float((re.search(rf'\b{k}="([-\d.]+)"', e) or [0, d])[1])


def path(e):
    if e.startswith('<path'): return re.search(r' d="([^"]+)"', e)[1]
    if e.startswith('<circle'):
        x, y, r = num(e, 'cx'), num(e, 'cy'), num(e, 'r')
        return f'M{x - r:g} {y:g}a{r:g} {r:g} 0 1 0 {2 * r:g} 0a{r:g} {r:g} 0 1 0 {-2 * r:g} 0z'
    x, y, w, h, r = (num(e, k) for k in ('x', 'y', 'width', 'height', 'rx'))
    if not r: return f'M{x:g} {y:g}h{w:g}v{h:g}h{-w:g}z'
    a = lambda dx, dy: f'a{r:g} {r:g} 0 0 1 {dx:g} {dy:g}'
    return f'M{x + r:g} {y:g}h{w - 2 * r:g}{a(r, r)}v{h - 2 * r:g}{a(-r, r)}h{2 * r - w:g}{a(-r, -r)}v{2 * r - h:g}{a(r, -r)}z'


def block(name):
    b = t[t.index(f'const {name}={{'):]; b = b[:b.index('\n};')]
    return {k: re.findall(r'<[^>]+>', v) for k, v in re.findall(r"(\w+):'([^']+)'", b)}


color = lambda e, k: (re.search(rf'{k}="var\(--([\w-]+)\)"', e) or [0, ''])[1]
icons = {k: ''.join(path(e) for e in v) for k, v in block('P').items()}
pics = {k: [{'d': path(e), 'fill': color(e, 'fill'), 'stroke': color(e, 'stroke'), 'width': num(e, 'stroke-width')} for e in v] for k, v in block('D').items()}
json.dump({'icons': icons, 'pictures': pics}, open(here + '/../shared/shapes.json', 'w'), indent=1)
print(len(icons), 'icons,', len(pics), 'pictures')
