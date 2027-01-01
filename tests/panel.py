# SPDX-License-Identifier: GPL-3.0-or-later
"""The button in GNOME's quick settings, in a GNOME of its own without a screen: own message bus, own settings, no real desktop.

  dev/run.sh python3 tests/panel.py        needs gnome-shell"""
import json, os, shutil, socket, subprocess, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import net
from net import Device, ROOT, pair, sh, wait

net.enter()
if os.path.isdir('/dev/dri'): sh('mount -t tmpfs t /dev/dri')
S = '/mnt/screen'; RUN = S + '/run'; os.makedirs(RUN, mode=0o700); OUT = ROOT + '/out/pictures'; os.makedirs(OUT, exist_ok=True)
CONF = dict(l.strip().split('=', 1) for l in open(ROOT + '/app.conf') if '=' in l and l[0] != '#'); ID = CONF['id']; bad = []; good = 0
# the app as menu.sh lays it out, with the program of the tests
APP = S + '/app/pc/window'; shutil.copytree(ROOT + '/pc/window', APP, ignore=shutil.ignore_patterns('pictures', '__pycache__', 'pcinterlinkd')); shutil.copytree(ROOT + '/shared', S + '/app/shared'); shutil.copy(ROOT + '/app.conf', S + '/app')
# a stand-in for the window: writes down how it was called
open(APP + '/app.py', 'w').write(f'import json, sys; open({S + "/called"!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")\n')
me = Device('Workbench', '10.9.0.1'); phone = Device('Pocket', '10.9.0.2', kind='phone'); pair(me, phone); me.stop()
sock = f'{RUN}/{ID}.sock'; me.sock = sock
# the real program behind a small starter that keeps it in its own network
open(APP + '/pcinterlinkd', 'w').write(f'#!/bin/sh\nexec nsenter -t {me.ns} -n {net.PC_BIN} --dir {me.dir}/data --downloads {me.down} --no-mdns {" ".join(net.FAST)}\n'); os.chmod(APP + '/pcinterlinkd', 0o755)
env = {**{k: v for k, v in os.environ.items() if not k.startswith(('XDG_', 'GNOME_', 'GDM'))}, 'HOME': S + '/home', 'XDG_RUNTIME_DIR': RUN, 'XDG_CONFIG_HOME': S + '/config', 'XDG_DATA_HOME': S + '/data', 'XDG_CACHE_HOME': S + '/cache', 'XDG_STATE_HOME': S + '/state',
       'XDG_CURRENT_DESKTOP': 'GNOME', 'XDG_SESSION_TYPE': 'wayland', 'GSETTINGS_BACKEND': 'keyfile', 'LIBGL_ALWAYS_SOFTWARE': '1', 'NO_AT_BRIDGE': '1', 'LC_ALL': 'C.UTF-8', 'DBUS_SESSION_BUS_ADDRESS': f'unix:path={S}/bus', 'DBUS_SYSTEM_BUS_ADDRESS': f'unix:path={S}/sysbus'}
for d in ('home', 'config', 'data', 'cache', 'state'): os.makedirs(f'{S}/{d}')
for n, kind in (('bus', 'session'), ('sysbus', 'system')):
    open(f'{S}/{n}.conf', 'w').write(f'<busconfig><type>{kind}</type><listen>unix:path={S}/{n}</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>'); subprocess.Popen(['dbus-daemon', '--nofork', f'--config-file={S}/{n}.conf']); wait(n, lambda: os.path.exists(f'{S}/{n}'))
