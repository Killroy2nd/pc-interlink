# SPDX-License-Identifier: GPL-3.0-or-later
"""The PC's update against a pretend release page: what may go wrong, goes wrong here.

  python3 tests/renew_pc.py"""
import contextlib, hashlib, http.server, io, json, os, shutil, sys, tarfile, threading, zipfile
sys.dont_write_bytecode = True
import net
from net import ROOT

net.enter()
sys.path.insert(0, ROOT + '/pc/window')
import release as r

MINE = r.conf(ROOT + '/app.conf')['version']; NEXT = '9' + MINE[1:]; ID = r.conf(ROOT + '/app.conf')['id']
files, how = {}, {}


class Page(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        asked.append((self.path, dict(self.headers))); code, more = how.get(self.path, (200, {}))
        b = files.get(self.path)
        if b is None and code == 200: code = 404
        if code in (301, 302): self.send_response(code); self.send_header('Location', more['to']); self.end_headers(); return
        self.send_response(code)
        for k, v in more.items():
            if k != 'cut': self.send_header(k, v)
        b = b or b''; self.send_header('Content-Length', str(len(b))); self.end_headers()
        try: self.wfile.write(b[:len(b) // 2] if more.get('cut') else b)
        except OSError: pass


asked = []; s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Page); threading.Thread(target=s.serve_forever, daemon=True).start()
U = f'http://127.0.0.1:{s.server_port}'; real_ok = r.hosts_ok
r.API, r.FILES, r.hosts_ok = U + '/latest', U + '/dl', lambda u: u.startswith(U + '/')
T = '/mnt/up'; APP = T + '/out/app'; r.place = lambda: APP; r.why_not = lambda: None; n = 0


def says(words, f):
    global n
    try: f()
    except r.No as e: assert words in str(e), f'{e!s} instead of {words}'; n += 1; return
    raise AssertionError('nothing said: ' + words)
def good(what, ok):
    global n
    assert ok, what; n += 1
def page(version, body=''): files['/latest'] = json.dumps({'tag_name': 'v' + version, 'body': body}).encode()
def program(version):
    """The real program, which says another version of the same length."""
    b = open(net.PC_BIN, 'rb').read(); a = f'version={MINE}'.encode(); assert a in b and len(version) == len(MINE); return b.replace(a, f'version={version}'.encode())
def pack(version=NEXT, daemon=None, more=(), leave=(), app_id=ID):
    o = io.BytesIO()
    with tarfile.open(fileobj=o, mode='w:gz') as t:
        def add(name, b, mode=0o644): i = tarfile.TarInfo('pci/' + name); i.size, i.mode = len(b), mode; t.addfile(i, io.BytesIO(b))
        for d in ('pc/window', 'shared'):
            for f in sorted(os.listdir(f'{ROOT}/{d}')):
                p = f'{ROOT}/{d}/{f}'
                if os.path.isfile(p) and f not in leave and f not in ('pcinterlinkd', 'phone.apk'): add(f'{d}/{f}', open(p, 'rb').read())
        add('pc/window/pcinterlinkd', daemon or program(version), 0o755); add('LICENSE', b'x')
        add('app.conf', open(ROOT + '/app.conf').read().replace(f'version={MINE}', f'version={version}').replace(ID, app_id).encode())
        for i, b in more: t.addfile(i, io.BytesIO(b) if b else None)
    return o.getvalue()
def put(version=NEXT, tar=None, sums=None, apk=None):
    for k in [k for k in files if k.startswith('/dl')]: del files[k]
    d = f'/dl/v{version}/'; files[d + r.PACKAGE] = tar
    if apk: files[d + r.PHONE] = apk
    files[d + r.SUMS] = (sums if sums is not None else ''.join(f'{hashlib.sha256(files[d + f]).hexdigest()}  {f}\n' for f in (r.PACKAGE, r.PHONE) if d + f in files)).encode()
def load(): r.load(NEXT, MINE)
def untouched(): return open(APP + '/app.conf').read() == 'the old one' and os.listdir(T + '/out') == ['app']


os.makedirs(APP); open(APP + '/app.conf', 'w').write(f'id={ID}\n')
# ---- whom it asks
for u, ok in (('https://github.com/x', 1), ('https://objects.githubusercontent.com/a', 1), ('http://github.com/x', 0), ('https://github.com.example.org/', 0), ('https://github.com@localhost/', 0), ('https://examplegithubusercontent.com/', 0), ('https://github.com:8443/', 0), ('https://github.com:x/', 0), ('file:///etc/passwd', 0)): good(u, real_ok(u) == bool(ok))
# ---- looking
good('no release yet', r.look(MINE) is None)
page(MINE); good('the same', r.look(MINE) is None)
page('0.0.9'); good('an older one', r.look(MINE) is None)
page(NEXT, '## New\n- **Sun** is a [button](https://example.org)\n<b>x</b>\x07'); good('a newer one, in plain words', r.look(MINE) == {'version': NEXT, 'news': 'New\n• Sun is a button\nx'})
good('nothing about the person', set(k.lower() for k in asked[-1][1]) <= {'host', 'user-agent', 'accept', 'accept-encoding', 'connection'} and asked[-1][1]['User-Agent'] == 'pc-interlink' and '?' not in asked[-1][0])
for b in (b'<html>', b'[]', b'{}', b'{"tag_name": "v1.2.3; rm"}', b'{"tag_name": 5}'): files['/latest'] = b; says('makes no sense', lambda: r.look(MINE))
how['/latest'] = (403, {'X-RateLimit-Reset': '1900000000'}); says('too many questions', lambda: r.look(MINE)); how['/latest'] = (429, {}); says('in an hour', lambda: r.look(MINE)); how['/latest'] = (500, {}); says('error (500)', lambda: r.look(MINE))
how['/latest'] = (302, {'to': 'http://10.9.0.77/x'}); says('another place', lambda: r.look(MINE)); how['/latest'] = (302, {'to': U + '/two'}); files['/two'] = json.dumps({'tag_name': 'v' + NEXT}).encode(); good('sent on, to an allowed place', r.look(MINE)['version'] == NEXT); how.clear()
files['/latest'] = b'x' * (r.MB + 1); says('larger', lambda: r.look(MINE)); page(NEXT); how['/latest'] = (200, {'cut': 1}); says('broke in the middle', lambda: r.look(MINE)); how.clear()
was, r.API = r.API, 'http://127.0.0.1:9/latest'; ok, r.hosts_ok = r.hosts_ok, lambda u: True; says('cannot be reached', lambda: r.look(MINE)); r.API, r.hosts_ok = was, ok
# ---- loading
tar = pack(); open(APP + '/app.conf', 'w').write('the old one'); real_conf = r.conf; r.conf = lambda f: {'id': ID} if f == APP + '/app.conf' else real_conf(f)
says('no newer', lambda: r.load(MINE, MINE)); says('no newer', lambda: r.load('0.0.1', MINE)); says('no newer', lambda: r.load('../../x', MINE))
put(tar=tar); del files[f'/dl/v{NEXT}/SHA256SUMS']; says('no list of checksums', load)
put(tar=tar, sums=''); says('no checksum for', load); put(tar=tar, sums='0' * 64 + '  ' + r.PACKAGE); says('does not match', load); good('untouched', untouched())
put(tar=tar); how[f'/dl/v{NEXT}/{r.PACKAGE}'] = (200, {'cut': 1}); says('broke in the middle', load); how.clear(); good('untouched', untouched())
put(tar=tar); says('Stopped', lambda: r.load(NEXT, MINE, stop=lambda: True)); good('untouched', untouched())
def info(name, kind=tarfile.REGTYPE, link='', size=0): i = tarfile.TarInfo(name); i.type, i.linkname, i.size = kind, link, size; return i
for i, b in ((info('pci/../../evil', size=1), b'x'), (info('/etc/evil', size=1), b'x'), (info('pci/l', tarfile.SYMTYPE, '/etc'), None), (info('pci/l', tarfile.LNKTYPE, 'pci/app.conf'), None), (info('pci/f', tarfile.FIFOTYPE), None), (info('other/x', size=1), b'x')):
    put(tar=pack(daemon=b'x', more=[(i, b)])); says('should not', load)
good('nothing got out', untouched() and not os.path.exists(T + '/evil') and not os.path.exists('/etc/evil'))
put(tar=pack(daemon=b'x', more=[(info('pci/app.conf', size=1), b'x')])); says('damaged', load); put(tar=tar[:len(tar) // 2]); says('damaged', load); put(tar=b'nonsense'); says('damaged', load)
big = r.MB; r.MB = 1000; put(tar=pack(daemon=b'0' * 300_000)); says('larger', load) if len(files[f'/dl/v{NEXT}/{r.PACKAGE}']) > 60_000 else says('should not', load); r.MB = big
put(tar=pack(version=MINE, daemon=b'x')); says('another version', load); put(tar=pack(daemon=b'x', app_id='org.example.Other')); says('another version', load)
put(tar=pack(daemon=b'#!/bin/sh\nexit 1\n')); says('does not start', load); put(tar=pack(daemon=program(MINE))); says('does not start', load); put(tar=pack(leave=('client.py',))); says('does not start', load); good('untouched', untouched())
put(tar=tar, apk=b'no app'); says('phone app in the release', load); good('untouched', untouched())
os.makedirs(APP + '/pc/window'); open(APP + '/pc/window/phone.apk', 'w').write('earlier'); steps = []
put(tar=tar); r.load(NEXT, MINE, lambda w, p: steps.append(w)); new = APP + '.new'
good('the new one lies beside it', real_conf(new + '/app.conf')['version'] == NEXT and os.access(new + '/pc/window/pcinterlinkd', os.X_OK) and open(new + '/pc/window/phone.apk').read() == 'earlier' and list(dict.fromkeys(steps)) == ['Loading', 'Checking', 'Trying it out'])
shutil.rmtree(new); net.sh(f'mkdir {T}/full'); net.sh(f'mount -t tmpfs -o size=2m t {T}/full'); os.makedirs(T + '/full/app'); APP = T + '/full/app'; put(tar=tar); says('Not enough room', load); good('nothing left over', os.listdir(T + '/full') == ['app'])
# ---- the phone's app
for b in (b'', b'PK', os.urandom(5000)): open(T + '/a.apk', 'wb').write(b); good('no app', r.look_in(T + '/a.apk') is None)
with zipfile.ZipFile(T + '/a.apk', 'w') as z: z.writestr('AndroidManifest.xml', os.urandom(300))
good('no manifest', r.look_in(T + '/a.apk') is None)
print(f'all good: {n} checks'); sys.stdout.flush(); os._exit(0)
