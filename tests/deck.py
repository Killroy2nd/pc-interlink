# SPDX-License-Identifier: GPL-3.0-or-later
"""The window on a screen as large as that of a Steam Deck, used with a finger: linking with another PC, what is said in a Flatpak and in game mode.

  dev/run.sh python3 tests/deck.py      pictures go to pc/window/pictures/deck-*.png"""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import net
from net import Device, ROOT, wait

net.enter()
S = '/mnt/screen'; os.makedirs(S + '/run', mode=0o700)
os.environ.update(XDG_RUNTIME_DIR=S + '/run', XDG_CONFIG_HOME=S + '/config', XDG_DATA_HOME=S + '/data', PCSUITE_STATUS=S + '/status', GSK_RENDERER='cairo', GDK_BACKEND='wayland', WAYLAND_DISPLAY='test', GTK_A11Y='none', ADW_DISABLE_PORTAL='1', GIO_USE_VFS='local', GSETTINGS_BACKEND='memory', PCINTERLINK_PLACE='flatpak deck')
open(S + '/bus.conf', 'w').write(f'<busconfig><type>session</type><listen>unix:path={S}/bus</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>')
bus = subprocess.Popen(['dbus-daemon', '--nofork', '--config-file=' + S + '/bus.conf']); os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={S}/bus'
weston = subprocess.Popen(['weston', '--backend=headless', '--shell=kiosk', '--width=1280', '--height=800', '--socket=test', '--idle-time=0'], stdout=open(S + '/weston.log', 'w'), stderr=subprocess.STDOUT)
for _ in range(200):
    if os.path.exists(S + '/run/test'): break
    time.sleep(.05)
me = Device('Steam Deck', '10.9.0.1', kind='deck', desktop=True, mdns=True); HOME = os.environ['HOME'] = me.dir
sys.path.insert(0, ROOT + '/pc/window')
import app as A
from gi.repository import GLib, Graphene, Gtk
OUT = ROOT + '/pc/window/pictures'; loop = GLib.MainContext.default(); bad = []; good = 0


def run(secs=.15):
    t = time.time()
    while time.time() - t < secs: loop.iteration(False) or time.sleep(.005)
def words():
    o = []
    def walk(x):
        if isinstance(x, Gtk.Label): o.append(x.get_label())
        if isinstance(x, Gtk.Entry): o.append(x.get_text())
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(app.win); return ' | '.join(o)
def has(*t): return all(x in words() for x in t)
def check(what, ok):
    global good
    if ok: good += 1
    else: bad.append(what); print('FAIL', what, '::', words()[:600], flush=True); shot(f'fail-{len(bad)}')
def until(what, f, secs=12):
    t = time.time()
    while time.time() - t < secs:
        run(.05)
        try:
            if f(): return check(what, True)
        except (AttributeError, IndexError, KeyError, TypeError): pass
    check(what, False)
def shot(name):
    run(.5); w = app.win; p = Gtk.WidgetPaintable.new(w); s = Gtk.Snapshot(); W, H = w.get_width(), w.get_height(); p.snapshot(s, W, H)
    w.get_native().get_renderer().render_texture(s.to_node(), Graphene.Rect().init(0, 0, W, H)).save_to_png(f'{OUT}/deck-{name}.png')
def ring(pic, name, to):
    """The same picture with a ring around what is to be pressed, for docs/steam-deck.md."""
    from PIL import Image, ImageDraw
    _, r = app.win.find('do-' + name).compute_bounds(app.win); i = Image.open(f'{OUT}/deck-{pic}.png').convert('RGB'); x, y = r.get_x(), r.get_y()
    ImageDraw.Draw(i).rounded_rectangle((x - 9, y - 9, x + r.get_width() + 9, y + r.get_height() + 9), 20, None, '#ff5a8a', 5); i.save(f'{OUT}/guide-{to}.png')
def click(name):
    b = app.win.find('do-' + name); assert b and b.get_mapped() and b.get_sensitive(), f'no button {name}: {words()[:600]}'; b.emit('clicked'); run()
def fits(where, all_=False):
    """Big enough for a finger, nothing beyond the edge; all_: and without scrolling."""
    run(.3); w = app.win; W, H = w.get_width(), w.get_height(); check(f'{where}: 1280 x 800', (W, H) == (1280, 800))
    def walk(x):
        if isinstance(x, (Gtk.Button, Gtk.Entry)) and x.get_mapped():
            ok, r = x.compute_bounds(w)
            if r.get_height() < 47.5 or r.get_width() < 47.5: check(f'{where}: {x.get_name()} only {r.get_width():.0f}x{r.get_height():.0f}', False)
            if r.get_x() < 0 or r.get_x() + r.get_width() > W + 1 or all_ and r.get_y() + r.get_height() > H + 1: check(f'{where}: {x.get_name()} sticks out', False)
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(w.layers.get('pair') or w.over)
def step(f, *s):
    while True:
        e = json.loads(f.readline())
        if e.get('ev') == 'pair' and e['step'] in s: return e