# the test's own extension: does what the test says, inside this shell only
H = S + '/data/gnome-shell/extensions/helper.test'; os.makedirs(H); open(H + '/metadata.json', 'w').write(json.dumps({'uuid': 'helper.test', 'name': 'helper', 'description': 'x', 'shell-version': ['50', '51']}))
open(H + '/extension.js', 'w').write("""import Gio from 'gi://Gio'; import GLib from 'gi://GLib'; import Shell from 'gi://Shell'; import * as Main from 'resource:///org/gnome/shell/ui/main.js';
const F = Object.getPrototypeOf(async function () {}).constructor;
export default class { enable() { this.o = Gio.DBusExportedObject.wrapJSObject('<node><interface name="t.T"><method name="Do"><arg type="s" direction="in"/><arg type="s" direction="out"/></method></interface></node>', {DoAsync([c], i) { new F('Main', 'Gio', 'GLib', 'Shell', c)(Main, Gio, GLib, Shell).then(r => i.return_value(new GLib.Variant('(s)', [JSON.stringify(r ?? null)])), e => i.return_value(new GLib.Variant('(s)', [JSON.stringify({error: `${e}`})]))); }}); this.o.export(Gio.DBus.session, '/t'); Gio.DBus.session.own_name('t.T', 0, null, null); } disable() {} }
""")
os.makedirs(S + '/config/glib-2.0/settings'); open(S + '/config/glib-2.0/settings/keyfile', 'w').write("[org/gnome/shell]\nenabled-extensions=['helper.test']\nwelcome-dialog-last-shown-version='99'\n\n[org/gnome/desktop/interface]\nenable-animations=false\ncolor-scheme='prefer-dark'\n")


def check(what, ok, more=''):
    global good
    if ok: good += 1; print('ok  ', what, flush=True)
    else: bad.append(what); print('FAIL', what, more, flush=True)
def panel(*a): return subprocess.run([sys.executable, APP + '/panel.py', *a], env=env, capture_output=True, text=True)
def shell():
    p = subprocess.Popen(['gnome-shell', '--headless', '--no-x11', '--virtual-monitor=1280x800'], env=env, stdout=open(S + '/shell.log', 'a'), stderr=subprocess.STDOUT); wait('shell', lambda: js('return 1') == 1, 60); return p
def js(code):
    r = subprocess.run(['gdbus', 'call', '--session', '--dest', 't.T', '--object-path', '/t', '--method', 't.T.Do', code], env=env, capture_output=True, text=True)
    if r.returncode: return None
    from ast import literal_eval
    return json.loads(literal_eval(r.stdout)[0])
def until(what, f, secs=10):
    end = time.time() + secs
    while time.time() < end:
        if f(): return check(what, True)
        time.sleep(.1)
    check(what, False, str(state()))
Q = "const ind = Main.extensionManager.lookup('io.github.killroy2nd.PCInterlink')?.stateObj?._sign; const b = ind?._button; const q = Main.panel.statusArea.quickSettings; "
def state(): return js(Q + "const items = []; const walk = m => m._getMenuItems().forEach(i => { if (i.label?.text) items.push(i.label.text); if (i.menu) walk(i.menu); }); if (b) walk(b.menu); return b ? {on: b.checked, sub: b.subtitle, sign: ind._sign.visible, head: b.menu._headerSubtitle.text, items} : null")
def press(word): return js(Q + f"let hit = null; const walk = m => m._getMenuItems().forEach(i => {{ if (i.label?.text === {json.dumps(word)}) hit ??= i; if (i.menu) walk(i.menu); }}); walk(b.menu); if (!hit) return 'none'; if (hit.toggle) hit.toggle(); else hit.activate(null); return 'ok'")
def shot(name): js(f"const f = Gio.File.new_for_path('{OUT}/{name}.png').replace(null, false, 0, null); const s = new Shell.Screenshot(); await new Promise(r => s.screenshot(false, f, (o, x) => {{ s.screenshot_finish(x); r(); }})); f.close(null); return 1")
def called(): return [json.loads(l) for l in open(S + '/called')] if os.path.exists(S + '/called') else []

