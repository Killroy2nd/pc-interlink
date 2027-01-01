# SPDX-License-Identifier: GPL-3.0-or-later
"""Colours, typeface, icons, pictures of devices, the rope, the QR code: everything that is drawn."""
import json, math, os
import gi
for _n, _v in dict(Gtk='4.0', Gdk='4.0', Gsk='4.0', Graphene='1.0').items(): gi.require_version(_n, _v)
gi.require_version('Adw', '1'); gi.require_version('PangoCairo', '1.0')
from gi.repository import Adw, Gdk, Graphene, Gsk, Gtk, PangoCairo

HERE = os.path.dirname(os.path.abspath(__file__))
def _find(name):
    """Beside the program when installed, in the project while developing."""
    for d in (HERE, HERE + '/../../shared', HERE + '/../..'):
        if os.path.exists(os.path.join(d, name)): return os.path.join(d, name)
    raise FileNotFoundError(name)

SHAPES = json.load(open(_find('shapes.json')))
APP = dict(l.strip().split('=', 1) for l in open(_find('app.conf')) if '=' in l and l[0] != '#')
THEMES = {
    'dark': dict(bg='#0e1c21', surface='#16282e', raised='#1f353c', line='#35505a', ink='#eef4f2', soft='#a9bcbe', rope='#ffb81c', dark='#a86400', edge='#0e1c21', slack='#7d959b', bad='#ff8c70', badbg='#3a211c', mark='#ffb81c', focus='#ffb81c'),
    'light': dict(bg='#e7edec', surface='#ffffff', raised='#edf2f1', line='#c0cfcf', ink='#10242b', soft='#4a6067', rope='#ffb81c', dark='#a86400', edge='#6b4200', slack='#7a9097', bad='#a8340f', badbg='#fbe6de', mark='#a86400', focus='#a86400')}
now = dict(THEMES['dark'])
_css = Gtk.CssProvider()


def rgba(k):
    c = Gdk.RGBA(); c.parse(now.get(k, k)); return c


def theme(name):
    now.clear(); now.update(THEMES[name])
    # the toolkit must know it too: otherwise cards and dialogs take their text colour from the desktop (black on dark, white on white)
    if Gdk.Display.get_default(): Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK if name == 'dark' else Adw.ColorScheme.FORCE_LIGHT)
    names = {'dark': None, 'edge': None, 'badbg': 'bad-bg'}
    v = ' '.join(f'--{names.get(k, k)}: {c};' for k, c in now.items() if names.get(k, k))
    _css.load_from_string(f':root {{ {v} --on-rope: #1d1400; }}\n' + open(HERE + '/style.css').read())


def setup(display):
    fm = PangoCairo.FontMap.get_default()
    fonts = _find('fonts')
    for f in sorted(os.listdir(fonts)):
        if f.endswith('.ttf'): fm.add_font_file(os.path.join(fonts, f))
    Gtk.StyleContext.add_provider_for_display(display, _css, Gtk.STYLE_PROVIDER_PRIORITY_USER)


def _stroke(w, dash=None):
    s = Gsk.Stroke.new(w); s.set_line_cap(Gsk.LineCap.ROUND if not dash else Gsk.LineCap.BUTT); s.set_line_join(Gsk.LineJoin.ROUND)
    if dash: s.set_dash(dash)
    return s


class Drawn(Gtk.Widget):
    """Something of a fixed size, drawn by hand."""
    def __init__(self, w, h, **k):
        super().__init__(**k); self.w, self.h = w, h
        self.set_valign(Gtk.Align.CENTER); self.set_halign(Gtk.Align.CENTER)
    def do_measure(self, o, _): n = self.w if o == Gtk.Orientation.HORIZONTAL else self.h; return n, n, -1, -1


class Icon(Drawn):
    __gtype_name__ = 'PccIcon'
    def __init__(self, name, size=24):
        super().__init__(size, size); self.path = Gsk.Path.parse(SHAPES['icons'][name]); self.size = size
        self.add_css_class('icon')
    def do_snapshot(self, s):
        k = self.size / 24; s.scale(k, k); s.append_stroke(self.path, _stroke(2), self.get_color())


class Picture(Drawn):
    __gtype_name__ = 'PccPicture'
    def __init__(self, kind, size=40):
        super().__init__(size, size); self.size = size
        self.parts = [(Gsk.Path.parse(p['d']), p) for p in SHAPES['pictures'].get(kind) or SHAPES['pictures']['phone']]
    def do_snapshot(self, s):
        k = self.size / 48; s.scale(k, k)
        for path, p in self.parts:
            if p['fill']: s.append_fill(path, Gsk.FillRule.WINDING, rgba(p['fill']))
            if p['stroke']: s.append_stroke(path, _stroke(p['width']), rgba(p['stroke']))


