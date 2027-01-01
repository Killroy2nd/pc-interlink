# SPDX-License-Identifier: GPL-3.0-or-later
"""The hard tests: two or three real programs in a private network, cut, frozen, killed, lied to.

  tests/hard.py            PC with PC
  tests/hard.py --phone    the phone's code (on a plain Java) with the PC
  tests/hard.py cuts ...   only the tests whose name holds one of these words"""
import base64, hashlib, json, os, random, re, shutil, socket, ssl, struct, sys, time, traceback
import net
from net import Device, Inside, pair, sh, wait

net.enter()
PHONE = '--phone' in sys.argv
ONLY = [a for a in sys.argv[1:] if not a.startswith('--')]
rnd = random.Random(7)
TESTS = []
LATE = []


def test(f): TESTS.append(f); return f
def sha(p): return hashlib.file_digest(open(p, 'rb'), 'sha256').hexdigest()


def make(d, name, size):
    p = os.path.join(d.dir, 'src'); os.makedirs(p, exist_ok=True)
    p = os.path.join(p, name)
    with open(p, 'wb') as f:
        while size > 0:
            f.write(os.urandom(min(size, 1 << 20))); size -= 1 << 20
    return p


def files(d):
    return sorted(os.path.join(a, x) for a, _, l in os.walk(d) for x in l)


def duo(n1='Workbench', n2='Pocket', **k):
    """A PC and a phone, already paired."""
    a = Device(n1, '10.9.0.1', **k); b = Device(n2, '10.9.0.2', kind='phone', java=PHONE, **k)
    r = pair(a, b); assert r[0]['step'] == r[1]['step'] == 'done', r
    wait('first line', lambda: a.on(b) and b.on(a))
    return a, b


def arrived(frm, to, id, src, secs=60):
    wait('file arrives', lambda: (frm.past(id) or {}).get('ok'), secs)
    p = to.past(id)
    assert p and p['ok'], p
    assert sha(p['place']) == sha(src), 'content differs'
    return p['place']


def clean(*ds):
    """Nothing half left over, no double."""
    for d in ds:
        left = [f for f in files(d.down) if '.pcinterlink-' in f]
        assert not left, left
        assert not d.status()['ins'] and not d.status()['outs'], d.status()


class Raw:
    """Speaks the wire by hand, with the identity of a device or a made-up one."""
    def __init__(self, at, who=None, src=None):
        c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
        c.minimum_version = ssl.TLSVersion.TLSv1_3
        d = (who or stranger()).dir + '/data'
        pem = '/mnt/raw.pem'
        b = lambda f, n: f'-----BEGIN {n}-----\n{base64.encodebytes(open(f, "rb").read()).decode()}-----END {n}-----\n'
        open(pem, 'w').write(b(d + '/key.der', 'PRIVATE KEY') + b(d + '/cert.der', 'CERTIFICATE'))
        c.load_cert_chain(pem)
        with Inside(who or stranger()):
            self.s = c.wrap_socket(socket.create_connection((at.ip, at.port), 5))
        self.s.settimeout(5); self.b = b''
    def msg(self, **k): self.raw(1, json.dumps(k).encode())
    def piece(self, id, at, data): self.raw(2, bytes.fromhex(id) + struct.pack('>Q', at) + data)
    def raw(self, kind, body): self.s.sendall(struct.pack('>IB', len(body) + 1, kind) + body)
    def get(self, *t):
        """Next message of one of these names; None if the line was closed."""
        while True:
            try:
                while len(self.b) < 4 or len(self.b) < 4 + struct.unpack('>I', self.b[:4])[0]:
                    x = self.s.recv(65536)
                    if not x: return None
                    self.b += x
            except (ConnectionError, ssl.SSLError): return None
            n = struct.unpack('>I', self.b[:4])[0]
            k, body, self.b = self.b[4], self.b[5:4 + n], self.b[4 + n:]
            if k == 1:
                m = json.loads(body)
                if not t or m['t'] in t: return m
    def session(self, name='Evil', **v):
        self.msg(t='hello', **(v or {'v': 1}), name=name, kind='phone', pic='', port=1)
        return self.get('hello')


_s = {}
def stranger():
    if 's' not in _s: _s['s'] = Device('Stranger', '10.9.0.66')
    return _s['s']


# ------------------------------------------------------------------ pairing

@test
def pairing_by_code():
    a = Device('Küche & PC', '10.9.0.1'); b = Device('Pocket', '10.9.0.2', kind='phone', java=PHONE)
    code = a.ask('invite')['code']
    assert '10.9.0.1' in code and 'pcinterlink://pair?' in code
    r = pair(a, b); assert r[0]['step'] == r[1]['step'] == 'done', r
    wait('line', lambda: a.on(b) and b.on(a))
    wait('names', lambda: b.peer(a)['name'] == 'Küche & PC' and a.peer(b)['name'] == 'Pocket')
    for d in (a, b):
        for f in os.listdir(d.dir + '/data'):
            assert os.stat(f'{d.dir}/data/{f}').st_mode & 0o77 == 0, f'{f} can be read by others'
    # after a restart of both they know each other still
    a.stop(); b.stop(); a.start(); b.start()
    wait('line after restart', lambda: a.on(b) and b.on(a))


@test
def pairing_refused():
    a = Device('A', '10.9.0.1'); b = Device('B', '10.9.0.2', java=PHONE)
    r = pair(a, b, (False, True)); assert r[0]['why'] == 'refused_here' and r[1]['why'] == 'refused', r
    r = pair(a, b, (True, False)); assert r[0]['why'] == 'refused' and r[1]['why'] == 'refused_here', r
    assert not a.status()['peers'] and not b.status()['peers']
    # a code works once
    e = b.watch(); code = a.ask('invite')['code']
    wrong = re.sub(r's=[^&]+', 's=' + base64.urlsafe_b64encode(b'x' * 16).decode().rstrip('='), code)
    def go(c):
        b.ask('join', code=c)
        while True:
            x = json.loads(e.readline())
            if x.get('ev') == 'pair': return x
    assert go(wrong)['why'] == 'wrong_code'
    assert go(code)['step'] == 'words'
    b.ask('answer', yes=False)
    while (x := json.loads(e.readline())).get('ev') != 'pair': pass
    assert x['why'] == 'refused_here', x
    assert go(code)['why'] == 'no_code'
    # guessing closes the door
    code = a.ask('invite')['code']
    assert [go(wrong)['why'] for _ in range(6)] == ['wrong_code'] * 5 + ['no_code']
    # without an open code nobody gets in
    assert go(code)['why'] == 'no_code'
    # somebody else answers at that address: nothing is told to them
    other = Device('Impostor', '10.9.0.3')
    code = a.ask('invite')['code'].replace('10.9.0.1', '10.9.0.3')
    assert go(code)['why'] == 'stranger'


# ------------------------------------------------------------------ PC with PC, without a code to scan

def near(a, b, go, yes=(True, True), sign=None):
    """b asks a. Both must show the same number."""
    ea, eb = a.watch(), b.watch(); assert b.ask('join_near', **go) is True
    def until(f, *steps):
        while True:
            e = json.loads(f.readline())
            if e.get('ev') == 'pair' and e['step'] in steps: return e
    y = until(eb, 'words', 'failed')
    if y['step'] == 'failed': return None, y
    x = until(ea, 'words', 'failed'); assert x['number'] == y['number'] and re.fullmatch(r'\d{4} \d{4}', x['number']), (x, y)
    assert (x['name'], y['name']) == (b.name, a.name), (x, y)
    a.ask('answer', yes=yes[0]); b.ask('answer', yes=yes[1]); return until(ea, 'done', 'failed'), until(eb, 'done', 'failed')


@test
def near_by_list():
    a = Device('Desk', '10.9.0.1', mdns=True); b = Device('Couch Deck', '10.9.0.2', kind='deck', mdns=True); c = Device('Bystander', '10.9.0.3', mdns=True)
    time.sleep(1); assert all(d.status()['near'] is None for d in (a, b, c))
    w = {d.name: d.watch() for d in (a, b)}  # the page belongs to a window
    a.ask('near', on=True); time.sleep(2); assert b.status()['near'] is None and not a.status()['near']['list'], 'alone'
    b.ask('near', on=True); t = time.time(); seen = lambda d: [(x['name'], x['kind'], x['known']) for x in d.status()['near']['list']]
    wait('they see each other', lambda: seen(a) == [('Couch Deck', 'deck', False)] and seen(b) == [('Desk', 'pc', False)], 10); print(f'    found after {time.time() - t:.1f} s')
    fp = b.status()['near']['list'][0]['fp']; assert fp == a.fp_
    # a no on either side
    r = near(a, b, {'fp': fp}, (False, True)); assert (r[0]['why'], r[1]['why']) == ('refused_here', 'refused'), r
    r = near(a, b, {'fp': fp}, (True, False)); assert (r[0]['why'], r[1]['why']) == ('refused', 'refused_here'), r
    assert not a.status()['peers'] and not b.status()['peers']
    r = near(a, b, {'fp': fp}); assert r[0]['step'] == r[1]['step'] == 'done', r
    wait('line', lambda: a.on(b) and b.on(a)); wait('names and kinds', lambda: a.peer(b)['name'] == 'Couch Deck' and a.peer(b)['kind'] == 'deck' and b.peer(a)['name'] == 'Desk'); assert seen(b) == [('Desk', 'pc', True)]
    for x, y in ((a, b), (b, a)): src = make(x, 'save.bin', 3_000_000); arrived(x, y, x.send(y, src), src)
    # closed: gone from the list, and nobody is asked
    a.ask('near', on=False); wait('gone from the list', lambda: not seen(b), 10); assert a.status()['near'] is None
    # a window that vanishes takes its page with it
    w['Couch Deck'].close(); wait('closed with the window', lambda: b.status()['near'] is None, 5)
    assert not c.status()['peers'] and c.status()['near'] is None


