# SPDX-License-Identifier: GPL-3.0-or-later
"""The command "pcinterlink": what it says, how it ends, and two Android devices with the same name.

  python3 tests/program.py [--phone]     with --phone the devices run the phone's own line"""
import json, os, subprocess, sys, threading, time
import net
from net import Device, wait
net.enter()


def make(d, n, size): p = d.dir + '/out'; os.makedirs(p, exist_ok=True); p += '/' + n; open(p, 'wb').write(os.urandom(size)); return p


PHONE = '--phone' in sys.argv; ROOT = net.ROOT; C = ROOT + '/pc/window/command.py'; APP = dict(l.strip().split('=', 1) for l in open(ROOT + '/app.conf') if '=' in l and l[0] != '#')
RUN = '/mnt/run'; os.makedirs(RUN, mode=0o700); SOCK = f'{RUN}/{APP["id"]}.sock'; good = 0


def go(*a, code=0, says=(), run=RUN, home='/mnt/home', **env):
    os.makedirs(home, exist_ok=True); t = time.time()
    r = subprocess.run([sys.executable, C, *a], capture_output=True, text=True, cwd='/mnt', env={**os.environ, 'XDG_RUNTIME_DIR': run, 'HOME': home, 'PCINTERLINKD': net.PC_BIN, **env})
    words = r.stdout if code == 0 else r.stderr
    assert r.returncode == code and 'Traceback' not in r.stderr, (a, r.returncode, r.stdout, r.stderr)
    assert all(s in words for s in says), (a, says, words)
    assert code in (0, 2) or len(words.strip().splitlines()) == 1 and not r.stdout, words
    global good; good += 1; return words, time.time() - t


pc = Device('Desk', '10.9.0.1'); os.symlink(pc.sock, SOCK)
go(code=2, says=('pcinterlink devices',)); go('send', 'x', code=2); go('clip', 'x', 'y', code=2); go('--version', says=(APP['version'],))
go('devices', code=4, says=('No device is linked',)); assert json.loads(go('devices', '--json')[0]) == {'allowed': False, 'devices': []}
# two Android devices of the same model
a = Device('Pixel Nine', '10.9.0.2', kind='phone', java=PHONE); b = Device('Pixel Nine', '10.9.0.3', kind='phone', java=PHONE); ids = {}
for d in (a, b):
    code = pc.ask('invite')['code']; d.ask('join', code=code)
    wait('words', lambda: pc.ask('answer', yes=True) is True); wait('words there', lambda: d.ask('answer', yes=True) is True); wait('linked', lambda: pc.on(d) and d.on(pc)); ids[d] = d.fp_[:8]
l = json.loads(go('devices', '--json')[0]); assert sorted(x['id'] for x in l['devices']) == sorted(ids.values()) and all(x['connected'] and x['name'] == 'Pixel Nine' and x['kind'] == 'phone' for x in l['devices']), l
go('devices', says=(ids[a] + '  connected', ids[b]))
f = make(pc, 'report one.pdf', 300_000); g = make(pc, 'two.bin', 200_000)
go('send', ids[a], f, code=3, says=('Settings',)); go('notice', ids[a], 'Hi', code=3); assert not pc.status()['outs'] and not pc.status()['asked']
assert 'error' in pc.ask('program_send', by='x', peer=a.fp_, path=f), 'the program itself holds to the switch too'
pc.ask('programs', on=True)
pc.ask('switch', on=False); go('send', ids[a], f, code=3, says=('is switched off',)); pc.ask('switch', on=True); wait('back', lambda: pc.on(a) and pc.on(b) and a.on(pc) and b.on(pc))
go('send', 'Pixel Nine', f, code=5, says=('2 devices', ids[a], ids[b])); go('send', 'Nobody', f, code=5, says=('No device is called',)); go('send', ids[a], '/mnt/not-there', code=8); go('send', ids[a], '/mnt', code=8, says=('folder',))
os.chmod(make(pc, 'closed', 5), 0); assert not pc.status()['outs']
here = lambda d, n: any(x['name'] == n and x['ok'] and x['incoming'] for x in d.status()['past'])
# a file with a space, from a folder that is not the device's, two at once, a name with odd letters
go('--as', 'PC Print', 'send', ids[a], f, g, says=('On the way', '2 files')); wait('both there', lambda: here(a, 'report one.pdf') and here(a, 'two.bin')); assert not b.status()['past']
os.chdir('/mnt'); open('/mnt/-x ü.txt', 'w').write('x'); go('send', ids[b], './-x ü.txt'); wait('odd name', lambda: here(b, '-x ü.txt'))
s = pc.status()['asked']; assert [(x['by'], x['peer'], x['file']) for x in s[:2]] == [('PC Print', a.fp_, 'report one.pdf'), ('PC Print', a.fp_, 'two.bin')] and s[2]['peer'] == b.fp_ and s[2]['by'].startswith('python'), s
# both send at the same time, and each file comes from the right one
n = len(pc.status()['past'])
for d, k in ((a, 'left.bin'), (b, 'right.bin')): d.src = make(d, k, 3_000_000)
t = [threading.Thread(target=d.send, args=(pc, d.src)) for d in (a, b)]; [x.start() for x in t]; [x.join() for x in t]
wait('both here', lambda: here(pc, 'left.bin') and here(pc, 'right.bin'), 40); p = {x['name']: x for x in pc.status()['past']}; assert p['left.bin']['peer'] == a.fp_ and p['right.bin']['peer'] == b.fp_ and p['left.bin']['place'] != p['right.bin']['place']