class Switch(Gtk.Button):
    __gtype_name__ = 'PccSwitch'
    def __init__(self, on):
        super().__init__(css_classes=['sw'], valign=Gtk.Align.CENTER); self.on = on
        self.set_child(Knob(on))


class Knob(Drawn):
    __gtype_name__ = 'PccKnob'
    def __init__(self, on): super().__init__(60, 34); self.on = on
    def do_snapshot(self, s):
        r = Gsk.RoundedRect(); r.init_from_rect(Graphene.Rect().init(0, 0, 60, 34), 17)
        s.push_rounded_clip(r); s.append_color(rgba('rope' if self.on else 'raised'), Graphene.Rect().init(0, 0, 60, 34)); s.pop()
        if not self.on: s.append_border(r, [2] * 4, [rgba('slack')] * 4)
        c = Gsk.PathBuilder(); c.add_circle(Graphene.Point().init(43 if self.on else 17, 17), 11)
        s.append_fill(c.to_path(), Gsk.FillRule.WINDING, rgba('#1d1400' if self.on else 'slack'))


class Rope(Gtk.Widget):
    """Tight when connected, slack when not; a parcel runs along it while a file is on its way."""
    __gtype_name__ = 'PccRope'
    def __init__(self, height=70, thick=1.0):
        super().__init__(hexpand=True, height_request=height); self.k = thick
        self.state, self.sag, self.vel, self.last, self.parcel, self.back = 'on', .04, 0., 0, None, False
        self.add_tick_callback(self._tick)
    def set(self, state, parcel=None, back=False):
        """parcel: how far a file is, 0 to 1; back: it comes from the right."""
        self.state, self.parcel, self.back = state, parcel, back
        if not self.get_mapped(): self.sag = {'on': .04, 'trying': .5}.get(state, 1)
        self.queue_draw()
    def _tick(self, _, clock):
        t = clock.get_frame_time() / 1e6; dt = min(.03, t - self.last if self.last else .016); self.last = t
        goal = .04 if self.state == 'on' else .45 + .25 * math.sin(t * 6) if self.state == 'trying' else 1
        was = self.sag
        if not Gtk.Settings.get_default().props.gtk_enable_animations: self.sag, self.vel = (.5 if self.state == 'trying' else goal), 0
        else: self.vel += ((goal - self.sag) * 190 - self.vel * 13) * dt; self.sag += self.vel * dt
        if abs(was - self.sag) > .0004: self.queue_draw()
        return True
    def do_snapshot(self, s):
        w, h, k = self.get_width(), self.get_height(), self.k
        y0 = 10 * k; y1 = y0 + self.sag * (h - 18) * 1.9
        b = Gsk.PathBuilder(); b.move_to(6, y0); b.quad_to(w / 2, y1, w - 6, y0); p = b.to_path()
        on = self.state in ('on', 'trying')
        s.append_stroke(p, _stroke(12 * k), rgba('edge')); s.append_stroke(p, _stroke(9 * k), rgba('rope' if on else 'slack'))
        s.append_stroke(p, _stroke(9 * k, [2.5, 8]), rgba('dark' if on else 'bg'))
        for x in (8 * k, w - 8 * k):
            c = Gsk.PathBuilder(); c.add_circle(Graphene.Point().init(x, y0), 8 * k); c = c.to_path()
            s.append_fill(c, Gsk.FillRule.WINDING, rgba('rope' if on else 'slack')); s.append_stroke(c, _stroke(2), rgba('edge'))
        if self.parcel is not None and on:
            f = 1 - self.parcel if self.back else self.parcel
            x = 6 + (w - 12) * f; y = (1 - f) ** 2 * y0 + 2 * f * (1 - f) * y1 + f * f * y0
            r = Gsk.RoundedRect(); r.init_from_rect(Graphene.Rect().init(x - 9, y - 9, 18, 18), 3)
            s.push_rounded_clip(r); s.append_color(rgba('ink'), r.bounds); s.pop(); s.append_border(r, [2] * 4, [rgba('bg')] * 4)


class Code(Drawn):
    __gtype_name__ = 'PccCode'
    def __init__(self, rows, size=298): super().__init__(size, size); self.rows = rows; self.add_css_class('qr')
    def do_snapshot(self, s):
        n = len(self.rows); k = self.w / n; b = Gsk.PathBuilder()
        for y, r in enumerate(self.rows):
            x = 0
            while x < n:
                e = x
                while e < n and r[e]: e += 1
                if e > x: b.add_rect(Graphene.Rect().init(x * k, y * k, (e - x) * k, k + .02))
                x = max(e, x + 1)
        s.append_fill(b.to_path(), Gsk.FillRule.WINDING, rgba('#10242b'))
