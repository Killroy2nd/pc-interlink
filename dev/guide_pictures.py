# SPDX-License-Identifier: GPL-3.0-or-later
"""The drawings in docs/steam-deck.md: what to press where we cannot take a picture ourselves. Needs Pillow.
The pictures of PC Interlink itself come from tests/deck.py."""
import os
from PIL import Image, ImageDraw, ImageFont
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); OUT = R + '/pc/window/pictures/'; F = R + '/shared/fonts/'
fonts = sorted(os.listdir(F)); pick = lambda *k: next(F + f for f in fonts if all(x in f for x in k) and f.endswith('.ttf'))
font = lambda n, b=False: ImageFont.truetype(pick('Barlow-', 'SemiBold' if b else 'Medium'), n, layout_engine=ImageFont.Layout.BASIC)  # basic: two dashes stay two
BG, CARD, UP, INK, SOFT, ROPE, DARK, RING = '#0e1c21', '#16282e', '#1f353c', '#eef4f2', '#a9bcbe', '#ffb81c', '#1d1400', '#ff5a8a'
def sheet(w, h):
    i = Image.new('RGB', (w, h), BG); d = ImageDraw.Draw(i); d.text((w - 20, h - 14), 'A drawing, not a photo', SOFT, font(17), 'rs'); return i, d
def head(d, x, n, s): d.ellipse((x, 24, x + 40, 64), ROPE); d.text((x + 20, 44), str(n), DARK, font(24, True), 'mm'); d.text((x + 54, 44), s, INK, font(24, True), 'lm')
def menu(d, x, y, w, rows, press):
    d.rounded_rectangle((x, y, x + w, y + 20 + 54 * len(rows)), 14, CARD)
    for k, s in enumerate(rows):
        t = y + 10 + 54 * k
        if s == press: d.rounded_rectangle((x + 10, t + 2, x + w - 10, t + 52), 10, UP, RING, 4)
        d.text((x + 28, t + 27), s, INK if s == press else SOFT, font(22, s == press), 'lm')
def menus(name, *parts):
    i, d = sheet(20 + 400 * len(parts), 400)
    for k, (s, rows, press) in enumerate(parts): x = 30 + 400 * k; head(d, x, k + 1, s); menu(d, x, 90, 350, rows, press)
    i.save(OUT + name)
# 1: the Deck with its STEAM button, then the menu
i, d = sheet(1220, 400); head(d, 30, 1, 'Press STEAM')
d.rounded_rectangle((30, 120, 380, 270), 50, CARD); d.rectangle((105, 135, 305, 255), UP)
for x in (50, 325): d.ellipse((x, 140, x + 34, 174), UP); d.rounded_rectangle((x - 2, 190, x + 36, 228), 6, UP)
d.rounded_rectangle((47, 236, 89, 252), 8, ROPE); d.rounded_rectangle((39, 228, 97, 260), 14, None, RING, 4); d.text((68, 290), 'STEAM, below the left trackpad', INK, font(20), 'lm')
head(d, 430, 2, 'Press Power'); menu(d, 430, 90, 350, ['…', 'Power'], 'Power'); head(d, 830, 3, 'Press Switch to Desktop'); menu(d, 830, 90, 350, ['…', 'Switch to Desktop'], 'Switch to Desktop'); i.save(OUT + 'guide-1-desktop.png')
menus('guide-2-konsole.png', ('App menu, bottom left', ['…', 'System', 'Utilities'], 'System'), ('Press Konsole', ['…', 'Konsole'], 'Konsole'))
# the line, with the questions as Flatpak 1.18 asks them
i, d = sheet(1220, 400); d.rounded_rectangle((30, 30, 1190, 350), 14, '#101416'); y = 66
for s, c, p in (('$ flatpak install --user ~/Downloads/pc-interlink.flatpak', INK, 'Enter'), ('…', SOFT, ''), ('Configure this as new remote \'flathub\' [Y/n]: y', INK, 'y, Enter'), ('…', SOFT, ''), ('Proceed with these changes to the user installation? [Y/n]: y', INK, 'y, Enter'), ('…', SOFT, ''), ('Installation complete.', INK, '')):
    d.text((56, y), s, c, font(24), 'lm')
    if p: w = d.textlength(p, font(22, True)); d.rounded_rectangle((1160 - w - 28, y - 20, 1160, y + 20), 10, UP, RING, 4); d.text((1146, y), p, INK, font(22, True), 'rm')
    y += 42
i.save(OUT + 'guide-3-line.png')
menus('guide-4-discover.png', ('Double-click the file', ['Downloads', 'pc-interlink.flatpak'], 'pc-interlink.flatpak'), ('Press Install', ['PC Interlink', 'Install'], 'Install'))
menus('guide-5-menu.png', ('App menu, bottom left', ['…', 'System', 'Utilities'], 'Utilities'), ('Press PC Interlink', ['…', 'PC Interlink'], 'PC Interlink'))
menus('guide-11-steam.png', ('Right-click PC Interlink', ['…', 'PC Interlink'], 'PC Interlink'), ('Press Add to Steam', ['…', 'Add to Steam'], 'Add to Steam'), ('Game mode: Non-Steam', ['…', 'PC Interlink'], 'PC Interlink'))
