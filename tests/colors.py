# SPDX-License-Identifier: GPL-3.0-or-later
"""Every text of every page must stand out from the ground it lies on, in both looks, whatever the desktop prefers.

  dev/run.sh python3 tests/colors.py"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if len(sys.argv) == 1:
    import net
    net.enter(); S = '/mnt/colors'; os.makedirs(S + '/run', mode=0o700); bad = 0
    os.environ.update(XDG_RUNTIME_DIR=S + '/run', GSK_RENDERER='cairo', GDK_BACKEND='wayland', WAYLAND_DISPLAY='test', ADW_DISABLE_PORTAL='1', GTK_A11Y='none', PYTHONDONTWRITEBYTECODE='1', PCSUITE_STATUS=S + '/status', DBUS_SESSION_BUS_ADDRESS='unix:path=/none')
    subprocess.Popen(['weston', '--backend=headless', '--width=1280', '--height=900', '--socket=test', '--idle-time=0'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); net.wait('screen', lambda: os.path.exists(S + '/run/test'))
    a = net.Device('Workbench', '10.9.0.1'); b = net.Device('Pocket', '10.9.0.2', kind='phone'); net.pair(a, b); a.stop()
    for desktop in ('default', 'prefer-light', 'prefer-dark'):
        for theme in ('dark', 'light'):
            H = f'{S}/{desktop}-{theme}'; os.makedirs(H)
            r = subprocess.run(['nsenter', '-t', str(a.ns), '-n', sys.executable, os.path.abspath(__file__), theme, net.PC_BIN, a.dir + '/data'], env={**os.environ, 'HOME': H, 'XDG_CONFIG_HOME': H + '/c', 'XDG_DATA_HOME': H + '/d', 'ADW_DEBUG_COLOR_SCHEME': desktop}, capture_output=True, text=True, timeout=90)
            ok = r.returncode == 0; bad += not ok; print('ok  ' if ok else 'FAIL', f'{theme} look, desktop {desktop}:', r.stdout.strip() or r.stderr[-800:], flush=True)
    print('all good' if not bad else f'{bad} bad:'); sys.stdout.flush(); os._exit(bool(bad))

theme, program, data = sys.argv[1:4]; sys.argv = ['x']
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)) + '/../pc/window')
import app
from gi.repository import GLib, Gtk
H = os.environ['HOME']; d = os.environ['XDG_CONFIG_HOME'] + '/' + app.APP['id']; os.makedirs(d); json.dump({'theme': theme}, open(d + '/window.json', 'w'))
a = app.App(socket=H + '/s', program=program, extra=('--dir', data, '--downloads', H, '--port', '0', '--no-mdns'))
bad, seen = set(), 0


def light(c): f = lambda x: x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4; return .2126 * f(c.red) + .7152 * f(c.green) + .0722 * f(c.blue)
def ground(k):
    """What lies under it, by style.css; None: the same as around it."""
    s = set(k.get_css_classes()); p = k.get_parent(); around = set(p.get_css_classes()) if p else set()
    if 'toast' in s: return 'ink'
    if 'bub' in s: return 'rope' if 'me' in s else 'raised'
    if s & {'card', 'hero', 'seg', 'rail'}: return 'surface'
    if not isinstance(k, Gtk.Button): return None
    if s & {'go', 'big'}: return 'rope'
    if 'seg' in around: return 'ink' if 'on' in s else 'surface'
    if 'rail' in around: return 'raised' if 'here' in s else 'bg' if 'state' in s else 'surface'
    if 'choice' in s: return 'surface'
    if 'thread' in s: return 'raised' if 'on' in s else None
    return None if s & {'line', 'ico', 'pick'} or within(k, 'toast') else 'raised'
def within(k, c):
    while k:
        if c in k.get_css_classes(): return True
        k = k.get_parent()
    return False
def look(page):
    def walk(k, g):
        global seen
        if n := ground(k): g = app.look.rgba(n)
        if isinstance(k, Gtk.Label) and k.get_mapped() and k.get_text().strip():
            x, y = sorted((light(k.get_color()), light(g))); r = (y + .05) / (x + .05); seen += 1
            if r < 4.5: bad.add((page, k.get_text()[:30], round(r, 1)))
        c = k.get_first_child()
        while c: walk(c, g); c = c.get_next_sibling()
    walk(a.win, app.look.rgba('bg'))
steps = [(2500, lambda: None)]
for p in app.PAGES: steps += [(100, lambda p=p: (a.show_page(p), a.win.say('A word', ('Open', lambda: None)))), (600, lambda p=p: look(p))]
steps += [(100, lambda: a.win.c.do('switch', on=False)), (100, lambda: a.show_page('home')), (600, lambda: look('switched off')), (50, lambda: a.win.c.do('switch', on=True)), (300, lambda: a.win.close())]
def go():
    if steps: ms, f = steps.pop(0); GLib.timeout_add(ms, lambda: (f(), go()) and False)
    else: a.quit()
go(); a.run([]); print(f'{seen} texts', f'hard to read: {sorted(bad)}' if bad else ''); sys.exit(bool(bad) or seen < 100)