class Fake:
    """Stands where the program would. close: hangs up at once; answer: one answer, then hangs up; junk; deaf: does not read until `read` is set."""
    def __init__(self, how):
        self.how, self.came, self.ended, self.got, self.read = how, [], 0, b'', threading.Event()
        if os.path.exists(sock): os.remove(sock)
        self.lines = []; self.s = socket.socket(socket.AF_UNIX); self.s.bind(sock); self.s.listen(8); threading.Thread(target=self.run, daemon=True).start()
    def run(self):
        while True:
            try: c, _ = self.s.accept()
            except OSError: return
            self.came.append(time.time()); self.lines.append(c)
            if self.how == 'answer': c.recv(1000); c.sendall(b'{"re": "watch", "is": {"on": true, "peers": []}}\n')
            if self.how in ('close', 'answer'): c.close()
            else: threading.Thread(target=self.talk, args=(c,), daemon=True).start()
    def talk(self, c):
        if self.how == 'junk': c.sendall(b'{"re": nonsense\n')
        else: self.read.wait()
        try:
            while d := c.recv(65536): self.got += d
        except OSError: pass
        self.ended += 1
    def end(self):
        self.s.shutdown(2); self.s.close()
        for c in self.lines:
            try: c.shutdown(2)
            except OSError: pass
        if os.path.exists(sock): os.remove(sock)


