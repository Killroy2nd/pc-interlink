# SPDX-License-Identifier: GPL-3.0-or-later
"""Real drags: pointer pressed in one window, moved, released over ours. GNOME's own compositor (mutter) without a screen,
with a pointer that exists only there; no graphics card, no real desktop.      dev/drag.sh"""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import net
from net import Device, ROOT, sh, wait

net.enter()
if os.path.isdir('/dev/dri'): sh('mount -t tmpfs t /dev/dri')
S = '/mnt/screen'; os.makedirs(S + '/run', mode=0o700)
os.environ.update(XDG_RUNTIME_DIR=S + '/run', XDG_CONFIG_HOME=S + '/config', XDG_DATA_HOME=S + '/data', XDG_CACHE_HOME=S + '/cache', PCSUITE_STATUS=S + '/status', GSK_RENDERER='cairo', GDK_BACKEND='wayland', WAYLAND_DISPLAY='test', GTK_A11Y='none', ADW_DISABLE_PORTAL='1', GDK_DEBUG='no-portals', GSETTINGS_BACKEND='memory', LIBGL_ALWAYS_SOFTWARE='1', GIO_USE_VFS='local')
open(S + '/bus.conf', 'w').write(f'<busconfig><type>session</type><listen>unix:path={S}/bus</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>')
bus = subprocess.Popen(['dbus-daemon', '--nofork', '--config-file=' + S + '/bus.conf']); os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={S}/bus'
while not os.path.exists(S + '/bus'): time.sleep(.02)
W, H = 1700, 900
comp = subprocess.Popen(['mutter', '--headless', '--wayland', '--no-x11', '--wayland-display=test', f'--virtual-monitor={W}x{H}'], stdout=open(S + '/mutter.log', 'w'), stderr=subprocess.STDOUT, env={k: v for k, v in os.environ.items() if k != 'WAYLAND_DISPLAY'})
for _ in range(400):
    if os.path.exists(S + '/run/test'): break
    assert comp.poll() is None, open(S + '/mutter.log').read()[-1500:]
    time.sleep(.05)
pc = Device('Workbench', '10.9.0.1', kind='pc', desktop=True); HOME = os.environ['HOME'] = pc.dir
os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={S}/bus'
sys.path.insert(0, os.environ.get('WINDOW', ROOT + '/pc/window'))
import app as A
from gi.repository import Gdk, Gio, GLib, Gtk
loop = GLib.MainContext.default(); bad = 0


def run(secs=.1):
    t = time.time()
    while time.time() - t < secs: loop.iteration(False) or time.sleep(.003)
def until(f, secs=6):
    t = time.time()
    while time.time() - t < secs:
        run(.04)
        try:
            if f(): return True
        except (AttributeError, IndexError, KeyError, TypeError): pass
    return False
def check(what, ok):
    global bad
    print('ok  ' if ok else 'FAIL', what, '' if ok else '   ' + str(words())[:300], flush=True); bad += not ok; return ok
def words():
    o = []
    def walk(x):
        if isinstance(x, Gtk.Label) and x.get_mapped(): o.append(x.get_label())
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(app.win); return ' | '.join(o)


# ---- the pointer
B = Gio.bus_get_sync(Gio.BusType.SESSION); RD = 'org.gnome.Mutter.RemoteDesktop'
def call(path, iface, m, args=None):
    return B.call_sync(RD, path, iface, m, args, None, 0, 5000, None)
assert until(lambda: call('/org/gnome/Mutter/RemoteDesktop', 'org.freedesktop.DBus.Peer', 'Ping') is not None), 'no pointer from mutter'
SESS = call('/org/gnome/Mutter/RemoteDesktop', RD, 'CreateSession').unpack()[0]; call(SESS, RD + '.Session', 'Start')
here = [0, 0]
def rel(dx, dy): call(SESS, RD + '.Session', 'NotifyPointerMotionRelative', GLib.Variant('(dd)', (dx, dy)))
def to(x, y, steps=1):
    x0, y0 = here
    for i in range(1, steps + 1):
        nx, ny = x0 + (x - x0) * i / steps, y0 + (y - y0) * i / steps; rel(nx - here[0], ny - here[1]); here[:] = nx, ny; run(.02)
def button(down): call(SESS, RD + '.Session', 'NotifyPointerButton', GLib.Variant('(ib)', (0x110, down))); run(.05)
rel(-9999, -9999); run(.2)


