# SPDX-License-Identifier: GPL-3.0-or-later
"""The sign in the tray of KDE Plasma and others, against a pretend tray: registers, tells its menu, and obeys it.

  dev/run.sh python3 tests/tray.py"""
import json, os, shutil, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import net
from net import Device, ROOT, pair, wait
from gi.repository import Gio, GLib

net.enter(); S = '/mnt/tray'; os.makedirs(S); bad = []; good = 0
def check(what, ok, more=''):
    global good
    if ok: good += 1; print('ok  ', what, flush=True)
    else: bad.append(what); print('FAIL', what, more, flush=True)
def until(what, f):
    try: wait(what, f, 10); check(what, True)
    except AssertionError: check(what, False, labels())
open(S + '/bus.conf', 'w').write(f'<busconfig><type>session</type><listen>unix:path={S}/bus</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>')
subprocess.Popen(['dbus-daemon', '--nofork', f'--config-file={S}/bus.conf']); wait('bus', lambda: os.path.exists(S + '/bus'))
bus = Gio.DBusConnection.new_for_address_sync(f'unix:path={S}/bus', Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
signed, news = [], []
W = 'org.kde.StatusNotifierWatcher'
def tray():
    def call(c, sender, path, i, m, args, inv): signed.append(args.unpack()[0]); inv.return_value(None)
    info = Gio.DBusNodeInfo.new_for_xml(f'<node><interface name="{W}"><method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method></interface></node>').interfaces[0]
    bus.register_object('/StatusNotifierWatcher', info, call, None, None)
    bus.signal_subscribe(None, 'com.canonical.dbusmenu', 'LayoutUpdated', None, None, 0, lambda *a: news.append(a[5].unpack()))
    loop.run()
loop = GLib.MainLoop(); threading.Thread(target=tray, daemon=True).start()
def name(do): bus.call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', *do, None, 0, 5000, None)
def ask(path, i, m, sig, *a): return bus.call_sync(signed[-1], path, i, m, GLib.Variant(sig, a), None, 0, 5000, None).unpack()
def menu(): return ask('/StatusNotifierItem/Menu', 'com.canonical.dbusmenu', 'GetLayout', '(iias)', 0, -1, [])[1][2]
def labels(): return [k[1].get('label', '--') for k in menu()]
def click(w): i = next(k[0] for k in menu() if k[1].get('label') == w); ask('/StatusNotifierItem/Menu', 'com.canonical.dbusmenu', 'Event', '(isvu)', i, 'clicked', GLib.Variant('s', ''), 0)
def prop(n): return ask('/StatusNotifierItem', 'org.freedesktop.DBus.Properties', 'Get', '(ss)', 'org.kde.StatusNotifierItem', n)[0]
def called(): return [json.loads(l) for l in open(S + '/called')] if os.path.exists(S + '/called') else []

try:
    # the program lies beside a stand-in for the window, which writes down how it was called
    shutil.copy(net.PC_BIN, S + '/pcinterlinkd'); open(S + '/app.py', 'w').write(f'import json, sys; open({S + "/called"!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")\n')
    real, net.PC_BIN = net.PC_BIN, S + '/pcinterlinkd'; os.environ.update(DBUS_SESSION_BUS_ADDRESS=f'unix:path={S}/bus', XDG_CURRENT_DESKTOP='KDE')
    me = Device('Workbench', '10.9.0.1'); os.environ['XDG_CURRENT_DESKTOP'] = 'GNOME'; other = Device('Porch', '10.9.0.3'); phone = Device('Pocket_A', '10.9.0.2', kind='phone'); time.sleep(.5)
    check('without a tray it just runs', me.status() is not None and not signed)
    name(('RequestName', GLib.Variant('(su)', (W, 0)))); wait('signs up', lambda: signed); check('a tray that comes later gets the sign', True); time.sleep(.5); check('only once, and none from a GNOME', len(set(signed)) == 1, signed)
    check('what it is', (prop('Id'), prop('Title'), prop('Status'), prop('Menu')) == ('io.github.killroy2nd.PCInterlink', 'PC Interlink', 'Active', '/StatusNotifierItem/Menu')); check('icon of the app', prop('IconName') == 'io.github.killroy2nd.PCInterlink')
    check('no device yet', labels() == ['Switch off', '--', 'Open PC Interlink'], labels())
    pair(me, phone); until('the device is in the menu', lambda: 'Pocket__A   Connected' in labels()); check('the tray was told', news); check('tip', prop('ToolTip')[3] == 'Pocket_A', prop('ToolTip'))
    phone.ask('say', peer=me.fp_, msg={'t': 'battery', 'pct': 82, 'charging': False}); until('battery', lambda: 'Pocket__A   82 %' in labels())
    click('Send a file'); until('send: the window is asked', lambda: ['--pick', phone.fp_] in called()); click('Open PC Interlink'); until('open', lambda: ['--open', 'home'] in called())
    ask('/StatusNotifierItem', 'org.kde.StatusNotifierItem', 'Activate', '(ii)', 0, 0); until('a press on the sign opens it', lambda: called().count(['--open', 'home']) == 2)
    e = phone.watch(); click('Ring'); check('ring', json.loads(e.readline()).get('on') is True); until('it offers to stop', lambda: 'Stop ringing' in labels()); click('Stop ringing'); check('and stops', json.loads(e.readline()).get('on') is False)
    click('Switch off'); until('off', lambda: me.status()['on'] is False); check('menu when off', labels() == ['Switch on', '--', 'Open PC Interlink'], labels()); check('tip when off', prop('ToolTip')[3] == 'Off'); wait('phone knows', lambda: phone.peer(me)['why'] == 'off_there')
    click('Switch on'); until('on again, and the line comes back', lambda: me.on(phone))
    try: ask('/StatusNotifierItem/Menu', 'com.canonical.dbusmenu', 'Event', '(isvu)', -5, 'clicked', GLib.Variant('s', ''), 0); ask('/StatusNotifierItem/Menu', 'com.canonical.dbusmenu', 'Event', '(isvu)', 9999, 'clicked', GLib.Variant('s', ''), 0)
    except GLib.Error as x: check('unknown numbers', False, x)
    check('unknown numbers do nothing', me.status()['on'] and me.on(phone))
    pair(me, other); until('two devices', lambda: labels().count('Send a file') == 2)
    m = menu(); pick = [k[0] for k in m if k[1].get('label') == 'Send a file']; names_ = [k[1]['label'].split('   ')[0] for k in m if '   ' in k[1].get('label', '')]
    first, second = ({'Pocket__A': phone, 'Porch': other}[x] for x in names_); n = len(called()); news.clear()
    # the menu is open and shows both; the first device goes, and only then the finger comes down
    tap = lambda i: ask('/StatusNotifierItem/Menu', 'com.canonical.dbusmenu', 'Event', '(isvu)', i, 'clicked', GLib.Variant('s', ''), 0)
    me.ask('forget', peer=first.fp_); until('one is gone', lambda: labels().count('Send a file') == 1); tap(pick[0]); time.sleep(.7); check('a click on the one that went does nothing', len(called()) == n, called()[n:])
    tap(pick[1]); until('a click on the other one hits that one', lambda: called()[n:] == [['--pick', second.fp_]])
    i = next(k[0] for k in menu() if k[1].get('label') == 'Switch off'); tap(i); wait('off', lambda: me.status()['on'] is False); tap(i); time.sleep(.5); check('"Switch off" pressed twice stays off', me.status()['on'] is False); click('Switch on')
    n = len(signed); name(('ReleaseName', GLib.Variant('(s)', (W,)))); name(('RequestName', GLib.Variant('(su)', (W, 0)))); wait('again', lambda: len(signed) > n); check('the tray restarts: the sign comes back', True)
except Exception as x:
    import traceback; traceback.print_exc(); bad.append(repr(x))
print(f'all good: {good} checks' if not bad else f'{len(bad)} bad: {bad}'); sys.stdout.flush(); os._exit(bool(bad))
