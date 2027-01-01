#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""pcinterlink: files and notices from other programs and scripts. Described in docs/build-on-it.md.

  pcinterlink devices [--json]
  pcinterlink send DEVICE FILE...
  pcinterlink notice DEVICE "title" ["text"]

DEVICE is a name, or the short id that "devices" shows. --as NAME before the order says which program asks.
Ends with 0 when it is done, or a file waits for its device; otherwise with one sentence and
  2 wrong order    3 switched off in the settings    4 nothing linked yet    5 no such device, or more than one
  6 device not connected (notices only)    7 the background program is missing or too old    8 a file that cannot be sent
  9 the phone did not show the notice"""
import json, os, socket, subprocess, sys, time
HERE = os.path.dirname(os.path.realpath(__file__)); IDLE = '600'  # a background program that this command had to start ends after ten quiet minutes


class End(Exception):
    def __init__(self, code, words): super().__init__(words); self.code = code


def conf():
    f = next(p for p in (HERE + '/../../app.conf', HERE + '/app.conf') if os.path.exists(p))
    return dict(l.strip().split('=', 1) for l in open(f) if '=' in l and l[0] != '#')


def connect(path):
    c = socket.socket(socket.AF_UNIX); c.settimeout(20)
    try: c.connect(path); return c
    except OSError: c.close(); return None


class Program:
    """The background program, started if it is not running."""
    def __init__(self, app):
        home = os.path.expanduser('~'); self.name, self.fresh = app['name'], False
        path = os.path.join(os.environ.get('XDG_RUNTIME_DIR') or home + '/.cache', app['id'] + '.sock'); self.c = connect(path)
        if not self.c:
            p = os.environ.get('PCINTERLINKD') or next((x for x in (HERE + '/pcinterlinkd', HERE + '/../target/release/pcinterlinkd', HERE + '/../target/debug/pcinterlinkd') if os.path.exists(x)), None)
            if not p: raise End(7, f'The background program of {self.name} is not there. Install {self.name} again.')
            # "stay connected when the window is closed" is the person's choice; without it nothing stays for good because of a command
            try: stay = json.load(open(os.path.join(os.environ.get('XDG_CONFIG_HOME') or home + '/.config', app['id'], 'window.json'))).get('stay') is True
            except (OSError, ValueError, AttributeError): stay = False
            try: r = subprocess.Popen([p, '--for-window', *([] if stay else ['--quiet-end', os.environ.get('PCINTERLINK_IDLE', IDLE)]), '--socket', path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            except OSError as e: raise End(7, f'The background program of {self.name} cannot be started: {e.strerror}.')
            self.fresh = True; end = time.monotonic() + 10
            while True:
                self.c = connect(path)
                if self.c: break
                if r.poll() is not None or time.monotonic() > end: raise End(7, f'The background program of {self.name} did not start. Open the window of {self.name}: it says more.')
                time.sleep(.05)
        self.f = self.c.makefile('r')
        if 'programs' not in self.ask('status'): raise End(7, f'An older version of {self.name} is still running. Close its window and open it again.')
    def ask(self, do, **k):
        try: self.c.sendall((json.dumps({'do': do, **k}) + '\n').encode()); r = json.loads(self.f.readline())['is']
        except (OSError, ValueError): raise End(7, f'The background program of {self.name} stopped answering.')
        return r
    def on(self, fp, secs):
        """Connected? A line that is just being made gets a moment."""
        end = time.monotonic() + secs
        while True:
            p = next((p for p in self.ask('status')['peers'] if p['fp'] == fp), None)
            if not p or p['state'] != 'trying' or time.monotonic() > end: return bool(p) and p['state'] == 'on'
            time.sleep(.2)


def find(peers, who, app):
    if not peers: raise End(4, f'No device is linked with this PC yet. Open {app["name"]} and press “Add a device”.')
    hit = [p for p in peers if len(who) >= 8 and p['fp'].startswith(who.lower())] or [p for p in peers if p['name'] == who] or [p for p in peers if p['name'].casefold() == who.casefold()]
    if not hit: raise End(5, f'No device is called “{who}”. There is: ' + ', '.join(f'{p["name"]} ({p["fp"][:8]})' for p in peers) + '.')
    if len(hit) > 1: raise End(5, f'{len(hit)} devices are called “{who}”. Take the short id: ' + ', '.join(p['fp'][:8] for p in hit) + '.')
    return hit[0]


def asker(said):
    """Which program asks: what it says itself, else the one that started this command. For the list in the settings, no proof."""
    if said: return said
    try: return open(f'/proc/{os.getppid()}/comm').read().strip()
    except OSError: return 'a program'


def run(a, app):
    said = None
    if a[:1] == ['--as'] and len(a) > 1: said, a = a[1], a[2:]
    if a[:1] in (['-h'], ['--help']): print(__doc__); return
    if a == ['--version']: print(app['name'], app['version']); return
    what, rest = (a[0] if a else ''), a[1:]
    if not (what == 'devices' and rest in ([], ['--json']) or what == 'send' and len(rest) >= 2 or what == 'notice' and len(rest) in (2, 3)): raise End(2, 'That is no order I know.\n\n' + __doc__)
    p = Program(app); s = p.ask('status'); peers = s['peers']
    if what == 'devices':
        if rest: print(json.dumps({'allowed': s['programs'], 'devices': [{'id': d['fp'][:8], 'name': d['name'], 'kind': d['kind'], 'connected': d['state'] == 'on'} for d in peers]}, ensure_ascii=False)); return
        if not peers: find(peers, '', app)
        for d in peers: print(f'{d["fp"][:8]}  {"connected    " if d["state"] == "on" else "not connected"}  {d["name"]}')
        return
    if not s['on']: raise End(3, f'{app["name"]} is switched off. Switch it on in its window.')
    if not s['programs']: raise End(3, f'Other programs may not send anything yet. Turn it on in {app["name"]}: Settings, “{SWITCH}”.')
    d = find(peers, rest[0], app); by = asker(said); n = d['name']; off = {'off': f'Other programs may not send anything any more. It was turned off in {app["name"]}.'}
    if what == 'send':
        files = []
        for f in rest[1:]:
            f = os.path.abspath(f)
            if not os.path.exists(f): raise End(8, f'There is no file {f}. Nothing was sent.')
            if not os.path.isfile(f): raise End(8, f'{f} is no single file. Pack a folder first. Nothing was sent.')
            if not os.access(f, os.R_OK): raise End(8, f'{f} may not be read. Nothing was sent.')
            files.append(f)
        for i, f in enumerate(files):
            r = p.ask('program_send', by=by, peer=d['fp'], path=f)
            if 'error' in r: raise End(3, off['off']) if r['error'] == 'off' else End(8, f'{f} could not be sent: {r["error"]}. {i} of {len(files)} are on their way.')
        k = f'{len(files)} files' if len(files) > 1 else os.path.basename(files[0])
        if p.on(d['fp'], 10 if p.fresh else 0): print(f'On the way to {n}: {k}.')
        else: print(f'{n} is not connected. It waits and goes by itself once {n} is there and {app["name"]} runs: {k}.')
        return
    if d['kind'] != 'phone': raise End(5, f'{n} is no phone or tablet; notices only go to those.')
    if not p.on(d['fp'], 15 if p.fresh else 3): raise End(6, f'{n} is not connected. The notice was not sent and does not wait.')
    r = p.ask('program_notice', by=by, peer=d['fp'], title=rest[1], text=rest[2] if len(rest) > 2 else '')
    if r.get('state') == 'shown': print(f'{n} shows it.'); return
    raise {'off': End(3, off['off']), 'away': End(6, f'{n} is not connected. The notice was not sent and does not wait.'), 'empty': End(2, 'A notice needs a title.')}.get(r.get('error')) or End(9, {
        'off': f'{n} does not show it: notices from the PC are turned off in its settings.', 'many': f'{n} did not show it: too many within a minute.'}.get(r.get('state'), f'{n} did not confirm it. The app there may be too old.'))


SWITCH = 'Let other programs of mine send files and notices'
if __name__ == '__main__':
    try: run(sys.argv[1:], conf())
    except End as e: print(e, file=sys.stderr); sys.exit(e.code)
    except KeyboardInterrupt: sys.exit(130)