app = A.App(socket=me.sock); app.register(None); app.activate()
try:
    until('nothing yet', lambda: app.win.s and has('Your phone is not here yet', 'Another PC or Steam Deck')); fits('first', True); shot('01-first'); ring('01-first', 'add-near', '6-another')
    # ---- by the list
    desk = Device('Workbench', '10.9.0.2', mdns=True); w = desk.watch()
    click('add'); until('code for a phone', lambda: app.win.code); fits('code for a phone', True); shot('02-phone-or-pc'); click('add-near'); until('looks for it', lambda: has('Looking for it', 'Open this page on the other one too', 'STEAM button'))
    until('own code', lambda: has('184G 008C')); fits('looking', True); shot('03-looking')
    desk.ask('near', on=True); until('there it is', lambda: has('Workbench', 'Press to link')); fits('found', True); shot('04-found'); ring('04-found', 'near-0', '8-name')
    click('near-0'); x = step(w, 'words'); until('number', lambda: has('Same number on both?', *x['number'].split())); check('no words beside it', not any(k in words() for k in x['words'])); fits('number', True); shot('05-number'); ring('05-number', 'same', '9-number')
    click('differ'); until('said no', lambda: has('You said the numbers differ', 'Press to link')); check('nothing stored', not me.status()['peers']); shot('06-no')
    step(w, 'failed'); click('near-0'); step(w, 'words'); until('number again', lambda: has('Same number on both?')); desk.ask('answer', yes=False); until('the other one said no', lambda: has('The other one said no')); step(w, 'failed')
    # ---- a slip, then the other one starts
    app.win.find('do-near-code').set_text('AAAA AAAA'); click('near-go'); until('a wrong code is explained', lambda: has('not a whole code')); check('what was typed stays', has('AAAA AAAA'))
    for t, says in (('pcinterlink://pair?v=2&g=300&f=x', 'needs a newer PC Interlink'), ('pcinterlink://pair?v=1&f=x', 'the code for a phone')): app.win.find('do-near-code').set_text(t); click('near-go'); until('a code for the camera: ' + says, lambda: has(says))
    app.win.find('do-near-code').set_text('10.9.0.77'); click('near-go'); until('nobody there', lambda: has('Nobody answers there')); shot('07-nobody')
    desk.ask('join_near', fp=me.fp_); x = step(w, 'words'); until('asked from there', lambda: has(*x['number'].split(), 'Workbench')); desk.ask('answer', yes=True); click('same')
    until('names', lambda: has('What do you call them?', 'The other device', 'Workbench')); fits('names', True); shot('08-names'); ring('08-names', 'paired', '10-names'); check('the page is closed in the network', me.status()['near'] is None)
    click('paired'); until('connected', lambda: has('Connected', 'Drop files for Workbench')); fits('home'); shot('09-home')
    # ---- files both ways
    def make(d, n, size): p = d.dir + '/out'; os.makedirs(p, exist_ok=True); p += '/' + n; open(p, 'wb').write(os.urandom(size)); return p
    desk.send(me, make(desk, 'level-04.zip', 2_000_000)); until('here', lambda: has('level-04.zip went to Downloads / Workbench')); app.win.send(app.win.peer(), [make(me, 'capture.png', 300_000)]); until('there', lambda: has('capture.png is on Workbench'))
    # ---- what a PC cannot do is not offered
    for p in A.PAGES: app.show_page(p); run(.3); fits(p); app.win._layer('toast', None); shot('10-' + p)
    app.show_page('settings'); run(.3); ring('10-settings', 'add', '7-pc-add')
    app.show_page('messages'); check('no texts from a PC', has('Messages come from phones') and not has('Text messages are off')); app.show_page('remote'); check('no remote between PCs', has('Only a phone can be the remote'))
    app.show_page('settings'); check('no switches for texts from a PC', not has('Text messages from Workbench'))
    click('folder-' + desk.fp_[:8]); check('only real folders', has('Downloads / Workbench', 'may only write into Downloads') and not has('Another folder') and not has('Pictures')); fits('folder'); shot('11-folder'); click('close')
    # ---- asleep
    desk.freeze(True); until('asleep, said in words for a PC', lambda: (app.show_page('connection') or has('Workbench is probably asleep', 'comes back by itself')), 15); shot('12-asleep'); desk.freeze(False); until('back by itself', lambda: has('Connected'))
    # ---- a phone: what the Flatpak cannot do
    phone = Device('Pocket', '10.9.0.3', kind='phone'); click('go-settings'); click('add'); until('code', lambda: app.win.code); phone.ask('join', code=app.win.code); until('words for a phone', lambda: has('Same words on both?')); phone.ask('answer', yes=True); click('same'); until('names', lambda: app.win.pairing['step'] == 3); click('paired')
    until('there', lambda: me.on(phone)); app.show_page('remote'); click('control'); until('limits are said', lambda: has('What the Flatpak cannot do', 'volume of the player', 'built-in screen')); fits('remote'); shot('13-remote-flatpak')
    app.win.s['remote']['light'] = {'state': 'missing', 'why': 'no_tool', 'pct': None, 'night': ''}; app.win.draw(True); check('outside monitor', has('cannot be reached from inside a Flatpak')); check('no useless button', not app.win.find('do-light-again'))
    # ---- game mode
    A.place.GAME = True; app.win.s['remote']['portal'] = 'missing'; app.win.draw(True); check('pointer needs desktop mode', has('The pointer does not work in game mode') and not app.win.find('do-ask-again')); shot('14-remote-game')
    app.show_page('settings'); run(); check('closing ends it', has('In game mode the line lasts as long as this window') and not app.win.find('do-stay')); shot('15-settings-game')
except Exception:
    import traceback; traceback.print_exc(); bad.append('stopped'); shot('fail-stop'); print(words()[:1500])
finally: weston.kill(); bus.kill()
print(f'all good: {good} checks' if not bad else f'{len(bad)} bad:\n' + '\n'.join(map(str, bad[:40]))); sys.stdout.flush(); os._exit(bool(bad))