@test
def near_by_typing():
    a = Device('Desk', '10.9.0.1'); b = Device('Deck', '10.9.0.2', kind='deck', port=47113); e = b.watch(); f = a.watch()
    b.ask('near', on=True); code = b.status()['near']['code']; assert re.fullmatch(r'[0-9A-Z]{4} [0-9A-Z]{4}', code), code
    for bad in ('', 'AAAA AAAA', code[:-1], '../..'): assert 'error' in a.ask('join_near', code=bad), bad
    r = near(b, a, {'code': code.lower().replace(' ', '')}); assert r[0]['step'] == r[1]['step'] == 'done', r
    wait('line', lambda: a.on(b) and b.on(a)); a.ask('forget', peer=b.fp_); b.ask('forget', peer=a.fp_)
    r = near(b, a, {'code': '10.9.0.2:47113'}); assert r[0]['step'] == 'done', r
    a.ask('forget', peer=b.fp_); b.ask('forget', peer=a.fp_)
    # nobody there, oneself, and a page that is closed
    assert near(b, a, {'code': '10.9.0.99'})[1]['why'] == 'unreachable'
    a.ask('near', on=True); assert near(a, a, {'code': a.status()['near']['code']})[1]['why'] == 'myself'
    b.ask('near', on=False); assert near(b, a, {'code': code})[1]['why'] == 'not_open'
    assert not a.status()['peers'] and not b.status()['peers']


@test
def near_and_strangers():
    """Who sits in the same network and lies."""
    a = Device('Desk', '10.9.0.1'); b = Device('Deck', '10.9.0.2', kind='deck'); m = Device('Middle', '10.9.0.3'); n = Device('Middle', '10.9.0.4'); w = [d.watch() for d in (a, b, m, n)]
    say = dict(v=1, name='Deck', kind='deck', port=47110)
    # page closed, or only a phone's code on the screen: no question, whatever is said
    r = Raw(a); r.msg(t='pair_start', near=True, **say); assert r.get('pair_no')['why'] == 'not_open'
    a.ask('invite'); r = Raw(a); r.msg(t='pair_start', near=True, **say); assert r.get('pair_no')['why'] == 'not_open'
    a.ask('uninvite'); a.ask('near', on=True)
    for near_ in ('true', 1, None): r = Raw(a); r.msg(t='pair_start', near=near_, **say); assert r.get('pair_no')['why'] == 'no_code', near_
    # somebody in the middle: one pairing with each side. The numbers differ, as both certificates are in them
    for d in (b, m): d.ask('near', on=True)
    n.ask('join_near', code='10.9.0.1'); b.ask('join_near', code='10.9.0.3')
    def number(f):
        while (x := json.loads(f.readline())).get('step') != 'words': pass
        return x['number']
    x = [number(f) for f in w]; assert x[0] == x[3] and x[1] == x[2] and x[0] != x[1], x
    # while a person compares one number nobody else gets a question
    r = Raw(a); r.msg(t='pair_start', near=True, **say); assert r.get('pair_no')['why'] == 'busy'
    for d in (a, b): d.ask('answer', yes=False)
    time.sleep(.5); assert not any(d.status()['peers'] for d in (a, b, m, n))
    # both press at the same moment: at worst both are told, and the next try works
    a.ask('near', on=True); b.ask('near', on=True); a.ask('join_near', code='10.9.0.2'); b.ask('join_near', code='10.9.0.1'); time.sleep(1.5)
    for d in (a, b): d.ask('answer', yes=False)
    time.sleep(.5); assert near(a, b, {'code': '10.9.0.1'})[0]['step'] == 'done'


@test
def man_in_the_middle():
    """The page with the code was changed on its way: somebody sits between and passes everything on."""
    a = Device('A', '10.9.0.1'); b = Device('B', '10.9.0.2', java=PHONE); m = Device('Middle', '10.9.0.3'); m.kill()
    code = a.ask('invite')['code'].replace('10.9.0.1', '10.9.0.3')
    cert = open(m.dir + '/data/cert.der', 'rb').read()
    code = re.sub('f=[^&]+', 'f=' + base64.urlsafe_b64encode(hashlib.sha256(cert).digest()).decode().rstrip('='), code)
    ea, eb = a.watch(), b.watch()
    with Inside(m): l = socket.create_server((m.ip, m.port))
    l.settimeout(10); b.ask('join', code=code); host = Raw(a, m)
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); c.load_cert_chain('/mnt/raw.pem')
    guest = Raw.__new__(Raw); guest.s = c.wrap_socket(l.accept()[0], server_side=True); guest.s.settimeout(5); guest.b = b''
    for frm, to, what in ((guest, host, 'pair_start'), (host, guest, 'pair_commit'), (guest, host, 'pair_nonce'), (host, guest, 'pair_reveal')):
        x = frm.get(what); assert x, what; to.msg(**x)
    def words(e):
        while True:
            x = json.loads(e.readline())
            if x.get('ev') == 'pair': assert x['step'] == 'words', x; return x['words']
    wa, wb = words(ea), words(eb); assert wa != wb, 'the same words in spite of somebody in between'
    print(f'    the person sees {" ".join(wa)} here and {" ".join(wb)} there')
    b.ask('answer', yes=False); time.sleep(.3); assert not b.status()['peers'] and not a.status()['peers']; l.close()


@test
def strangers():
    a, b = duo()
    for first in ({'t': 'hello', 'v': 1}, {'t': 'offer', 'id': 'aa' * 16, 'name': 'x', 'size': 1}, {'t': 'pair_start', 'secret': ''}, {'t': 'pair_start', 'secret': 'zz'}):
        r = Raw(a); r.msg(**first); m = r.get()
        assert m in ({'t': 'bye', 'why': 'not_paired'}, {'t': 'pair_no', 'why': 'no_code'}), m
        assert r.get() is None
    r = Raw(a); r.raw(1, b'{"t":"' + b'x' * 5000 + b'"}'); assert r.get() is None
    r = Raw(a); r.piece('aa' * 16, 0, b'x'); assert r.get() is None
    with Inside(stranger()):
        for junk in (b'GET / HTTP/1.1\r\n\r\n', os.urandom(3000), b'\0' * 100):
            s = socket.create_connection((a.ip, a.port)); s.sendall(junk); s.settimeout(12)
            try: s.recv(1000)
            except ConnectionError: pass
            s.close()
        # without a certificate, and with old TLS
        for v in (ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3):
            c = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE; c.maximum_version = v
            try:
                with c.wrap_socket(socket.create_connection((a.ip, a.port))) as s: assert not s.recv(100), 'answered without certificate'
            except (ssl.SSLError, ConnectionError): pass
        # hundreds who say nothing must not lock out the known phone
        many = []
        for _ in range(300):
            many.append(socket.create_connection((a.ip, a.port)))
    a.reset() if PHONE else b.reset()
    t = time.time(); wait('line in spite of a crowd', lambda: a.on(b) and b.on(a), 10)
    assert a.memory() < 60, a.memory()
    for s in many: s.close()


# ------------------------------------------------------------------ files

@test
def files_both_ways():
    a, b = duo()
    for frm, to in ((a, b), (b, a)):
        for size in (0, 1, 65535, 65536, 65537, 2 * 1024 * 1024 + 1, 60_000_000):
            src = make(frm, f'f{size}.bin', size)
            id = frm.send(to, src)
            place = arrived(frm, to, id, src)
            assert place == f'{to.down}/{frm.name}/f{size}.bin', place
            said = frm.past(id)['place']
            assert said == f'Downloads/{frm.name}', said
        # the same name again: nothing is overwritten
        src = make(frm, 'f1.bin', 10)
        assert arrived(frm, to, frm.send(to, src), src).endswith('/f1 (2).bin')
        assert os.path.getsize(f'{to.down}/{frm.name}/f1.bin') == 1
    # another folder
    new = a.dir + '/My pictures'; os.mkdir(new)
    assert a.ask('folder', peer=b.fp_, path=new) is True
    assert a.ask('folder', peer=b.fp_, path=new + '/no') == {'error': 'folder'}
    src = make(b, 'pic.jpg', 5000); assert arrived(b, a, b.send(a, src), src) == new + '/pic.jpg'
    wait('tidy', lambda: not a.status()['ins']); clean(a, b)