class Source:
    """A window of another program; finds out where on the screen it is by touching it."""
    def __init__(self, kind, what):
        self.p = subprocess.Popen([sys.executable, ROOT + '/tests/source.py', kind, json.dumps(what)], stdout=subprocess.PIPE, text=True, bufsize=1); os.set_blocking(self.p.stdout.fileno(), False); self.said = []; self.at = None
        t = time.time()
        while not self.at and time.time() - t < 15:
            for x in range(60, W, 120):
                for y in range(50, H, 100):
                    to(x, y); self.hear()
                    if self.at: break
                if self.at: break
        assert self.at, 'the other window never showed up'
    def hear(self):
        while l := self.p.stdout.readline():
            self.said.append(l.strip())
            if l.startswith('at '): x, y = map(int, l.split()[1:]); self.at = (here[0] - x, here[1] - y)
    def grab(self): to(self.at[0] + 130, self.at[1] + 80); run(.1); button(True); to(self.at[0] + 130, self.at[1] + 110, 4); to(self.at[0] + 130, self.at[1] + 125, 4); self.hear(); assert until(lambda: self.hear() or 'begin' in self.said), 'the drag did not begin'
    def end(self): self.p.kill(); self.p.wait()
def origin():
    """Where our window is."""
    at = []; m = Gtk.EventControllerMotion(); f = lambda _, x, y: at.append((here[0] - x, here[1] - y)); m.connect('enter', f); m.connect('motion', f); app.win.add_controller(m)
    for x in range(40, W, 100):
        for y in range(40, H, 100):
            to(x, y); run(.03)
            if at: run(.05); app.win.remove_controller(m); return at[-1]
    raise AssertionError('our window is nowhere')


def make(name, size=20_000):
    p = f'{HOME}/out/{name}'; os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'wb').write(os.urandom(size)); return p


app = A.App(socket=pc.sock); app.register(None); app.activate()
phone = Device('Pocket', '10.9.0.2', kind='phone'); r = net.pair(pc, phone); assert r[0]['step'] == 'done', r
check('window and line', until(lambda: app.win.s and app.win.peer()['state'] == 'on')); app.win.maximize(); run(.6)
n = 0


def arrived(d, name): return any(x['name'] == name and x['ok'] for x in d.status()['past'])
def spot(name):
    """The middle of a widget, seen from the window."""
    w = app.win.find(name) if isinstance(name, str) else name; ok, r = w.compute_bounds(app.win); return r.get_x() + r.get_width() / 2, r.get_y() + r.get_height() / 2
def box_(): # the dashed one
    def walk(x):
        if 'drop' in x.get_css_classes(): return x
        k = x.get_first_child()
        while k:
            if f := walk(k): return f
            k = k.get_next_sibling()
    return walk(app.win)
def drag(src, at, busy=False, shot=None, over=None):
    """From the other window to a place in ours. busy: the phone has news the whole time."""
    src.grab(); x, y = at() if callable(at) else at; tx, ty = O[0] + x, O[1] + y; x0, y0 = here
    for i in range(1, 16):
        if busy: phone.ask('say', peer=pc.fp_, msg={'t': 'battery', 'pct': 20 + (drag.n + i) % 70, 'charging': False})
        to(x0 + (tx - x0) * i / 15, y0 + (ty - y0) * i / 15); run(.05)
    drag.n += 15
    if busy:
        for i in range(6): phone.ask('say', peer=pc.fp_, msg={'t': 'battery', 'pct': 20 + (drag.n + i) % 70, 'charging': True}); run(.08)
        phone.ask('say', peer=pc.fp_, msg={'t': 'battery', 'pct': 99, 'charging': True})
    if over: run(.3); over()
    button(False); run(.4); src.hear()
drag.n = 0
def file_(what, kind, at, page='home', busy=False):
    """One file, dragged there: does it arrive?"""
    global n, O
    n += 1; name = f'card-{n}.png'; app.show_page(page); run(.3); O = origin(); s = Source(kind, [make(name)])
    drag(s, at, busy); check(what, until(lambda: arrived(phone, name), 4)); s.end(); run(.2)