try:
    sh_ = shell(); check('this GNOME takes it', panel('--can').returncode == 0, panel('--can').stderr); check('not there yet', state() is None)
    r = panel('--install'); check('installed for this person only', r.returncode == 0 and os.path.islink(S + '/data/gnome-shell/extensions/io.github.killroy2nd.PCInterlink'), r.stderr)
    sh_.terminate(); sh_.wait(); sh_ = shell()  # out and in again
    until('the button is there', state); check('off: the program does not run', state()['sub'] == 'Off' and not state()['on'] and not state()['sign'], state()); js(Q + 'q.menu.open(0)'); time.sleep(.6); shot('panel-off')
    js(Q + "b.emit('clicked', 1)"); until('a press starts it, and the phone is there', lambda: state()['on'] and state()['sub'] == 'Pocket' and state()['sign'], 20); check('the program listens', me.status()['on'] is True)
    phone.ask('say', peer=me.fp_, msg={'t': 'battery', 'pct': 82, 'charging': False}); until('battery', lambda: 'Pocket   82 %' == state()['head']); time.sleep(.4); shot('panel-on'); js(Q + 'b.menu.open(0)'); time.sleep(.6); shot('panel-menu')
    e = phone.watch(); press('Ring'); r = json.loads(e.readline()); check('ring', (r['ev'], r.get('on'), r['peer']) == ('ring', True, me.fp_), r)
    check('and stop', press('Stop ringing') == 'ok' and json.loads(e.readline()).get('on') is False)
    press('Send a file'); until('send: the window is asked, with the device', lambda: ['--pick', phone.fp_] in called()); press('Open PC Interlink'); until('open', lambda: ['--open', 'home'] in called())
    press('Sign in the top bar while connected'); until('the sign can be hidden', lambda: not state()['sign'] and state()['on'])
    js(Q + "b.emit('clicked', 1)"); until('a press switches off', lambda: not state()['on'] and state()['sub'] == 'Off'); check('really', me.status()['on'] is False and not me.on(phone)); wait('phone knows', lambda: phone.peer(me)['why'] == 'off_there')
    os.kill(next(int(p) for p in os.listdir('/proc') if p.isdigit() and open(f'/proc/{p}/comm').read() == 'pcinterlinkd\n' and f'{me.dir}/data'.encode() in open(f'/proc/{p}/cmdline', 'rb').read()), 15)
    time.sleep(1); check('program gone: off, and no error', state()['sub'] == 'Off'); subprocess.Popen([APP + '/pcinterlinkd'], env=env); time.sleep(1.5); check('started by somebody else: still off', me.status()['on'] is False and not state()['on'])
    me.ask('switch', on=True); until('switched on in the window: seen here', lambda: state()['on'] and state()['sub'] == 'Pocket')
    me.ask('rename', peer=phone.fp_, name='"; rm -rf ~ $(x)'); until('an odd name is only shown', lambda: '$(x)' in state()['sub'])
    deck = Device('Couch Deck', '10.9.0.3', kind='deck'); pair(me, deck); until('two devices', lambda: state()['sub'] == '2 devices'); js(Q + 'b.menu.close(0); b.menu.open(0)'); time.sleep(.5); shot('panel-two')
    js("Main.extensionManager.disableExtension('io.github.killroy2nd.PCInterlink')"); time.sleep(.5); js("Main.extensionManager.enableExtension('io.github.killroy2nd.PCInterlink')"); until('off and on as an extension', lambda: state() and state()['on'])
    # a program that misbehaves must never hold up the shell
    os.kill(next(int(p) for p in os.listdir('/proc') if p.isdigit() and open(f'/proc/{p}/comm').read() == 'pcinterlinkd\n' and f'{me.dir}/data'.encode() in open(f'/proc/{p}/cmdline', 'rb').read()), 15); until('program gone', lambda: not state()['on'])
    def quick(): t = time.time(); return js('return 1') == 1 and time.time() - t < 1
    f = Fake('close'); time.sleep(16); n = len(f.came); gaps = [b - a for a, b in zip(f.came, f.came[1:])]
    check('closes at once: a few tries, each later', 3 <= n <= 7 and all(b > a * 1.3 for a, b in zip(gaps, gaps[1:])), gaps); time.sleep(8); check('and then none', len(f.came) == n, len(f.came) - n); check('the shell is quick', quick())
    js(Q + "b.emit('clicked', 1)"); wait('a press tries again', lambda: len(f.came) > n); f.end()
    f = Fake('answer'); time.sleep(16); check('answers once and closes: no endless tries either', 3 <= len(f.came) <= 7, len(f.came)); f.end()
    f = Fake('junk'); wait('came', lambda: f.came); wait('the old line is closed', lambda: f.ended); check('nonsense: the line is closed', True); f.end()
    f = Fake('deaf'); wait('came', lambda: f.came); P = Q + "const p = b._program; "
    r = js(P + "for (let i = 0; i < 10; i++) p.ask({do: 'x', i, pad: 'ü'.repeat(100000)}); return p._line.out.length"); check('never reads: orders wait', r and r >= 5, r); check('the shell goes on', quick() and all(quick() for _ in range(5)))
    f.read.set(); wait('all came', lambda: f.got.count(b'\n') >= 11, 20); l = [json.loads(x) for x in f.got.split(b'\n')[:11]]; check('whole, and in their order', l[0]['do'] == 'watch' and [x['i'] for x in l[1:]] == list(range(10)) and all(len(x['pad']) == 100000 for x in l[1:])); f.end()
    f = Fake('deaf'); wait('came', lambda: f.came); js(P + "for (let i = 0; i < 40; i++) p.ask({do: 'x', i, pad: 'x'.repeat(100000)}); return 1"); f.read.set(); wait('closed', lambda: f.ended); check('too many orders waiting: the line is given up', True); check('still quick', quick()); f.end()
    subprocess.Popen([APP + '/pcinterlinkd'], env=env); until('the real one is back', lambda: state()['on'], 20)
    js("Main.extensionManager.disableExtension('io.github.killroy2nd.PCInterlink')"); time.sleep(.5); check('switched off with a line open', quick())
    log = [l for l in open(S + '/shell.log') if 'pcinterlink' in l.lower() or 'PC Interlink' in l or 'already disposed' in l]; check('no complaints in the log', not log, log[:5])
    panel('--remove'); check('removed', not os.path.lexists(S + '/data/gnome-shell/extensions/io.github.killroy2nd.PCInterlink') and 'killroy' not in open(S + '/config/glib-2.0/settings/keyfile').read().split('disabled')[0])
except Exception as x:
    import traceback; traceback.print_exc(); bad.append(repr(x)); print(open(S + '/shell.log').read()[-2500:])
print(f'all good: {good} checks' if not bad else f'{len(bad)} bad: {bad}'); sys.stdout.flush(); os._exit(bool(bad))