@test
def odd_names():
    a, b = duo(n2='Ted / "Ä" ..')
    names = ['Ä ö ü ß.txt', '漢字かな.pdf', '🙂🙃.png', ' lead and trail .txt', '-rf', '--help', 'a\nb.txt', 'tab\there', "quote'\".sh", '$(touch x)`id`;&.sh',
             '.hidden', '...', 'photo\u202egpj.exe', 'x' * 250, '漢' * 83, 'a' * 245 + '.jpeg', '%2e%2e%2f', 'CON', 'back\\slash', 'q?*<>|:.txt', 'e\u0301.txt', '~']
    before = files('/mnt')
    for frm, to in ((b, a), (a, b)):
        ids = []
        for n in names:
            src = make(frm, n, 100 + len(n)); ids.append((frm.send(to, src), src))
        # a name that is no valid text at all
        src = os.fsencode(frm.dir) + b'/src/bad\xff\xfename.txt'
        open(src, 'wb').write(b'hi'); 
        for id, src in ids:
            p = arrived(frm, to, id, src)
            f = os.path.basename(p)
            assert os.path.dirname(os.path.dirname(p)) == to.down, p
            assert not f.startswith('.') and len(f.encode()) <= 255 and not any(ord(c) < 32 or c == '\u202e' for c in f), f
    wait('tidy', lambda: not a.status()['ins'] and not b.status()['ins']); clean(a, b)


@test
def cut_a_hundred_times():
    """One big file each way at the same time, and the line is cut a hundred times in five ways."""
    a, b = duo()
    for d in (a, b): d.slow(4)
    size = 220_000_000
    s1, s2 = make(a, 'big-a.bin', size), make(b, 'big-b.bin', size)
    i1, i2 = a.send(b, s1), b.send(a, s2)
    ways, n, ups = {}, 0, 0
    t0 = time.time()
    while n < 100:
        wait('line comes back', lambda: a.on(b) and b.on(a), 30); ups += 1
        time.sleep(rnd.uniform(.02, .5))
        if a.past(i2) and b.past(i1): raise AssertionError(f'arrived after {n} cuts already: file too small for this test')
        way = rnd.choices(['reset', 'vanish', 'blink', 'kill', 'freeze'], [5, 2, 2, 2, 1])[0]
        d = rnd.choice([a, b]); ways[way] = ways.get(way, 0) + 1; n += 1
        if way == 'reset': d.reset()
        elif way == 'vanish': d.cable(False); time.sleep(rnd.uniform(1, 1.6)); d.cable(True)
        elif way == 'blink': d.cable(False); time.sleep(rnd.uniform(.05, .3)); d.cable(True)
        elif way == 'kill': d.kill(); d.start()
        elif way == 'freeze': d.freeze(True); time.sleep(rnd.uniform(.3, 2)); d.freeze(False)
    for d in (a, b): d.slow(0)
    arrived(a, b, i1, s1, 120); arrived(b, a, i2, s2, 120)
    assert len(files(a.down)) == len(files(b.down)) == 1, (files(a.down), files(b.down))
    wait('tidy', lambda: not any(d.status()['ins'] or d.status()['outs'] for d in (a, b))); clean(a, b)
    print(f'    {n} cuts {ways}, 2 x {size // 10**6} MB whole after {time.time() - t0:.0f} s; memory {a.memory()} and {b.memory()} MB')


@test
def small_files_exactly_once():
    """The dangerous moment is the end: stored, but "done" got lost. Nothing may be there twice."""
    a, b = duo()
    for d in (a, b): d.slow(1)
    want = {}
    for i in range(150):
        frm, to = (a, b) if i % 2 else (b, a)
        src = make(frm, f's{i}.bin', rnd.choice([0, 300, 40_000, 400_000])); want[i] = (frm, to, frm.send(to, src), src)
    n = 0
    while n < 80 and any(d.status()['outs'] for d in (a, b)):
        time.sleep(rnd.uniform(0, .15)); d = rnd.choice([a, b]); n += 1
        if rnd.random() < .25: d.kill(); d.start()
        else: d.reset()
    for frm, to, id, src in want.values(): arrived(frm, to, id, src)
    assert len(files(a.down)) == len(files(b.down)) == 75, (len(files(a.down)), len(files(b.down)))
    wait('tidy', lambda: not any(d.status()['ins'] for d in (a, b))); clean(a, b)
    print(f'    150 files, {n} cuts, each there once')


@test
def full_disk():
    a, b = duo()
    for frm, to in ((b, a), (a, b)):
        small = to.dir + '/small'; os.mkdir(small); sh(f'mount -t tmpfs -o size=12m t {small}')
        to.ask('folder', peer=frm.fp_, path=small)
        src = make(frm, 'too-big.bin', 30_000_000); id = frm.send(to, src)
        wait('said before sending', lambda: (frm.out(id) or {}).get('problem') == 'space')
        assert not files(small)
        # a small file behind it goes through all the same
        s2 = make(frm, 'fits.bin', 1000); arrived(frm, to, frm.send(to, s2), s2)
        # the disk fills up while the file is coming
        frm.slow(4); s3 = make(frm, 'almost.bin', 10_000_000)
        i3 = frm.send(to, s3); wait('moving', lambda: [f for f in files(small) if '.pcinterlink-' in f and os.path.getsize(f) > 10**6])
        f = os.open(small + '/other', os.O_WRONLY | os.O_CREAT)
        try:
            while True: os.write(f, b'x' * 65536)
        except OSError: os.close(f)
        wait('said in the middle', lambda: (frm.out(i3) or {}).get('problem') == 'space')
        assert files(small) == [small + '/fits.bin', small + '/other'], files(small)
        assert to.on(frm), 'the line must survive a full disk'
        os.remove(small + '/other'); frm.slow(0)
        frm.ask('retry', id=i3); arrived(frm, to, i3, s3)
        to.ask('folder', peer=frm.fp_, path=to.down); frm.ask('retry', id=id); arrived(frm, to, id, src)


@test
def folder_trouble():
    a, b = duo()
    for frm, to in ((b, a), (a, b)):
        d = to.dir + '/drive'; os.mkdir(d); to.ask('folder', peer=frm.fp_, path=d)
        os.rename(d, d + '-unplugged')
        src = make(frm, 'x.bin', 1000); id = frm.send(to, src)
        wait('folder is gone', lambda: (frm.out(id) or {}).get('problem') == 'folder')
        assert not os.path.exists(d), 'made a folder where a drive should be'
        os.rename(d + '-unplugged', d); frm.ask('retry', id=id); arrived(frm, to, id, src)
        sh(f'mount -t tmpfs -o ro t {d}')
        id = frm.send(to, src); wait('may not write', lambda: (frm.out(id) or {}).get('problem') == 'denied')
        sh(f'umount {d}'); frm.ask('retry', id=id); arrived(frm, to, id, src)


@test
def source_changes():
    a, b = duo()
    for frm, to in ((a, b), (b, a)):
        frm.slow(3); src = make(frm, 'log.bin', 12_000_000); frm.send(to, src); time.sleep(.25)
        with open(src, 'r+b') as f: f.write(b'new start'); f.seek(0, 2); f.write(b'more')
        wait('the new one arrives', lambda: [f for f in files(to.down) if f.endswith('log.bin') and sha(f) == sha(src)])
        assert len(files(to.down)) == 1, files(to.down)
        src = make(frm, 'gone.bin', 6_000_000); frm.cable(False); id = frm.send(to, src); os.remove(src); frm.cable(True)
        wait('honest about it', lambda: (frm.out(id) or {}).get('problem') == 'missing')
        frm.ask('cancel', id=id); assert not frm.status()['outs']; frm.slow(0)


@test
def cancelling():
    a, b = duo()
    for frm, to in ((a, b), (b, a)):
        frm.slow(5)
        for who in (frm, to):
            src = make(frm, 'no.bin', 20_000_000); id = frm.send(to, src)
            wait('moving', lambda: [f for f in files(to.down) if os.path.getsize(f) > 10**6])
            assert who.ask('cancel', id=id) is True
            wait('gone on both sides', lambda: not files(to.down) and not any(d.status()['ins'] or d.status()['outs'] for d in (a, b)))
        # taken back while there is no line: must not come later
        src = make(frm, 'late.bin', 20_000_000); id = frm.send(to, src)
        wait('moving', lambda: [f for f in files(to.down) if os.path.getsize(f) > 10**6])
        to.cable(False); wait('noticed', lambda: not to.on(frm)); to.ask('cancel', id=id); to.cable(True)
        wait('sender learns it', lambda: not frm.status()['outs']); assert not files(to.down)
        frm.slow(0); src = make(frm, 'yes.bin', 1000); os.remove(arrived(frm, to, frm.send(to, src), src))


@test
def two_devices_at_once():
    a, b = duo(); c = Device('Couch Deck', '10.9.0.3', kind='deck')
    r = pair(a, c); assert r[0]['step'] == 'done', r
    wait('both', lambda: a.on(b) and a.on(c))
    jobs = []
    for d in (b, c):
        for i in range(6): src = make(d, f'same{i}.bin', 8_000_000 + i); jobs.append((d, a, d.send(a, src), src))
        src = make(a, f'for-{d.n}.bin', 20_000_000); jobs.append((a, d, a.send(d, src), src))
    one = a.dir + '/one'; os.mkdir(one)
    for d in (b, c): a.ask('folder', peer=d.fp_, path=one)
    for frm, to, id, src in jobs: arrived(frm, to, id, src)
    assert len(files(b.down)) == len(files(c.down)) == 1
    # losing one does not touch the other
    c.cable(False); wait('noticed', lambda: not a.on(c)); assert a.on(b); c.cable(True); wait('back', lambda: a.on(c))
    print(f'    memory of the PC: {a.memory()} MB')


# ------------------------------------------------------------------ the line

