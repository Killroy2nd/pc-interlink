# SPDX-License-Identifier: GPL-3.0-or-later
"""A little private network for the tests: devices that are programs of their own, each with
its own address, joined by a switch. Lives in its own namespaces, so nothing of the real PC's
network, firewall or disks is touched. Needs no root."""
import glob, json, os, shutil, signal, socket, struct, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PC_BIN = os.path.join(ROOT, 'pc/target/debug/pcinterlinkd')
FAST = ['--idle-ms', '400', '--answer-ms', '500', '--probe-ms', '300', '--back-ms', '60', '--back-max-ms', '500']


def sh(cmd, ns=None, ok=False, inp=None):
    c = (['nsenter', '-t', str(ns), '-n'] if ns else []) + (cmd if isinstance(cmd, list) else cmd.split())
    r = subprocess.run(c, capture_output=True, text=True, input=inp)
    if r.returncode and not ok:
        raise RuntimeError(f'{cmd}: {r.stderr}')
    return r.stdout


def queue(ifname, mb, held):
    """A slow line with a waiting queue, like a real router: what does not fit yet is kept (up to
    `held` bytes) and comes late. Spoken to the kernel directly, as the tool `tc` may be missing."""
    attr = lambda k, d: struct.pack('HH', 4 + len(d), k) + d + b'\0' * (-len(d) % 4)
    rate = int(mb * 1e6)
    spec = struct.pack('BBHhHI', 0, 1, 0, 0, 0, rate)
    opts = attr(1, spec + struct.pack('BBHhHI', 0, 0, 0, 0, 0, 0) + struct.pack('III', held, 0, 0)) + attr(6, struct.pack('I', 5000))
    body = struct.pack('BxxxiIII', 0, socket.if_nametoindex(ifname), 0x10000, 0xFFFFFFFF, 0) + attr(1, b'tbf\0') + attr(2, opts)
    s = socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 0)
    def go(kind, flags, body):
        s.send(struct.pack('IHHII', 16 + len(body), kind, flags, 1, 0) + body)
        return struct.unpack('i', s.recv(4096)[16:20])[0]
    go(37, 5, body[:20])  # the old one away, if any
    if mb:
        e = go(36, 0x405, body)
        if e: raise OSError(-e, 'queue: ' + os.strerror(-e))


class Inside:
    """This thread is in that device's network for a while."""
    def __init__(self, d): self.d = d
    def __enter__(self):
        self.old = os.open('/proc/self/ns/net', os.O_RDONLY)
        f = os.open(f'/proc/{self.d.ns}/ns/net', os.O_RDONLY); os.setns(f); os.close(f)
    def __exit__(self, *_): os.setns(self.old); os.close(self.old)


def enter():
    """Starts this very program again inside fresh namespaces."""
    if os.environ.get('PCC_INSIDE') != '1':
        os.environ['PCC_INSIDE'] = '1'
        os.execvp('unshare', ['unshare', '-Urnmpf', '--mount-proc', '--kill-child', sys.executable] + sys.argv)
    sh('ip link set lo up'); sh('mount -t tmpfs -o size=900m t /mnt')
    # The real PC's message buses and system programs are out of reach in here: a test that says
    # "turn off" can only ever reach a stand-in.
    for d in ('/run/dbus', '/run/systemd', '/run/user'):
        if os.path.isdir(d): sh(f'mount -t tmpfs t {d}')
    for k in list(os.environ):
        if 'DBUS' in k or k in ('XDG_RUNTIME_DIR', 'WAYLAND_DISPLAY', 'DISPLAY'): del os.environ[k]
    os.environ['DBUS_SYSTEM_BUS_ADDRESS'] = os.environ['DBUS_SESSION_BUS_ADDRESS'] = 'unix:path=/mnt/no-bus'
    for s in ('/run/dbus/system_bus_socket', '/var/run/dbus/system_bus_socket', '/run/systemd/private', f'/run/user/{os.environ.get("SUDO_UID", 1000)}/bus'):
        assert not os.path.exists(s), s + ' of the real PC can be reached'
    # the same for the brightness: no lamp and no ddcutil of the real PC, whatever a test asks for
    if os.path.isdir('/sys/class/backlight'): sh('mount -t tmpfs t /sys/class/backlight')
    open('/mnt/none', 'w').write('#!/bin/sh\necho "Display not found"; exit 1\n'); os.chmod('/mnt/none', 0o755)
    for d in {os.path.realpath(p) for p in os.environ['PATH'].split(':') + ['/usr/bin', '/usr/local/bin', '/bin']}:
        if os.path.exists(f := d + '/ddcutil'): sh(f'mount --bind /mnt/none {f}'); assert open(f).read() == open('/mnt/none').read(), f
    sh('ip link add br0 type bridge'); sh('ip link set br0 up')


