# SPDX-License-Identifier: GPL-3.0-or-later
"""Runs inside the Flatpak instead of app.py: the same window, which also does what the test outside writes into DIR/ask."""
import json, os, sys
D = sys.argv.pop(1); sys.path.insert(0, '/app/share/pcinterlink/pc/window')
import app as A
from gi.repository import GLib, Graphene, Gtk
made = []; real = A.App
def App(*a, **k): made.append(real(*a, **k)); return made[0]
A.App = App


def words():
    o = []
    def walk(x):
        if isinstance(x, Gtk.Label): o.append(x.get_label())
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(made[0].win); return ' | '.join(o)
def dim():
    """Words that are darker than 0.4 on the dark theme: somebody else's colour got in."""
    o = []
    def walk(x):
        if isinstance(x, Gtk.Label) and x.get_mapped() and x.get_label() and not any(isinstance(p, Gtk.Button) for p in above(x)):
            c = x.get_color(); (c.red + c.green + c.blue) / 3 < .4 and not x.get_ancestor(Gtk.ToggleButton) and o.append(x.get_label())
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(made[0].win); return o
def above(x):
    while x := x.get_parent(): yield x
def click(name):
    b = made[0].win.find('do-' + name)
    if not (b and b.get_mapped() and b.get_sensitive()): return False
    b.emit('clicked'); return True
def shot(name):
    w = made[0].win; p = Gtk.WidgetPaintable.new(w); s = Gtk.Snapshot(); W, H = w.get_width(), w.get_height(); p.snapshot(s, W, H)
    w.get_native().get_renderer().render_texture(s.to_node(), Graphene.Rect().init(0, 0, W, H)).save_to_png(f'{D}/{name}.png'); return [W, H]
def look():
    if os.path.exists(D + '/ask') and made and made[0].win:
        q = open(D + '/ask').read(); os.remove(D + '/ask')
        try: r = eval(q, {**globals(), 'win': made[0].win, 'app': made[0]})
        except Exception as e: r = 'error: ' + repr(e)
        open(D + '/.a', 'w').write(json.dumps(r, default=str)); os.rename(D + '/.a', D + '/answer')
    return True
GLib.timeout_add(30, look); A.main()