@test
def short_messages_overtake_files():
    """The touchpad must feel direct, also while a big file fills a slow line with a long queue."""
    for frm, to in zip(*[(d := duo()), d[::-1]]):
        to.ask('status'); e = to.watch()
        for mb in (2, 5, 20):
            frm.queue(mb); src = make(frm, f'big{mb}.bin', int(mb * 9e6)); id = frm.send(to, src); t0 = time.time(); time.sleep(.5)
            took = []
            i = 0
            while time.time() - t0 < 5:
                i += 1; t = time.time(); assert frm.ask('say', peer=to.fp_, msg={'t': 'note_test', 'i': i})
                while True:
                    x = json.loads(e.readline())
                    if x.get('ev') == 'msg': assert x['msg']['i'] == i; break
                took.append((time.time() - t) * 1000); time.sleep(.01)
            assert not to.past(id), 'file was through already'
            wait('file', lambda: to.past(id), 60); full = time.time() - t0; took.sort()
            print(f'    {frm.name}, {mb} MB/s: half of them under {took[len(took) // 2]:.0f} ms, 95 of 100 under {took[len(took) * 95 // 100]:.0f} ms, slowest {took[-1]:.0f} ms; file used {os.path.getsize(src) / 1e4 / full / mb:.0f} % of the line')
            LATE.append(took[len(took) * 95 // 100])
            frm.queue(0); os.remove(arrived(frm, to, id, src)); os.remove(src)
    assert max(LATE) < 50, LATE


@test
def asleep_and_awake():
    a, b = duo()
    for d, o in ((a, b), (b, a)):
        d.freeze(True); t = time.time()
        wait('the other side notices', lambda: not o.on(d), 5); dt = time.time() - t
        assert o.peer(d)['why'] == 'silent', o.peer(d)
        time.sleep(1); d.freeze(False); t = time.time()
        wait('comes back by itself', lambda: a.on(b) and b.on(a), 10)
        print(f'    {d.name} asleep: noticed after {dt:.1f} s, back {time.time() - t:.1f} s after waking')
    # a file sent to a sleeping device waits and goes by itself
    b.freeze(True); wait('noticed', lambda: not a.on(b)); src = make(a, 'later.bin', 100_000); id = a.send(b, src); time.sleep(1); assert a.out(id)
    b.freeze(False); arrived(a, b, id, src)


@test
def deck_wakes_up():
    """With the real waiting times: it slept, and what the other side said meanwhile never arrived."""
    a = Device('Desk', '10.9.0.1', args=[]); b = Device('Deck', '10.9.0.2', kind='deck', args=[]); assert pair(a, b)[0]['step'] == 'done'; wait('line', lambda: a.on(b) and b.on(a))
    for secs in (8, 40):
        b.freeze(True); b.cable(False); time.sleep(secs); b.cable(True); b.freeze(False); t = time.time()
        src = make(b, 'x.bin', 1000); arrived(b, a, b.send(a, src), src, 20); print(f'    slept {secs} s: a file is over {time.time() - t:.1f} s after waking'); assert time.time() - t < 12
    # the other side went away meanwhile: known soon after waking, not after the usual 28 s
    b.freeze(True); a.cable(False); time.sleep(8); b.freeze(False); t = time.time(); wait('the dead line is noticed', lambda: not b.on(a), 9); print(f'    dead line noticed {time.time() - t:.1f} s after waking'); a.cable(True); wait('back', lambda: a.on(b) and b.on(a), 15)
    b.ask('line', peer=a.fp_, on=False); wait('off', lambda: not a.on(b)); b.freeze(True); time.sleep(8); b.freeze(False); time.sleep(6); assert not a.on(b), 'turned off by a person: stays off'


@test
def network_sleeps():
    a, b = duo()
    for d in (a, b):
        d.cable(False); wait('both notice', lambda: not a.on(b) and not b.on(a), 5); time.sleep(3)
        d.cable(True); t = time.time(); wait('back', lambda: a.on(b) and b.on(a), 10); print(f'    Wi-Fi back: line after {time.time() - t:.1f} s')
    # Reconnect pressed while all is well must not harm
    for _ in range(20): a.ask('nudge', peer=b.fp_); b.ask('nudge')
    time.sleep(1); assert a.on(b) and b.on(a)


@test
def new_address():
    a, b = duo()
    for d, ip in ((a, '10.9.0.50'), (b, '10.9.0.51'), (a, '10.9.0.1')):
        d.address(ip); t = time.time(); wait(f'{d.name} found at its new address', lambda: a.on(b) and b.on(a) and d.ip in str((b if d is a else a).peer(d)['addrs'][:1]) + str(d is b), 15)
        src = make(a, 'x.bin', 1000); arrived(a, b, a.send(b, src), src); print(f'    {d.name} moved: line after {time.time() - t:.1f} s')
    # the old address now belongs to somebody else: they get nothing
    a.cable(False); time.sleep(1.2); x = Device('Newcomer', '10.9.0.1'); t = time.time(); time.sleep(1.5)
    assert not x.status()['peers'] and not b.on(a); assert b.peer(a)['why'] in ('stranger', 'silent', 'unreachable'), b.peer(a)
    a.address('10.9.0.77'); a.cable(True); wait('still finds its way', lambda: a.on(b) and b.on(a), 15)


@test
def both_moved():
    """Both have new addresses: only asking the network helps."""
    a = Device('Workbench', '10.9.0.1', mdns=True); b = Device('Pocket', '10.9.0.2', kind='phone', java=PHONE, mdns=True)
    r = pair(a, b); assert r[1]['step'] == 'done'; wait('line', lambda: a.on(b) and b.on(a))
    a.stop(); b.stop(); a.address('10.9.0.91'); b.address('10.9.0.92'); a.start(); b.start(); t = time.time()
    if PHONE:
        # on Android the system does the search; here the test plays its part
        tag = hashlib.sha256(b'pcinterlink tag' + bytes.fromhex(a.fp_)).hexdigest()[:16]
        time.sleep(1); assert not b.on(a); b.ask('found', tag=tag, ip=a.ip, port=a.port)
    wait('found by mDNS', lambda: a.on(b) and b.on(a), 30); print(f'    found after {time.time() - t:.1f} s')


@test
def both_call_at_once():
    a, b = duo(); worst = 0
    for i in range(40):
        for d in (a, b): d.cable(False)
        if i % 4 == 0: wait('down', lambda: not a.on(b) and not b.on(a))
        for d in (a, b): d.reset()
        for d in (a, b): d.cable(True)
        for d in (a, b): d.ask('nudge')
        t = time.time(); wait('line', lambda: a.on(b) and b.on(a), 10); worst = max(worst, time.time() - t)
    ea, eb = a.watch(), b.watch(); time.sleep(3)
    for f, o in ((ea, b), (eb, a)):
        f.flush()
    src = make(a, 'x.bin', 1000); arrived(a, b, a.send(b, src), src)
    lines = []
    while True:
        x = json.loads(ea.readline())
        if x['ev'] == 'line': lines.append(x)
        if x['ev'] == 'file' and x['state'] == 'done': break
    assert not lines, f'the line flaps: {lines}'
    print(f'    40 times, slowest {worst:.1f} s')


@test
def turned_off_by_a_person():
    a, b = duo()
    for d, o in ((a, b), (b, a)):
        d.ask('line', peer=o.fp_, on=False)
        wait('both off', lambda: not a.on(b) and not b.on(a)); wait('reason', lambda: o.peer(d)['why'] == 'off_there'); time.sleep(2)
        assert not a.on(b) and not b.on(a), 'came back against the will'
        o.ask('nudge', peer=d.fp_); time.sleep(.8); assert not a.on(b) and o.peer(d)['why'] == 'off_there', o.peer(d)
        d.stop(); d.start(); time.sleep(.5); assert not a.on(b), 'forgot it after a restart'
        d.ask('line', peer=o.fp_, on=True); wait('on again', lambda: a.on(b) and b.on(a))
    b.ask('forget', peer=a.fp_); wait('the other side says why', lambda: not a.on(b) and a.peer(b)['why'] == 'not_paired'); assert not b.status()['peers']
    r = pair(a, b); assert r[0]['step'] == r[1]['step'] == 'done', r; wait('paired anew', lambda: a.on(b) and b.on(a)); assert len(a.status()['peers']) == 1


@test
def switched_off_altogether():
    """The one switch: nothing open, nothing searched, nothing called, also after a restart; the single lines keep their choice."""
    a, b = duo(mdns=True); c = Device('Third', '10.9.0.9'); pair(a, c); wait('both', lambda: a.on(b) and a.on(c)); a.ask('line', peer=c.fp_, on=False); wait('c off', lambda: not a.on(c))
    def sockets(d): return [l for l in net.sh('ss -Hltunp', d.ns).splitlines() if f'pid={d.proc.pid},' in l]
    assert sockets(a) and a.status()['on']; src = make(b, 'late.bin', 300_000); a.ask('switch', on=False)
    wait('off on both', lambda: not a.on(b) and not b.on(a)); wait('the phone knows why', lambda: b.peer(a)['why'] == 'off_there')
    def dead():
        wait('nothing open', lambda: not sockets(a)); s = a.status(); assert s['on'] is False and {p['state'] for p in s['peers']} == {'off'}, s
        assert a.ask('invite') == {'error': 'off'}; a.ask('near', on=True); assert a.status()['near'] is None
    dead(); b.send(a, src); a.ask('nudge'); b.ask('nudge', peer=a.fp_); time.sleep(1.5); assert not a.on(b) and not b.on(a); dead()
    a.stop(); a.start(); time.sleep(1); dead(); assert not a.on(b), 'forgot it after a restart'
    for _ in range(5): a.ask('switch', on=True); a.ask('switch', on=False)
    time.sleep(.3); dead(); a.ask('switch', on=True); a.ask('switch', on=True)
    wait('back by itself', lambda: a.on(b) and b.on(a)); assert sockets(a) and not a.on(c) and a.peer(c)['line'] is False
    wait('the file that waited', lambda: any(x['name'] == 'late.bin' and x['ok'] for x in a.status()['past']))


@test
def every_choice_survives():
    """Everything that can be chosen, one after the other, then both programs are stopped, once politely and once not."""
    a, b = duo(); d = a.dir + '/elsewhere'; os.mkdir(d)
    # quickly one after the other: the last one counts on both sides
    for x, y in ((a, b), (b, a)):
        for m in ('hour', 'home', 'always', 'hour', 'always'): x.ask('keep', peer=y.fp_, mode=m)
        time.sleep(.5); assert x.peer(y)['keep'] == y.peer(x)['keep'] == 'always', (x.name, x.peer(y)['keep'], y.peer(x)['keep'])
        x.ask('keep', peer=y.fp_, mode='home'); time.sleep(.3); assert y.peer(x)['keep'] == 'home'
    a.ask('folder', peer=b.fp_, path=d); a.ask('keep', peer=b.fp_, mode='always'); a.ask('rename', peer=b.fp_, name='Trail phone', pic='phone'); a.ask('rename', name='Attic', pic='tower')
    for w in ('texts', 'notes'): a.ask(w, peer=b.fp_, on=True)
    for w in ('control', 'power'): a.ask('allow', peer=b.fp_, what=w, on=True)
    look = lambda: ({k: a.peer(b)[k] for k in ('folder', 'keep', 'name', 'pic', 'line', 'notes_on', 'texts_on', 'may_control', 'may_power')}, a.status()['me']['name'], b.peer(a)['keep'], b.peer(a)['line'], b.peer(a)['name'], b.status()['me']['name'])
    wait('names on both', lambda: b.peer(a)['name'] == 'Attic' and b.status()['me']['name'] == 'Trail phone'); before = look(); assert before[0]['folder'] == d and all(before[0].values()), before
    for end in ('stop', 'kill'):
        for x in (a, b): getattr(x, end)()
        for x in (a, b): x.start()
        wait('line', lambda: a.on(b) and b.on(a)); assert look() == before, (end, before, look())
    for w in ('texts', 'notes'): a.ask(w, peer=b.fp_, on=False)
    for w in ('control', 'power'): a.ask('allow', peer=b.fp_, what=w, on=False)
    b.ask('line', peer=a.fp_, on=False); wait('off', lambda: not a.on(b)); before = look(); assert not any(before[0][k] for k in ('texts_on', 'notes_on', 'may_control', 'may_power')) and before[3] is False
    for x in (a, b): x.kill()
    for x in (a, b): x.start()
    time.sleep(2); assert look() == before and not a.on(b), (before, look())


@test
def installed_over_the_old_one():
    """Linked and set up with the version people have; then the new programs on the same folders, first on one side, then on both."""
    if not os.path.exists(net.ROOT + '/out/old/pc/target/debug/pcinterlinkd'): return print('    skipped: first dev/old.sh')
    a, b = duo(old=True, desktop=True); d = a.dir + '/elsewhere'; os.mkdir(d); e = b.dir + '/phone-place'; os.mkdir(e); b.ask('folder', peer=a.fp_, path=e); n = 0; runs = lambda x: 'out/old' in open(f'/proc/{x.proc.pid}/cmdline').read()
    a.ask('folder', peer=b.fp_, path=d); a.ask('keep', peer=b.fp_, mode='always'); a.ask('rename', peer=b.fp_, name='Trail phone', pic='phone'); a.ask('rename', name='Attic', pic='tower')
    for w in ('texts', 'notes'): a.ask(w, peer=b.fp_, on=True)
    for w in ('control', 'power'): a.ask('allow', peer=b.fp_, what=w, on=True)
    look = lambda: ({k: a.peer(b)[k] for k in ('fp', 'folder', 'keep', 'name', 'pic', 'line', 'notes_on', 'texts_on', 'may_control', 'may_power')}, a.status()['me'], b.peer(a)['keep'], b.peer(a)['name'], b.peer(a)['fp'], json.load(open(b.dir + '/data/state.json'))['peers'][0]['folder'], b.status()['me'], len(a.status()['past']))
    wait('names on both', lambda: b.peer(a)['name'] == 'Attic' and b.status()['me']['name'] == 'Trail phone'); before = look()
    for pc_old, phone_old in ((False, True), (True, False), (False, False), (True, True), (False, False)):
        for x, o in ((a, pc_old), (b, phone_old)): x.stop(); x.old = o; x.start()
        how = f'PC {"old" if pc_old else "new"}, phone {"old" if phone_old else "new"}'
        wait('line, ' + how, lambda: a.on(b) and b.on(a)); assert look() == before, (how, before, look()); assert (runs(a), runs(b)) == (pc_old, phone_old), how
        for x, y in ((a, b), (b, a)):
            n += 1; src = make(x, f'over-{n}.bin', 200_000) ; x.send(y, src); wait('file, ' + how, lambda: any(p['name'] == f'over-{n}.bin' and p['ok'] for p in y.status()['past']))
        before = look()
        b.ask('say', peer=a.fp_, msg={'t': 'note', 'id': how, 'app': 'Post', 'title': 'x', 'text': how, 'answer': False}); wait('notification, ' + how, lambda: any(x['text'] == how for x in a.peer(b)['notes']))
        time.sleep(2.1)  # the old ones lose a second choice within a second
        a.ask('keep', peer=b.fp_, mode='home'); wait('choice, ' + how, lambda: b.peer(a)['keep'] == 'home'); time.sleep(2.1); a.ask('keep', peer=b.fp_, mode='always'); wait('back', lambda: b.peer(a)['keep'] == 'always')
        v = 20 + n; b.ask('say', peer=a.fp_, msg={'t': 'media', 'vol': v}); wait('volume, ' + how, lambda: [x[1] for x in a.told('vol')][-1:] == [f'0.{v}']); print('    good:', how, flush=True)


@test
def notes_end_with_the_line():
    """What was cleared on the phone while it was away must not stay here."""
    a, b = duo(); say = lambda **m: b.ask('say', peer=a.fp_, msg=m); n = lambda: [x['id'] for x in a.peer(b)['notes']]
    a.ask('notes', peer=b.fp_, on=True); say(t='note', id='1', app='Post', title='x', text='y', answer=False); say(t='note', id='2', app='Post', title='x', text='y', answer=False); wait('both', lambda: n() == ['2', '1'])
    b.stop(); wait('gone with it', lambda: n() == [], 5); b.start(); wait('line', lambda: a.on(b) and b.on(a)); say(t='note', id='2', app='Post', title='x', text='y', answer=False); wait('only what is there', lambda: n() == ['2'])


@test
def names_and_hours():
    a, b = duo()
    for d, o in ((a, b), (b, a)):
        d.ask('rename', peer=o.fp_, name='Named there ' + o.name, pic='laptop'); wait('both know', lambda: o.status()['me']['name'].startswith('Named there') and o.status()['me']['pic'] == 'laptop' and d.peer(o)['name'].startswith('Named there'))
        d.ask('rename', name='Own name', pic='tower'); wait('the other knows', lambda: o.peer(d)['name'] == 'Own name' and o.peer(d)['pic'] == 'tower')
        # while the other one is away
        o.stop(); wait('away', lambda: not d.on(o)); d.ask('rename', peer=o.fp_, name='Later ☂'); assert d.peer(o)['name'] == 'Later ☂'
        o.start(); wait('told afterwards', lambda: o.status()['me']['name'] == 'Later ☂' and d.peer(o)['name'] == 'Later ☂'); wait('line', lambda: d.on(o) and o.on(d))
        d.ask('keep', peer=o.fp_, mode='always'); wait('both', lambda: o.peer(d)['keep'] == 'always'); time.sleep(1.1)
        d.ask('keep', peer=o.fp_, mode='hour'); wait('both', lambda: o.peer(d)['keep'] == 'hour'); time.sleep(1.1)
    # the hour is over
    for d in (a, b): d.stop()
    f = a.dir + '/data/state.json'; s = json.load(open(f)); assert 3500 < s['peers'][0]['until'] - time.time() <= 3600; s['peers'][0]['until'] = int(time.time()) + 4; json.dump(s, open(f, 'w'))
    for d in (a, b): d.start()
    wait('line', lambda: a.on(b) and b.on(a)); wait('off after the hour', lambda: not a.on(b) and not b.on(a) and b.peer(a)['why'] == 'off_there', 9); time.sleep(1.5); assert not a.on(b)
    a.ask('line', peer=b.fp_, on=True); wait('another hour', lambda: a.on(b) and b.on(a))
    # the hour ran out while one was turned off: it stays over, not even a moment of a line
    for d, o in ((a, b), (b, a)):
        d.stop(); f = d.dir + '/data/state.json'; s = json.load(open(f)); s['peers'][0]['until'] = int(time.time()) - 1; json.dump(s, open(f, 'w')); d.start()
        end = time.time() + 3
        while time.time() < end: assert not d.on(o) and not d.peer(o)['line'], d.name + ' came back although the hour was over'
        d.ask('line', peer=o.fp_, on=True); o.ask('line', peer=d.fp_, on=True); wait('turned on by hand', lambda: d.on(o) and o.on(d))


@test
def notes_battery_copied_text():
    a, b = duo(); e = a.watch()
    def next_(ev):
        while True:
            x = json.loads(e.readline())
            if x.get('ev') == ev: return x
    say = lambda **m: b.ask('say', peer=a.fp_, msg=m)
    say(t='note', id='1', app='Chat', title='Mira', text='hidden'); say(t='battery', pct=82, charging=True); assert next_('battery')['pct'] == 82
    assert not a.status()['peers'][0]['notes'], 'shown although switched off'
    a.ask('notes', peer=b.fp_, on=True)
    say(t='note', id='1', app='Chat', title='Mira', text='The tickets!', answer=True); assert next_('note')['note']['title'] == 'Mira'
    for i in range(100): say(t='note', id=f'n{i}', app='x' * 1000, title='t', text='y' * 9000)
    wait('bounded', lambda: a.status()['peers'][0]['notes'][0]['id'] == 'n99'); n = a.status()['peers'][0]['notes']; assert len(n) == 60 and len(n[0]['text']) == 4000 and len(n[0]['app']) == 80
    assert 'yyyy' not in open(a.dir + '/data/state.json').read(), 'a notification was written to the disk'
    say(t='note_gone', id='n99'); wait('gone', lambda: a.status()['peers'][0]['notes'][0]['id'] == 'n98')
    say(t='clip', text='copied ☂'); assert next_('clip')['text'] == 'copied ☂'
    say(t='ring', on=True); assert next_('ring')['on'] is True
    say(t='battery', pct=900); say(t='battery', pct='x'); say(t='rename', name=7); say(t='keep', mode='evil', at=10**12); say(t='clip', text=['x']); say(t='hello'); time.sleep(.3); assert a.on(b) and a.peer(b)['battery'] == {'pct': 82, 'charging': True}
    a.ask('notes', peer=b.fp_, on=False); assert not a.peer(b)['notes']


@test
def text_messages():
    """Only while wanted and connected, never on the disk, and bounded."""
    a, b = duo(); e = a.watch(); say = lambda **m: b.ask('say', peer=a.fp_, msg=m); X = 'secret-ladder-words'
    def next_(ev):
        while True:
            x = json.loads(e.readline())
            if x.get('ev') == ev: return x
    row = lambda i: {'id': str(i), 'who': 'Ines', 'at': 1000 + i, 'last': X, 'me': False, 'new': True, 'answer': True}
    say(t='texts', state='ready', list=[row(1)]); say(t='talk', id='1', list=[{'id': '9', 'text': X}]); say(t='battery', pct=5); next_('battery'); assert a.peer(b)['texts'] is None, 'taken although switched off'
    a.ask('texts', peer=b.fp_, on=True); say(t='texts', state='ready', list=[row(i) for i in range(500)]); next_('texts'); assert len(a.peer(b)['texts']['list']) == 60
    say(t='talk', id='1', more=True, list=[{'id': '9', 'at': 5, 'text': X + 'y' * 9000, 'me': True, 'state': 'failed'}] + [{'id': '9', 'text': 'z'}] * 200); m = next_('talk'); assert len(m['list']) == 60 and len(m['list'][0]['text']) == 4000 and m['more'] and m['list'][0]['state'] == 'failed'
    say(t='text_sent', ref='r', state='sent'); assert next_('text_sent')['ref'] == 'r'
    for bad in ({'list': 7}, {'list': [7, None, {'at': -1, 'who': ['x']}]}, {'state': 'EVIL!'}, {}): say(t='texts', **bad); next_('texts')
    say(t='talk', list='x'); next_('talk'); say(t='texts', state='ready', list=[row(1)]); next_('texts')
    for f in filter(os.path.isfile, files(a.dir)): assert X.encode() not in open(f, 'rb').read(), f'a text message was written into {f}'
    b.stop(); wait('gone with the phone', lambda: a.peer(b)['texts'] is None); b.start(); wait('line', lambda: a.on(b) and b.on(a)); assert a.peer(b)['texts_on']
    say(t='texts', state='ready', list=[row(1)]); wait('there again', lambda: a.peer(b)['texts']); a.ask('texts', peer=b.fp_, on=False); assert a.peer(b)['texts'] is None


# ------------------------------------------------------------------ the remote, against a pretend desktop

def remote():
    a = Device('Workbench', '10.9.0.1', desktop=True); b = Device('Pocket', '10.9.0.2', 'phone', java=PHONE)
    assert pair(a, b)[0]['step'] == 'done'; wait('line', lambda: a.on(b) and b.on(a)); e = b.watch()
    def hear(t, **w):
        while True:
            x = json.loads(e.readline())
            if x.get('ev') == 'msg' and x['msg']['t'] == t and all(x['msg'].get(k) == v for k, v in w.items()): return x['msg']
    return a, b, (lambda **m: b.ask('say', peer=a.fp_, msg=m)), hear


@test
def power():
    a, b, say, hear = remote(); real = ('PowerOff', 'Reboot', 'Suspend', 'Lock')
    done = lambda: [x[0] for x in a.told() if x[0] in real]
    for w in ('off', 'lock', 'sleep', 'restart'): say(t='power', do=w); assert hear('power_is', do=w)['why'] == 'off_here'
    a.ask('allow', peer=b.fp_, what='control', on=True); say(t='power', do='off'); assert hear('power_is')['why'] == 'off_here', 'the other switch counted'
    a.ask('allow', peer=b.fp_, what='power', on=True)
    for w in ('format', '', 'PowerOff', '$(reboot)', None): say(t='power', do=w)
    say(t='power', do='lock'); hear('power_is', do='lock', state='done'); assert done() == ['Lock']
    # five seconds, and the undo of either side
    for undo in (lambda: say(t='power_undo'), lambda: a.ask('power_undo'), lambda: a.ask('allow', peer=b.fp_, what='power', on=False)):
        say(t='power', do='off'); assert hear('power_is', state='counting')['left'] == 5; say(t='power', do='restart'); time.sleep(3.5); assert a.status()['remote']['power']['do'] == 'off'
        undo(); hear('power_is', state='undone'); time.sleep(2.5); assert done() == ['Lock'], done(); assert a.status()['remote']['power'] is None
    a.ask('allow', peer=b.fp_, what='power', on=True)
    # the phone goes away: nobody could undo it, so it does not happen
    say(t='power', do='off'); hear('power_is', state='counting'); b.cable(False); wait('undone', lambda: a.status()['remote']['power'] is None, 8); time.sleep(4); assert done() == ['Lock']
    b.cable(True); wait('back', lambda: a.on(b) and b.on(a))
    for w, n in (('sleep', 'Suspend'), ('restart', 'Reboot'), ('off', 'PowerOff')):
        t = time.time(); say(t='power', do=w); hear('power_is', do=w, state='counting'); hear('power_is', do=w, state='done'); assert 4.9 < time.time() - t < 6; wait(n, lambda: done()[-1] == n); assert a.told(n)[-1][1] is False, 'would ask for a password'
    n = len(done())
    for can, why in (('na', 'cannot'), ('no', 'forbidden'), ('challenge', 'forbidden')): a.set('can.json', {'CanPowerOff': can}); say(t='power', do='off'); assert hear('power_is', state='failed')['why'] == why
    a.set('can.json', {'fail': 'org.freedesktop.login1.BlockedByInhibitorLock'}); say(t='power', do='off'); assert hear('power_is', state='failed')['why'] == 'busy'
    a.set('can.json', {}); a.desk.kill(); a.desk.wait(); os.remove(a.dir + '/desk/bus'); say(t='power', do='off'); assert hear('power_is', state='failed')['why'] == 'failed'
    assert len(done()) == n; a.stop(); a.start(); assert a.peer(b)['may_power'] and a.peer(b)['may_control'], 'forgot the switch'


@test
def media():
    a, b, say, hear = remote()
    say(t='media', do='next'); assert hear('remote_is')['state'] == 'off'; assert not a.told('Next')
    a.ask('allow', peer=b.fp_, what='control', on=True); say(t='media_look', on=True); m = hear('media_is'); p = m['players']
    assert [x['app'] for x in p] == ['Music', 'Videos'] and p[0]['title'] == 'Slow River' and p[0]['artist'] == 'The Harbour Lights' and m['vol'] == 60 and m['vol_of'] == 'pc', m
    say(t='media', do='next'); assert hear('media_is')['players'][0]['title'] == 'Paper Boats'
    say(t='media', do='toggle'); assert hear('media_is')['players'][0]['state'] == 'paused'
    say(t='media', do='play', id=p[1]['id']); assert hear('media_is')['players'][0]['app'] == 'Videos'
    say(t='media', do='prev', id=p[0]['id']); wait('back', lambda: a.told('Previous'))
    say(t='media', vol=35); assert hear('media_is', vol=35); say(t='media', vol=900); assert hear('media_is', vol=100)
    for v in range(60, 0, -1): say(t='media', vol=v)  # the volume keys held down: the last one counts
    wait('the last one', lambda: a.told('vol')[-1][1] == '0.01'); time.sleep(.6); assert a.told('vol')[-1][1] == '0.01' and len(a.told('vol')) < 62; n = len(a.told())
    for bad in ({'do': 'Quit'}, {'vol': -5}, {'vol': '1; reboot'}, {'do': 7}): say(t='media', **bad)
    time.sleep(.5); assert len(a.told()) == n, a.told()[n:]


@test
def brightness():
    a, b, say, hear = remote(); now = lambda: int(open(a.dir + '/desk/light').read().split()[0]); sets = lambda: [x[1] for x in a.told('ddc')]
    say(t='light', set=30); assert hear('remote_is')['state'] == 'off'; assert not sets() and now() == 80, 'without the switch'
    a.ask('allow', peer=b.fp_, what='control', on=True)
    say(t='light'); assert {k: v for k, v in hear('light_is').items() if k != 't'} == {'state': 'ready', 'pct': 80, 'night': 'dim', 'why': ''}; assert not sets(), 'looking changed it'
    say(t='light', set=55); hear('light_is', pct=55); assert sets() == ['setvcp 10 55']
    # never dark, never more than all, and only numbers
    say(t='light', set=0); hear('light_is', pct=5); say(t='light', set=4000); hear('light_is', pct=100); n = len(sets())
    for bad in ({'set': -5}, {'set': '30'}, {'set': '1; reboot'}, {'set': 7.5}, {'set': True}, {'set': [30]}, {'do': 'x12'}, {'do': 3}): say(t='light', **bad)
    time.sleep(1.2); assert len(sets()) == n and now() == 100, sets()[n:]
    # a finger on the slider: one at a time, at most two a second, and the last one counts
    t = time.time()
    for v in range(100, 39, -1): say(t='light', set=v); time.sleep(.03)
    hear('light_is', pct=40); took = time.time() - t; x = [w[2] for w in a.told('ddc')[n:]]
    assert now() == 40 and 2 <= len(x) <= took * 2 + 2 and all(q - p > .4 for p, q in zip(x, x[1:])), x
    assert not a.told('two at once') and not a.told('other ddc')
    # dim and back, from either side; the old value survives a restart
    a.ask('light', set=70); hear('light_is', pct=70); say(t='light', do='dim'); assert hear('light_is', pct=10)['night'] == 'back'
    say(t='light', do='dim'); time.sleep(.8); a.stop(); a.start(); wait('line', lambda: a.on(b) and b.on(a)); a.ask('light', to='back'); wait('back', lambda: now() == 70)
    wait('told', lambda: a.status()['remote']['light'] == {'state': 'ready', 'pct': 70, 'night': 'dim', 'why': ''})
    say(t='light', do='dim'); hear('light_is', pct=10); say(t='light', set=60); hear('light_is', pct=60); say(t='light', do='back'); time.sleep(1); assert now() == 60, 'went back after a change by hand'
    # the switch goes off: no more changes, and nothing more is told
    a.ask('allow', peer=b.fp_, what='control', on=False); say(t='light', set=20); hear('remote_is', state='off'); assert now() == 60; a.ask('allow', peer=b.fp_, what='control', on=True)
    # why not, in every case; dim is not forgotten by a failure
    say(t='light', do='dim'); hear('light_is', pct=10)
    for text, why in (('Display not found', 'no_monitor'), ('Error opening /dev/i2c-4: Permission denied', 'no_access')):
        open(a.dir + '/desk/light.no', 'w').write(text); say(t='light', do='back'); m = hear('light_is', state='missing'); assert m['why'] == why and m['pct'] is None, m
    os.remove(a.dir + '/desk/light.no'); say(t='light', do='back'); hear('light_is', pct=60)
    os.chmod(a.dir + '/desk/bin/ddcutil', 0o644); say(t='light'); w = hear('light_is', state='missing')['why']; assert w in ('no_tool', 'no_monitor'), w
    # a built-in screen goes first, through logind, and ddcutil is left alone
    if os.path.isdir('/sys/class/backlight'):
        d = '/sys/class/backlight/lamp0'; os.mkdir(d); open(d + '/max_brightness', 'w').write('4000\n'); open(d + '/brightness', 'w').write('2000\n'); n = len(sets())
        say(t='light'); hear('light_is', pct=50); say(t='light', set=0); hear('light_is', pct=5); assert a.told('SetBrightness') == [['SetBrightness', 'backlight', 'lamp0', 200]] and len(sets()) == n
        shutil.rmtree(d)


@test
def pointer_and_keys():
    a, b, say, hear = remote(); N = lambda k: [x[2:] for x in a.told(k)]
    say(t='move', x=5, y=5); assert hear('remote_is')['state'] == 'off'; assert not a.told()
    a.set('portal', 1); a.ask('allow', peer=b.fp_, what='control', on=True); wait('no', lambda: a.status()['remote']['portal'] == 'denied')
    say(t='move', x=5, y=5); assert hear('remote_is', state='denied'); assert len(a.told('Start')) == 1, 'asked again after a no'
    a.set('portal', 0); a.ask('allow', peer=b.fp_, what='control', on=False); a.ask('allow', peer=b.fp_, what='control', on=True); wait('yes', lambda: a.status()['remote']['portal'] == 'ready')
    assert a.told('SelectDevices')[-1][1]['types'] == 3 and a.told('SelectDevices')[-1][1]['persist_mode'] == 2
    for _ in range(300): say(t='move', x=1, y=-.5)
    wait('all the way', lambda: abs(sum(m[0] for m in N('NotifyPointerMotion')) - 300) < .01 and abs(sum(m[1] for m in N('NotifyPointerMotion')) + 150) < .01)
    say(t='click'); say(t='click', b='right'); wait('clicks', lambda: N('NotifyPointerButton') == [[0x110, 1], [0x110, 0], [0x111, 1], [0x111, 0]])
    say(t='scroll', x=0, y=20, end=True); wait('scroll', lambda: a.told('NotifyPointerAxis') == [['NotifyPointerAxis', {'finish': True}, 0, 20]])
    say(t='type', text='aé€\b\n\x07'); wait('letters', lambda: [k[0] for k in N('NotifyKeyboardKeysym') if k[1]] == [0x61, 0xe9, 0x10020ac, 0xff08, 0xff0d]); n = len(N('NotifyKeyboardKeysym'))
    say(t='key', k='l', **{'with': ['Ctrl', 'Super', 'evil']}); wait('keys', lambda: N('NotifyKeyboardKeysym')[n:] == [[0xffe3, 1], [0xffeb, 1], [0x6c, 1], [0x6c, 0], [0xffeb, 0], [0xffe3, 0]])
    for bad in ({'t': 'key', 'k': 'rm -rf'}, {'t': 'key'}, {'t': 'type', 'text': 7}, {'t': 'move', 'x': 'a'}, {'t': 'move', 'x': 1e300}): say(**bad)
    # a button held while the phone vanishes is let go
    say(t='press', on=True); wait('down', lambda: N('NotifyPointerButton')[-1] == [0x110, 1]); b.kill(); wait('up', lambda: N('NotifyPointerButton')[-1] == [0x110, 0], 8); b.start(); wait('line', lambda: a.on(b) and b.on(a))
    # again without a new question: the token is handed back; also after a restart and after the desktop ended it
    say(t='click'); wait('again', lambda: N('NotifyPointerButton')[-2:] == [[0x110, 1], [0x110, 0]] and a.status()['remote']['portal'] == 'ready'); assert a.told('SelectDevices')[-1][1]['restore_token'].startswith('token-')
    c = len(a.told('NotifyPointerButton')); open(a.dir + '/desk/lock', 'w').close(); wait('ended', lambda: a.status()['remote']['portal'] == ''); say(t='click'); wait('works again', lambda: len(a.told('NotifyPointerButton')) == c + 2)
    a.stop(); a.start(); wait('line', lambda: a.on(b) and b.on(a)); say(t='click'); wait('after a restart', lambda: len(a.told('NotifyPointerButton')) == c + 4); assert 'restore_token' in a.told('SelectDevices')[-1][1]
    a.ask('allow', peer=b.fp_, what='control', on=False); wait('let go', lambda: a.status()['remote']['portal'] == ''); say(t='click'); time.sleep(.4); assert len(a.told('NotifyPointerButton')) == c + 4


# ------------------------------------------------------------------ a known device that lies

@test
def versions():
    """A program from the future calls, or one without a number: the line stays, and both speak version 1."""
    for host, java in ((Device('Today', '10.9.0.1', java=False), False), *([(Device('Phone', '10.9.0.4', java=True), True)] if PHONE else [])):
        e = Device('Tomorrow', f'10.9.0.{20 + java}'); assert pair(host, e)[0]['step'] == 'done'; wait('line', lambda: host.on(e)); e.kill(); wait('gone', lambda: not host.on(e))
        for v in ({'v': 2}, {'v': 999_999, 'later': {'x': [1]}}, {'v': 2**70}, {'v': 0}, {'v': -3}, {'v': '2'}, {'v': None}, {'later': 1}):
            r = Raw(host, e); h = r.session('Tomorrow', **v); assert h and h['v'] == 1, v
            if host.fp_ > hashlib.sha256(open(e.dir + '/data/cert.der', 'rb').read()).hexdigest(): r.msg(t='welcome')
            else: assert r.get('welcome'), v
            r.msg(t='from_the_future', x=1); r.msg(t='ping', n=5); assert r.get('pong')['n'] == 5, v
            if not java: assert host.peer(e)['v'] == 1, v
            r.msg(t='hello', v=3, name='Tomorrow', kind='phone', pic='', port=1); r.msg(t='ping', n=6); assert r.get('pong')['n'] == 6; r.s.close()


@test
def evil_partner():
    """Somebody has the phone's key. It may send files, and nothing more."""
    for host, java in ((Device('Victim', '10.9.0.1', java=False), False), *([(Device('Phone', '10.9.0.4', java=True), True)] if PHONE else [])):
        e = Device('Evil', f'10.9.0.{20 + java}'); assert pair(host, e)[0]['step'] == 'done'; wait('line', lambda: host.on(e)); e.kill()
        wait('gone', lambda: not host.on(e)); outside = [f for f in files('/mnt') if not f.startswith(host.down)]
        def line():
            r = Raw(host, e); assert r.session(), 'no hello'
            if host.fp_ > hashlib.sha256(open(e.dir + '/data/cert.der', 'rb').read()).hexdigest(): r.msg(t='welcome')
            else: assert r.get('welcome')
            return r
        id = lambda: os.urandom(16).hex()
        # names that want out
        for n in ('../../evil', '/mnt/evil', '..', 'a/../../evil', '.bashrc', '\0', '', 'x' * 100_000):
            r = line(); i = id(); r.msg(t='offer', id=i, name=n, size=2); m = r.get('accept'); assert m['from'] == 0
            r.piece(i, 0, b'hi'); r.msg(t='end', id=i, sha=hashlib.sha256(b'hi').hexdigest()); d = r.get('done'); assert d, n
            assert '/' not in d['name'] and not d['name'].startswith('.'), d
        # ids that want to be paths, sizes that make no sense
        for o in ({'id': '../../../../../../../../evil', 'size': 1}, {'id': id(), 'size': -1}, {'id': id(), 'size': 'x'}, {'id': id(), 'size': 1.5}, {'size': 1}, {'id': 7, 'size': 7}):
            r = line(); r.msg(t='offer', name='x', **o); assert r.get('accept', 'fail') is None, o
        r = line(); i = id(); r.msg(t='offer', id=i, name='huge', size=2**60); assert r.get('fail')['why'] == 'bad'
        r = line(); i = id(); r.msg(t='offer', id=i, name='huge', size=2**41); assert r.get('fail')['why'] == 'space'
        # more than promised, a hole, backwards, wrong sum, end too early
        for go in (lambda r, i: r.piece(i, 0, b'x' * 11), lambda r, i: r.piece(i, 5, b'x'), lambda r, i: (r.piece(i, 0, b'xx'), r.piece(i, 0, b'xx')), lambda r, i: r.piece(i, 2**64 - 1, b'x')):
            r = line(); i = id(); r.msg(t='offer', id=i, name='x', size=10); r.get('accept'); go(r, i); assert r.get('fail')['why'] == 'bad'
        for data in (b'x' * 10, b'x' * 3):
            r = line(); i = id(); r.msg(t='offer', id=i, name='x', size=10); r.get('accept'); r.piece(i, 0, data); r.msg(t='end', id=i, sha='00' * 32); assert r.get('fail')['why'] == 'checksum'
        # does not wait for "ack"
        r = line(); i = id(); r.msg(t='offer', id=i, name='x', size=10**9); r.get('accept')
        try:
            for k in range(2000): r.piece(i, k * 65536, b'x' * 65536)
        except OSError: pass
        m = r.get('fail', 'bye'); assert m is None or m['why'] == 'bad', m
        # too many at once, too long, nonsense
        r = line()
        for _ in range(12): r.msg(t='offer', id=id(), name='x', size=10)
        got = [r.get('accept', 'fail')['t'] for _ in range(12)]; assert got.count('accept') <= 4, got
        for kind, body in ((1, b'{"t":"x","v":"' + b'x' * 300_000 + b'"}'), (9, b'x'), (1, b'[]'), (1, b'{'), (1, b'\xff\xff'), (2, b'x'), (1, b'[' * 200_000)):
            r = line()
            try: r.raw(kind, body)
            except OSError: pass
            assert r.get('pong') is None, (kind, body[:9])
        r = line(); r.msg(t='from_the_future', x=[1]); r.msg(t='ping', n=5); assert r.get('pong')['n'] == 5
        # a hundred thousand questions
        for _ in range(3000): r.msg(t='ping', n=1)
        assert host.memory() < (400 if java else 80), host.memory()
        r.s.close(); host.ask('status')
        left = [f for f in files('/mnt') if not f.startswith(host.down) and f not in outside and not re.search(r'/data/|/log|raw.pem', f)]
        assert not left, f'wrote outside: {left}'


@test
def the_phone_app():
    """A newer app for a phone: to one that closes when it comes this way, as a usual file; never out of an old list."""
    a, b = duo(); ap = a.dir + '/next.apk'; open(ap, 'wb').write(os.urandom(300_000)); new = '9.0.0'; past = lambda d: json.load(open(d.dir + '/data/state.json'))['past']
    def hello(v):
        b.ask('say', peer=a.fp_, msg={'t': 'hello', 'v': 1, 'name': 'Pocket', 'kind': 'phone', 'pic': 'phone', 'port': b.port, 'app': {'version': v, 'own': True}})
        wait('the PC knows', lambda: (a.peer(b)['app'] or {}).get('version') == v)
    assert a.ask('phone_app', path=ap, version=new)
    asked = lambda: a.ask('app_send', peer=b.fp_)['id']
    for v in ('0.2.0', '0.2.3'):
        hello(v); a.rules('drop'); id = asked(); assert a.out(id)['app'] is False; a.rules(''); p = arrived(a, b, id, ap); assert os.path.basename(p).startswith(f'PC-Interlink-{new}'), p
    # one that can take it, but has no room: a sentence, it waits, and nobody asks again by itself
    small = b.dir + '/small'; os.mkdir(small); sh(f'mount -t tmpfs -o size=200k t {small}'); b.ask('folder', peer=a.fp_, path=small)
    hello('0.2.4'); id = asked(); wait('no room', lambda: (a.out(id) or {}).get('problem') == 'space'); time.sleep(1)
    assert a.out(id)['app'] and a.out(id)['problem'] == 'space' and not files(small)
    old, id = id, asked(); wait('once more, in its place', lambda: a.out(old) is None and (a.out(id) or {}).get('problem') == 'space'); assert len(a.status()['outs']) == 1
    # any other failure: it leaves the list, and the window can say so
    a.ask('cancel', id=id); gone = b.dir + '/gone'; os.mkdir(gone); b.ask('folder', peer=a.fp_, path=gone); os.rmdir(gone)
    id = asked(); wait('it leaves the list', lambda: a.out(id) is None and a.past(id)); assert not a.past(id)['ok'] and a.peer(b)['app_state'] == {'version': new, 'state': 'failed'}, a.peer(b)
    b.ask('folder', peer=a.fp_, path=b.down); id = asked(); arrived(a, b, id, ap)
    # it came back and says nothing of itself: not offered
    b.kill(); wait('away', lambda: not a.on(b)); id = asked(); assert a.out(id)['app']; b.start(); wait('back', lambda: a.on(b)); wait('gone from the list', lambda: a.out(id) is None); assert not a.past(id)['ok']
    # a list written by 0.2.3, with the app still in it: for this phone, and for an older entry that is off for good
    b.kill(); a.kill(); f = a.dir + '/data/state.json'; s = json.load(open(f))
    s['outs'] = [dict(id='ab' * 16, peer=b.fp_, path=ap, name=f'PC-Interlink-{new}.apk', size=300_000, mtime=os.stat(ap).st_mtime_ns, tries=0, problem=None, app=True)]; dead = 'cd' * 32
    s['peers'].append({**next(p for p in s['peers'] if p['fp'] == b.fp_), 'fp': dead, 'name': 'Pocket before', 'line': False}); s['outs'] += [{**s['outs'][0], 'id': 'cd' * 16, 'peer': dead}, {**s['outs'][0], 'id': 'ef' * 16, 'peer': dead, 'app': False, 'name': 'usual.bin'}]; json.dump(s, open(f, 'w'))
    n = len(past(b)); a.start(); assert [o['name'] for o in a.status()['outs']] == ['usual.bin'] and any(p['fp'] == dead and p['state'] == 'off' for p in a.status()['peers']); b.start(); wait('both again', lambda: a.on(b)); time.sleep(1); assert len(past(b)) == n


if __name__ == '__main__':
    bad = []
    for t in TESTS:
        if ONLY and not any(o in t.__name__ for o in ONLY): continue
        t0 = time.time(); first = Device.count
        try: t(); print(f'PASS {t.__name__} ({time.time() - t0:.0f} s)', flush=True)
        except BaseException as e:
            bad.append(t.__name__); print(f'FAIL {t.__name__} ({time.time() - t0:.0f} s)'); traceback.print_exc(limit=-3, file=sys.stdout)
            for d in Device.all:
                print(f'  --- {d.name}:', open(d.dir + '/log').read()[-800:], {k: v for k, v in (d.ask('status') if d.proc.poll() is None else {}).items() if k != 'past'})
            if isinstance(e, KeyboardInterrupt): break
        for d in list(Device.all): d.end()
        _s.clear()
    print('all good' if not bad else f'{len(bad)} failed: {bad}'); sys.exit(bool(bad))