class Device:
    """One device with the program running on it."""
    count = 0
    all = []

    def __init__(self, name, ip, kind='pc', port=47110, args=FAST, java=False, mdns=False, desktop=False, old=False):
        self.old = old  # the programs of an earlier version, see dev/old.sh
        Device.count += 1; Device.all.append(self)
        self.n, self.name, self.ip, self.kind, self.port, self.args, self.java, self.mdns = Device.count, name, ip, kind, port, args, java, mdns
        self.dir = f'/mnt/d{self.n}'
        self.down = self.dir + '/Downloads'
        os.makedirs(self.down)
        self.sock = self.dir + '/s'
        self.holder = subprocess.Popen(['unshare', '-n', 'sleep', 'infinity'])
        self.ns = self.holder.pid
        while os.readlink(f'/proc/{self.ns}/ns/net') == os.readlink('/proc/self/ns/net'):
            time.sleep(.01)
        sh(['ip', 'link', 'add', f'v{self.n}', 'type', 'veth', 'peer', 'name', 'eth0', 'netns', str(self.ns)])
        sh(f'ip link set v{self.n} master br0 up')
        sh('ip link set lo up', self.ns)
        self.proc = None
        self.env = {}; self.desk = None
        if desktop: self.desktop()
        self.address(ip)
        self.start()

    # ---- a pretend desktop: see desktop.py ----
    def desktop(self):
        d = self.dir + '/desk'; b = f'unix:path={d}/bus'
        self.desk = subprocess.Popen([sys.executable, os.path.join(ROOT, 'tests/desktop.py'), d])
        while not os.path.exists(d + '/ready'):
            assert self.desk.poll() is None, 'the pretend desktop ended'
            time.sleep(.02)
        self.env = {'DBUS_SYSTEM_BUS_ADDRESS': b, 'DBUS_SESSION_BUS_ADDRESS': b, 'PATH': d + '/bin:' + os.environ['PATH']}
    def told(self, name=None):
        return [x for x in map(json.loads, open(self.dir + '/desk/told')) if name in (None, x[0], x[1] if len(x) > 1 else None)]
    def set(self, f, v): json.dump(v, open(f'{self.dir}/desk/{f}', 'w'))

    # ---- the program ----
    def start(self):
        old = ROOT + '/out/old' if self.old else None; cmd = [old + '/pc/target/debug/pcinterlinkd' if old else PC_BIN]
        if self.java:
            cmd = [os.environ['JAVA'], '-Xmx200m', '-XX:+UseSerialGC', '-XX:TieredStopAtLevel=1', '-cp', ':'.join(glob.glob(old + '/phone/tool/build/install/tool/lib/*.jar') + [x for x in os.environ['PHONE_CP'].split(':') if 'conscrypt' in x]) if old else os.environ['PHONE_CP'], 'io.github.killroy2nd.pcinterlink.tool.MainKt']
        cmd += ['--dir', self.dir + '/data', '--downloads', self.down, '--socket', self.sock, '--name', self.name, '--kind', self.kind, '--port', str(self.port)] + self.args
        if not self.mdns:
            cmd.append('--no-mdns')
        self.log = open(self.dir + '/log', 'a')
        self.proc = subprocess.Popen(['nsenter', '-t', str(self.ns), '-n'] + cmd, stdout=self.log, stderr=self.log, env={**os.environ, 'HOME': self.dir, **self.env})
        for _ in range(1000):
            try:
                self.status(); break
            except OSError:
                if self.proc.poll() is not None:
                    raise RuntimeError('did not start: ' + open(self.dir + '/log').read()[-2000:])
                time.sleep(.02)
        else:
            raise RuntimeError('does not answer')

    def kill(self):
        self.proc.kill(); self.proc.wait()

    def stop(self):
        self.proc.terminate()
        return self.proc.wait(10)

    def end(self):
        if self.desk: self.desk.kill(); self.desk.wait()
        self.proc.kill(); self.proc.wait(); self.holder.kill(); self.holder.wait()
        sh(f'ip link del v{self.n}', ok=True); Device.all.remove(self)
        for m in reversed([l.split()[1] for l in open('/proc/mounts')]):
            if m.startswith(self.dir + '/'): sh(f'umount -l {m}', ok=True)
        shutil.rmtree(self.dir, ignore_errors=True)

    def freeze(self, on):
        self.proc.send_signal(signal.SIGSTOP if on else signal.SIGCONT)

    def memory(self):
        return int(next(l for l in open(f'/proc/{self.proc.pid}/status') if l.startswith('VmRSS')).split()[1]) // 1024

    def ask(self, do, **k):
        c = socket.socket(socket.AF_UNIX); c.settimeout(20)
        c.connect(self.sock)
        with c, c.makefile('rw') as f:
            f.write(json.dumps({'do': do, **k}) + '\n'); f.flush()
            l = f.readline()
            if not l:
                raise OSError('no answer')
            return json.loads(l)['is']

    def watch(self):
        c = socket.socket(socket.AF_UNIX); c.settimeout(20); c.connect(self.sock)
        f = c.makefile('rw'); f.write('{"do":"watch"}\n'); f.flush(); f.readline()
        return f

    def status(self): return self.ask('status')
    def fp(self): return self.status()['me']['fp']
    def peer(self, other): return next((p for p in self.status()['peers'] if p['fp'] == other.fp_), None)
    @property
    def fp_(self):
        if not hasattr(self, '_fp'): self._fp = self.fp()
        return self._fp
    def on(self, other):
        p = self.peer(other)
        return bool(p and p['state'] == 'on')
    def send(self, other, path):
        r = self.ask('send', peer=other.fp_, path=path)
        return r.get('id') or sys.exit(f'send: {r}')
    def past(self, id): return next((p for p in self.status()['past'] if p['id'] == id), None)
    def out(self, id): return next((p for p in self.status()['outs'] if p['id'] == id), None)

    # ---- its network ----
    def address(self, ip):
        self.ip = ip
        sh('ip link set eth0 down', self.ns)
        sh('ip addr flush dev eth0', self.ns)
        sh(f'ip addr add {ip}/24 dev eth0', self.ns)
        sh('ip link set eth0 up', self.ns)
        sh('ip route replace default dev eth0', self.ns)

    def cable(self, on):
        """Out of the Wi-Fi: packets vanish, nobody is told."""
        sh(f'ip link set v{self.n} ' + ('up' if on else 'down'))

    def reset(self):
        """All lines end at once, both sides are told (a router restarting, say)."""
        sh('ss -K ( dport != 0 )', self.ns, ok=True)

    def rules(self, text):
        sh('nft flush ruleset', self.ns)
        if text:
            sh('nft -f -', self.ns, inp='table inet t {\n chain o {\n type filter hook output priority 0\n' + text + '\n}\n}\n')

    def queue(self, mb, held=500_000):
        with Inside(self): queue('eth0', mb, held)

    def slow(self, mb):
        self.rules(f'limit rate over {mb} mbytes/second burst 100 kbytes drop' if mb else '')


def wait(what, f, secs=20):
    t = time.time()
    while time.time() - t < secs:
        r = f()
        if r:
            return r
        time.sleep(.03)
    raise AssertionError(f'waited {secs} s in vain: {what}')


def pair(host, guest, yes=(True, True)):
    eh, eg = host.watch(), guest.watch()
    code = host.ask('invite')['code']
    guest.ask('join', code=code)
    def until(f, *steps):
        while True:
            e = json.loads(f.readline())
            if e.get('ev') == 'pair' and e['step'] in steps:
                return e
    a = until(eh, 'words', 'failed'); b = until(eg, 'words', 'failed')
    if a['step'] == b['step'] == 'words':
        assert a['words'] == b['words'], (a, b)
        host.ask('answer', yes=yes[0]); guest.ask('answer', yes=yes[1])
        a = until(eh, 'done', 'failed'); b = until(eg, 'done', 'failed')
    return a, b