def phone(d, state, seen):
    """Answers like the app does."""
    import socket
    c = socket.socket(socket.AF_UNIX); c.connect(d.sock); c.sendall(b'{"do": "watch"}\n')
    for l in c.makefile():
        v = json.loads(l)
        if v.get('ev') == 'msg' and v['msg'].get('t') == 'notice':
            seen.append(v['msg'])
            if state[0]: d.ask('say', peer=pc.fp_, msg={'t': 'notice_done', 'id': v['msg']['id'], 'state': state[0]})


A, B, st = [], [], ['shown']
for d, k in ((a, A), (b, B)): threading.Thread(target=phone, args=(d, st, k), daemon=True).start()
time.sleep(.5)
go('notice', ids[b], 'Print is ready', 'Page 1 of 1', says=('shows it',)); assert len(B) == 1 and not A and (B[0]['title'], B[0]['text']) == ('Print is ready', 'Page 1 of 1')
go('notice', ids[a], 'x' * 500, 'y' * 5000 + '\n'); assert len(A) == 1 and len(A[0]['title']) == 80 and len(A[0]['text']) == 400
go('notice', ids[a], ' ', code=2); st[0] = 'off'; go('notice', ids[a], 'x', code=9, says=('turned off',)); st[0] = 'many'; go('notice', ids[a], 'x', code=9, says=('too many',))
st[0] = ''; assert 4 < go('notice', ids[a], 'x', code=9, says=('may be too old',))[1] < 9
assert 'Print is ready' not in open(pc.dir + '/data/state.json').read(), 'the words of a notice stay out of the file'
# away: a file waits and goes later, a notice does not
b.stop(); wait('b gone', lambda: not pc.on(b)); m = len(B); go('notice', ids[b], 'late', code=6, says=('does not wait',)); h = make(pc, 'later.txt', 50); go('send', ids[b], h, says=('is not connected', 'goes by itself'))
b.start(); wait('went later', lambda: here(b, 'later.txt'), 30); time.sleep(1); assert len(B) == m
# an older background program
if os.path.exists(old := ROOT + '/out/old/pc/target/debug/pcinterlinkd'):
    os.mkdir('/mnt/r3'); o = subprocess.Popen([old, '--dir', '/mnt/o', '--socket', f'/mnt/r3/{APP["id"]}.sock', '--port', '47200', '--no-mdns'], stderr=subprocess.DEVNULL); wait('old', lambda: os.path.exists(f'/mnt/r3/{APP["id"]}.sock')); go('devices', run='/mnt/r3', code=7, says=('older version',)); o.kill(); o.wait()
# nothing runs: the command starts it, and it ends by itself, unless it shall stay
def lives(r):
    import socket
    c = socket.socket(socket.AF_UNIX)
    try: c.connect(f'{r}/{APP["id"]}.sock'); return True
    except OSError: return False
    finally: c.close()
for k, stay in (('r4', False), ('r5', True)):
    r = '/mnt/' + k; os.mkdir(r); h = '/mnt/h' + k; os.makedirs(f'{h}/.config/{APP["id"]}'); json.dump({'stay': stay}, open(f'{h}/.config/{APP["id"]}/window.json', 'w'))
    e = {'XDG_CONFIG_HOME': h + '/.config', 'XDG_DATA_HOME': h + '/data', 'PCINTERLINK_IDLE': '3'}; go('devices', run=r, home=h, code=4, **e); assert lives(r); time.sleep(6); assert lives(r) == stay, (k, stay)
go('devices', run='/mnt/r4', home='/mnt/hr4', code=7, says=('not there',), PCINTERLINKD='', PATH='/nowhere') if not any(os.path.exists(f'{ROOT}/pc/{x}') for x in ('window/pcinterlinkd', 'target/release/pcinterlinkd', 'target/debug/pcinterlinkd')) else None
go('devices', run='/mnt/r4', home='/mnt/hr4', code=7, says=('cannot be started',), PCINTERLINKD='/mnt/not-there')
print(f'all good: {good} commands'); sys.stdout.flush(); [d.end() for d in list(Device.all)]; os._exit(0)
