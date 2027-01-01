# SPDX-License-Identifier: GPL-3.0-or-later
"""What dev/flatpak.sh built, for real: installed for a made-up person in a network, a home and a desktop of their own, without the
internet. Needs the GNOME runtime on this PC.   dev/run.sh python3 tests/flatpak.py"""
import json, os, re, shutil, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import net
from net import Device, ROOT, wait, pair

net.enter(); ID = re.search('^id=(.*)', open(ROOT + '/app.conf').read(), re.M)[1]
me = Device('Unused', '10.9.0.1', desktop=True); me.stop(); H = me.dir; T = H + '/told-inside'; RUN = H + '/run'; os.makedirs(T); os.makedirs(RUN, mode=0o700); os.makedirs(H + '/.config'); os.makedirs(H + '/Secrets'); open(H + '/Secrets/diary', 'w').write('x')
open(H + '/.config/user-dirs.dirs', 'w').write('XDG_DOWNLOAD_DIR="$HOME/Downloads"\n')
env = {**os.environ, **me.env, 'HOME': H, 'XDG_RUNTIME_DIR': RUN, 'WAYLAND_DISPLAY': 'test', 'GSK_RENDERER': 'cairo', 'FLATPAK_TTY_PROGRESS': '0'}
for k in [k for k in env if k.startswith('XDG_') and k != 'XDG_RUNTIME_DIR' or k.startswith('FLATPAK_')]: del env[k]
env['XDG_CURRENT_DESKTOP'] = 'KDE'
weston = subprocess.Popen(['weston', '--backend=headless', '--shell=kiosk', '--width=1280', '--height=800', '--socket=test', '--idle-time=0'], env=env, stdout=open(H + '/weston.log', 'w'), stderr=subprocess.STDOUT); wait('screen', lambda: os.path.exists(RUN + '/test'))
bad = []; good = 0


def check(what, ok, more=''):
    global good
    if ok: good += 1; print('ok  ', what, more, flush=True)
    else: bad.append(what); print('FAIL', what, more, flush=True)
def flatpak(*a, **k): return subprocess.run(['nsenter', '-t', str(me.ns), '-n', 'flatpak', *a], env=env, capture_output=True, text=True, **k)
def start(*a, plain=False, game=False):
    c = ['run', ID, *a] if plain else ['run', f'--filesystem={T}', f'--filesystem={ROOT}/tests:ro', '--command=sh', ID, '-c', f'python3 {ROOT}/tests/flatpak_inside.py {T} 2>&1 | cat']
    g, e = (['gamescope', '--backend', 'headless', '-W', '1280', '-H', '800', '--'], {**{k: v for k, v in env.items() if k not in ('WAYLAND_DISPLAY',)}, 'XDG_CURRENT_DESKTOP': 'gamescope', 'SteamGamepadUI': '1'}) if game else ([], env)
    return subprocess.Popen(['nsenter', '-t', str(me.ns), '-n', *g, 'flatpak', *c], env=e, stdout=open(H + '/flatpak.log', 'a'), stderr=subprocess.STDOUT)
def inside(q, secs=20):
    for f in ('/answer', '/ask'):
        if os.path.exists(T + f): os.remove(T + f)
    open(T + '/.q', 'w').write(q); os.rename(T + '/.q', T + '/ask'); wait('answer to ' + q, lambda: os.path.exists(T + '/answer'), secs); return json.load(open(T + '/answer'))
def has(*t): w = inside('words()'); return all(x in w for x in t)
def until(what, f, secs=15):
    try: wait(what, f, secs); check(what, True)
    except AssertionError: check(what, False, str(inside('words()'))[:500] if app.poll() is None else 'window gone')
def click(n): check('press ' + n, inside(f'click({n!r})') is True)
def shot(n): time.sleep(.4); s = inside(f'shot({n!r})'); os.system(f'cp {T}/{n}.png {ROOT}/pc/window/pictures/flatpak-{n}.png'); return s
def make(d, n, size): p = d.dir + '/out'; os.makedirs(p, exist_ok=True); p += '/' + n; open(p, 'wb').write(os.urandom(size)); return p
def same(a, b): return os.path.exists(b) and open(a, 'rb').read() == open(b, 'rb').read()