file_('on the dashed box', 'files', lambda: spot(box_())); file_('on it, as a list of addresses', 'uris', lambda: spot(box_()))
for i in range(3): file_(f'on it, with news from the phone arriving ({i + 1})', 'files', lambda: spot(box_()), busy=True)
file_('on the button inside it', 'files', lambda: spot('do-choose')); file_('beside it, on the list of devices', 'files', lambda: (app.win.get_width() - 150, 300)); file_('on the left edge', 'files', (90, 500))
for p in A.PAGES[1:]: file_('page ' + p, 'files', lambda: (app.win.get_width() * .3, 650), p)
def shot(name):
    from gi.repository import Graphene
    w = app.win; s = Gtk.Snapshot(); X, Y = w.get_width(), w.get_height(); Gtk.WidgetPaintable.new(w).snapshot(s, X, Y); w.get_native().get_renderer().render_texture(s.to_node(), Graphene.Rect().init(0, 0, X, Y)).save_to_png(f'{ROOT}/pc/window/pictures/{name}.png')
def other(what, kind, l, says, at=(400, 400), over=None):
    global O
    app.win._layer('toast', None); O = origin(); s = Source(kind, l); drag(s, at, over=over); ok = check(what, until(lambda: says in words(), 4)); s.end(); run(.2); return ok
past = len(phone.status()['past']); os.makedirs(HOME + '/out/a folder', exist_ok=True)
other('a folder: says why not', 'files', [HOME + '/out/a folder'], 'Folders cannot be sent yet'); other('an address in the web', 'uris', ['https://example.org/x.png'], 'address in the web'); other('text', 'text', ['just words'], 'That is text, not a file'); other('a file that is not there', 'uris', ['/nowhere/at-all.txt'], 'not a file on this PC')
other('a folder and two files', 'files', [HOME + '/out/a folder', make('with-1.txt'), make('with-2.txt')], 'The other 2 are on their way'); check('both came', until(lambda: arrived(phone, 'with-1.txt') and arrived(phone, 'with-2.txt')) and len(phone.status()['past']) == past + 2)
# what is seen meanwhile, and that the page waits
def look(): check('the overlay says to whom', 'Drop to send to Pocket' in words()); run(.6); shot('35-drop'); pc.ask('rename', name='Bench'); run(.4); check('the page waits while something hovers', 'Bench' not in words())
other('dropped', 'files', [make('seen.txt')], 'Bench', (400, 300), look); check('and is drawn afterwards', not app.win.hover and 'Drop to send' not in words())
# taken away again without dropping
O = origin(); s = Source('files', [make('never.txt')]); s.grab(); to(O[0] + 500, O[1] + 400, 8); run(.2); check('hovering', 'Drop to send' in words()); to(W - 20, 20, 8) if O[0] + app.win.get_width() < W - 60 else to(s.at[0] + 100, s.at[1] + 80, 8); run(.3); check('gone when it leaves', 'Drop to send' not in words()); button(False); run(.5); s.end(); check('nothing was sent', not any(x['name'] == 'never.txt' for x in phone.status()['past'] + pc.status()['outs']))
# two devices: where one lets go decides
tab = Device('Slate', '10.9.0.3', kind='phone'); r = net.pair(pc, tab); assert r[0]['step'] == 'done', r
until(lambda: len(app.win.peers()) == 2 and all(p['state'] == 'on' for p in app.win.peers())); names = [p['name'] for p in app.win.peers()]; dev = {'Pocket': phone, 'Slate': tab}
for i, k in enumerate(names):
    f = f'for-{k}.txt'; other('two devices: ' + k, 'files', [make(f)], 'PC Interlink', lambda: (app.win.get_width() * (.25 + .5 * i), 500), (lambda: shot('36-drop-two')) if i else None)
    check(f'{f} went to {k} only', until(lambda: arrived(dev[k], f)) and not arrived(dev[names[1 - i]], f))
tab.stop(); until(lambda: any(p['state'] != 'on' for p in app.win.peers())); other('one that is away', 'files', [make('later.txt')], 'Goes by itself once', lambda: (app.win.get_width() * (.25 + .5 * names.index('Slate')), 500)); tab.start(); check('it goes when it is back', until(lambda: arrived(tab, 'later.txt'), 12))
for d in ('Pocket', 'Slate'): pc.ask('forget', peer=dev[d].fp_)
until(lambda: not app.win.peers()); other('no device yet', 'files', [make('nobody.txt')], 'First add your phone')
print(f'{bad} bad' if bad else 'all good', flush=True); app.win.close(); run(.3)
for d in list(Device.all): d.end()
for p in (comp, bus): p.kill()
os._exit(bool(bad))