app = None
try:
    # the file names Flathub as the place of the runtime and looks there first. Without internet: the same contents without that line
    subprocess.run(['flatpak', 'build-bundle', ROOT + '/out/flatpak/repo', H + '/app.flatpak', ID, 'stable'], check=True); FILE = H + '/app.flatpak'
    r = flatpak('install', '--user', '-y', '--noninteractive', FILE); check('installs for one person, no password', r.returncode == 0, (r.stdout + r.stderr)[-600:])
    i = flatpak('info', '--user', ID).stdout; check('Flatpak knows it', 'PC Interlink' in i, ' '.join(i.split())[:300])
    desk = Device('Workbench', '10.9.0.2', mdns=True); w = desk.watch()
    app = start(); wait('window', lambda: app.poll() is not None or inside('bool(win and win.s)', 30) is True, 40)
    check('knows that it is in a Flatpak', inside('A.place.FLATPAK') is True)
    check('sees nothing else of the person', inside(f"os.path.exists({H + '/Secrets/diary'!r})") is False); check('sees Downloads', inside(f"os.path.isdir({H + '/Downloads'!r})") is True)
    # ---- linking with another PC
    click('add'); time.sleep(.5); click('add-near'); desk.ask('near', on=True); until('finds the other PC from inside', lambda: has('Workbench', 'Press to link')); shot('1-found'); check('all words can be read', inside('dim()') == [], str(inside('dim()')))
    click('near-0')
    while (x := json.loads(w.readline())).get('step') != 'words': pass
    until('the same number', lambda: has(*x['number'].split())); shot('2-number'); desk.ask('answer', yes=True); click('same'); until('names', lambda: has('What do you call them?')); click('paired'); until('connected', lambda: has('Connected'))
    fp = inside("win.s['me']['fp']"); st = lambda: next(p for p in desk.status()['peers'] if p['fp'] == fp)['state']
    # ---- files both ways
    a = make(desk, 'level-04.zip', 5_000_000); desk.ask('send', peer=fp, path=a); until('a file arrives in the real Downloads', lambda: same(a, H + '/Downloads/Workbench/level-04.zip'))
    wait('told', lambda: me.told('AddNotification')); check('notification through the portal', 'level-04.zip' in str(me.told('AddNotification')), str(me.told('AddNotification')[-1])[:200])
    b = H + '/Downloads/capture.png'; open(b, 'wb').write(os.urandom(700_000)); inside(f'win.send(win.peer(), [{b!r}])'); until('a file goes out', lambda: any(same(b, os.path.join(p, f)) for p, _, n in os.walk(desk.down) for f in n)); shot('3-home')
    # ---- the sign in the tray, from in there
    from gi.repository import Gio, GLib
    wait('signs up', lambda: me.told('RegisterStatusNotifierItem')); bus = Gio.DBusConnection.new_for_address_sync(env['DBUS_SESSION_BUS_ADDRESS'], Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
    who = me.told('RegisterStatusNotifierItem')[-1][-1]; ask = lambda m_, sig, *a_: bus.call_sync(who, '/StatusNotifierItem/Menu', 'com.canonical.dbusmenu', m_, GLib.Variant(sig, a_), None, 0, 5000, None).unpack()
    menu = lambda: ask('GetLayout', '(iias)', 0, -1, [])[1][2]; labels = lambda: [k[1].get('label') for k in menu()]; press = lambda l: ask('Event', '(isvu)', next(k[0] for k in menu() if k[1].get('label') == l), 'clicked', GLib.Variant('s', ''), 0)
    check('tray: signed up from inside, with the device', any('Workbench' in (l or '') for l in labels()), labels()); inside("app.show_page('settings')"); press('Open PC Interlink'); until('tray: shows the window', lambda: inside('win.page') == 'home')
    press('Switch off'); until('tray: switches off', lambda: has('is switched off')); until('the other PC notices', lambda: st() != 'on'); press('Switch on'); until('tray: and on again', lambda: st() == 'on')
    # ---- the remote, as a phone would use it
    phone = Device('Pocket', '10.9.0.3', kind='phone'); click('go-settings'); click('add'); wait('code', lambda: inside('win.code')); phone.ask('join', code=inside('win.code')); until('three words', lambda: has('Same words on both?')); phone.ask('answer', yes=True); click('same'); until('names', lambda: has('What do you call them?')); click('paired')
    inside("app.show_page('remote')"); time.sleep(.5); click('control'); until('asks the portal for pointer and keyboard', lambda: me.told('Start') and inside("win.s['remote']['portal']") == 'ready'); check('limits are said', has('What the Flatpak cannot do')); inside("win._layer('toast', None)"); shot('4-remote'); check('all words can be read there too', inside('dim()') == [], str(inside('dim()')))
    say = lambda **m: phone.ask('say', peer=fp, msg=m); N = lambda k: [x[2:] for x in me.told(k)]
    say(t='move', x=5, y=-3); until('the pointer moves', lambda: N('NotifyPointerMotion')); say(t='click'); until('and clicks', lambda: N('NotifyPointerButton') == [[0x110, 1], [0x110, 0]]); say(t='media', do='next'); until('the player obeys', lambda: me.told('Next'))
    w = phone.watch(); say(t='media_look', on=True)
    while (x := json.loads(w.readline())).get('msg', {}).get('t') != 'media_is': pass
    check('the phone is told that it is the volume of the player', x['msg']['vol_of'] == 'player')
    say(t='power', do='lock'); time.sleep(.5); check('no locking without the second switch', not me.told('Lock')); click('power'); say(t='power', do='lock'); until('locks when allowed', lambda: me.told('Lock'))
    if os.path.isdir('/sys/class/backlight'):
        d = '/sys/class/backlight/lamp0'; os.mkdir(d); open(d + '/max_brightness', 'w').write('4000\n'); open(d + '/brightness', 'w').write('2000\n'); say(t='light', set=20); until('the built-in screen gets darker', lambda: me.told('SetBrightness'))
    # ---- nothing is offered that cannot work in here
    inside("app.show_page('settings')"); time.sleep(.3); check('says how it is renewed', has('installing the newer file, pc-interlink.flatpak')); inside("setattr(A.release, 'look', lambda v: {'version': '99.0.0', 'news': 'x'})"); click('up-look'); until('a newer version is told', lambda: has('Version 99.0.0 is there', 'installing the newer file')); check('without a button to update', inside("win.find('do-up-go')") is None); shot('6-renew')
    click('first-steps'); check('first steps do not speak of a QR code for the app', has('This copy cannot hand out the phone app') and not has('not on my phone yet')); click('close'); click('add'); time.sleep(.5); check('no button for handing out the phone app', inside("win.find('do-get-app')") is None); click('later')
    # ---- going on without a window
    inside("app.show_page('settings')"); time.sleep(.3); click('stay'); until('asked the desktop to go on in the background', lambda: me.told('RequestBackground')); print('    told:', me.told('RequestBackground'))
    inside('GLib.timeout_add(100, win.close) and None'); time.sleep(3); check('the Flatpak runs on without the window', app.poll() is None and st() == 'on'); c = make(desk, 'night.bin', 2_000_000); desk.ask('send', peer=fp, path=c); wait('file without window', lambda: same(c, H + '/Downloads/Workbench/night.bin')); check('files arrive without a window', True)
    # ---- a second start finds the running one
    first, app = app, start(plain=False); wait('window again', lambda: inside('bool(win and win.s)', 30) is True, 40); check('the same device, still linked', inside("win.s['me']['fp']") == fp and has('Connected')); check('only one background program', first.poll() is None)
    # ---- an older one left running is replaced, though it cannot be seen from here, and though the tray's switch told it to stay
    inside("setattr(win.c, 'version', '99.0.0')"); inside('win.c.refresh()'); wait('the older one goes', lambda: first.poll() is not None, 15); check('an older background program makes room', True); until('and the new one is there', lambda: has('Connected'), 20)
    inside("setattr(win.c, 'version', '0')"); inside("win.pref('stay', False)"); inside('GLib.timeout_add(100, win.close) and None'); wait('all ends', lambda: app.poll() is not None, 15); check('without "stay" everything ends with the window', True); wait('line down', lambda: st() != 'on', 15)
    # ---- a desktop that says no
    me.set('background', False); app = start(); wait('window', lambda: inside('bool(win and win.s)', 30) is True, 40); inside("app.show_page('settings')"); time.sleep(.3); click('stay'); until('a no of the desktop is said', lambda: has('Your system does not allow that')); check('and the switch is off again', inside("win.prefs['stay']") is False)
    inside('GLib.timeout_add(100, win.close) and None'); app.wait(20)
    # ---- in the program that shows Steam's game mode, which offers X11 and no portal for remote control
    if shutil.which('gamescope') and '--no-game' not in sys.argv:
        if os.path.isdir('/tmp/.X11-unix'): net.sh('mount -t tmpfs t /tmp/.X11-unix'); os.chmod('/tmp/.X11-unix', 0o1777)  # only in here
        app = start(game=True); wait('window in gamescope', lambda: app.poll() is not None or inside('bool(win and win.s)', 30) is True, 40); check('game mode: knows where it is', inside('A.place.GAME') is True); check('game mode: fills the screen', shot('5-game') == [1280, 800], str(inside('[win.get_width(), win.get_height()]')) + ' ' + str(inside('type(win.get_display()).__name__'))); until('game mode: line', lambda: st() == 'on')
        inside("app.show_page('settings')"); until('game mode: says that closing ends it', lambda: has('In game mode the line lasts as long as this window')); inside("win.pref('stay', True)"); inside('GLib.timeout_add(100, win.close) and None'); wait('ends', lambda: app.poll() is not None, 20); check('game mode: nothing is left running for Steam to wait for', True)
    # ---- exactly as Discover or Steam starts it
    app = start(plain=True); until_ = wait('line from the plain start', lambda: st() == 'on', 30); check('the plain start works', True); app.terminate(); r = flatpak('kill', ID); wait('killed', lambda: app.poll() is not None, 15); check('and can be stopped', True)
    r = flatpak('uninstall', '--user', '-y', '--noninteractive', ID); check('uninstalls', r.returncode == 0 and os.path.exists(H + '/Downloads/Workbench/level-04.zip'), r.stderr[-300:])
except Exception:
    import traceback; traceback.print_exc(); bad.append('stopped'); print(open(H + '/flatpak.log').read()[-2500:]); print(me.told()[-5:])
finally:
    flatpak('kill', ID); weston.kill()
print(f'all good: {good} checks' if not bad else f'{len(bad)} bad:\n' + '\n'.join(bad)); sys.stdout.flush(); os._exit(bool(bad))
