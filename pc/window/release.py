# SPDX-License-Identifier: GPL-3.0-or-later
"""New versions from this project's page on GitHub. Nothing here starts by itself: the window calls it when a person presses.

look()    what is the newest release, and what is new in it
load()    fetch it, compare the checksums, unpack, try it out: everything beside the version in use
swap()    put it in place; the old one is kept until the new window has come up (finish)

What is fetched counts as untrusted until all checks are through: only https, only GitHub's own hosts, limits on
every size, nothing that leads out of its folder. The checksums come from the same place as the files: they find
damage, not a stolen GitHub account. On the phone Android compares the signature on top of that."""
import place as where
import gzip, hashlib, http.client, json, os, platform, re, shutil, signal, socket, struct, subprocess, sys, tarfile, tempfile, time, urllib.error, urllib.parse, urllib.request, zipfile

API = 'https://api.github.com/repos/Killroy2nd/pc-interlink/releases/latest'
FILES = 'https://github.com/Killroy2nd/pc-interlink/releases/download'
PAGE = 'https://github.com/Killroy2nd/pc-interlink'
PACKAGE, PHONE, SUMS = 'pc-interlink-linux-x86_64.tar.gz', 'pc-interlink.apk', 'SHA256SUMS'
MB = 1 << 20; PATIENCE = 20


class No(Exception):
    """A sentence for the person."""


def hosts_ok(url):
    u = urllib.parse.urlsplit(url); h = u.hostname or ''
    try: port = u.port
    except ValueError: return False
    return u.scheme == 'https' and port in (None, 443) and not u.username and (h in ('github.com', 'api.github.com') or h.endswith('.githubusercontent.com'))


class Strict(urllib.request.HTTPRedirectHandler):
    max_redirections = 4
    def redirect_request(self, req, fp, code, msg, headers, url):
        if not hosts_ok(url): raise No('GitHub pointed to another place. Nothing was loaded.')
        return super().redirect_request(req, fp, code, msg, headers, url)


def number(v): return tuple(int(x) for x in v.split('.')) if re.fullmatch(r'\d{1,3}\.\d{1,2}\.\d{1,2}', v or '') else None
def newer(a, b): return bool(number(a) and number(b) and number(a) > number(b))


def fetch(url, most, to=None, far=lambda n, of: None, stop=lambda: False):
    """The bytes, or into the file `to`. Says nothing about the person: no name, no version, no cookies."""
    if not hosts_ok(url): raise No('That address is not GitHub’s. Nothing was loaded.')
    o = urllib.request.build_opener(Strict); o.addheaders = [('User-Agent', 'pc-interlink'), ('Accept', '*/*')]
    try:
        with o.open(url, timeout=PATIENCE) as r:
            size = int(r.headers.get('Content-Length') or 0)
            if size > most: raise No('The file is larger than it can be. Nothing was changed.')
            got, out = 0, open(to, 'wb') if to else None; all_ = []
            try:
                while b := r.read(256 * 1024):
                    got += len(b)
                    if got > most: raise No('The file is larger than it can be. Nothing was changed.')
                    if stop(): raise No('Stopped. Nothing was changed.')
                    out.write(b) if out else all_.append(b); far(got, size)
            finally: out and out.close()
            if size and got != size: raise No('The line broke in the middle. Nothing was changed; try again.')
            return b''.join(all_)
    except urllib.error.HTTPError as e:
        if e.code == 404: raise FileNotFoundError(url)
        if e.code in (403, 429):
            at = e.headers.get('X-RateLimit-Reset', ''); when = time.strftime(' after %H:%M', time.localtime(int(at))) if re.fullmatch(r'\d{9,11}', at) else ' in an hour'
            raise No(f'GitHub has had too many questions from this network. Try again{when}.')
        raise No(f'GitHub answers with an error ({e.code}). Try again later.')
    except OSError as e:
        if getattr(e, 'errno', None) == 28: raise No('Not enough room on this PC. Nothing was changed.')
        if isinstance(getattr(e, 'reason', None), __import__('ssl').SSLError): raise No('The safe connection to GitHub could not be made. Nothing was loaded.')
        raise No('GitHub cannot be reached. Is this PC online?')
    except http.client.HTTPException: raise No('The line broke in the middle. Nothing was changed; try again.')


def plain(s):
    """What is new, as words: no marks, no links, not endless."""
    o = []
    for l in str(s or '').replace('\r', '')[:6000].split('\n'):
        l = re.sub(r'!?\[([^\]]*)\]\([^)]*\)', r'\1', l); l = re.sub(r'^\s*(#+|[-*+])\s+', lambda m: '' if '#' in m[1] else '• ', l); l = re.sub(r'[*_`]{1,3}|<[^>]*>', '', l)
        l = ''.join(c for c in l if c.isprintable()).strip()
        if l: o.append(l)
    return '\n'.join(o[:20])


def look(mine):
    """None: nothing newer. Else {version, news}."""
    try: v = json.loads(fetch(API, MB))
    except FileNotFoundError: return None  # no release yet
    except ValueError: raise No('GitHub’s answer makes no sense. Try again later.')
    tag = v.get('tag_name') if isinstance(v, dict) else None; version = tag[1:] if isinstance(tag, str) and tag.startswith('v') else ''
    if not number(version): raise No('GitHub’s answer makes no sense. Try again later.')
    return {'version': version, 'news': plain(v.get('body'))} if newer(version, mine) else None


def sums(version):
    try: t = fetch(f'{FILES}/v{version}/{SUMS}', 64 * 1024).decode('ascii', 'replace')
    except FileNotFoundError: raise No('This release has no list of checksums. Nothing was changed.')
    return {m[2]: m[1] for m in re.finditer(r'(?m)^([0-9a-f]{64}) [ *]([\w.-]+)$', t)}


def get(version, name, known, folder, most, far, stop):
    if name not in known: raise No(f'The release has no checksum for {name}. Nothing was changed.')
    f = os.path.join(folder, name)
    try: fetch(f'{FILES}/v{version}/{name}', most, f, far, stop)
    except FileNotFoundError: raise No(f'The release lacks {name}. Nothing was changed.')
    with open(f, 'rb') as x:
        if hashlib.file_digest(x, 'sha256').hexdigest() != known[name]: raise No('The file does not match its checksum. Nothing was changed.')
    return f


def unpack(f, to):
    """Only plain files and folders, all below one folder; gives back that folder."""
    total, tops = 0, set()
    try:
        with tarfile.open(f, 'r:gz') as t:
            for n, m in enumerate(t):
                parts = m.name.split('/')
                if n > 5000 or not (m.isreg() or m.isdir()) or m.name.startswith('/') or '\\' in m.name or any(p in ('', '.', '..') for p in parts): raise No('The package holds something it should not. Nothing was changed.')
                total += m.size; tops.add(parts[0])
                if total > 200 * MB or len(tops) > 1: raise No('The package holds something it should not. Nothing was changed.')
                p = os.path.join(to, *parts)
                if m.isdir(): os.makedirs(p, exist_ok=True); continue
                os.makedirs(os.path.dirname(p), exist_ok=True)
                with open(p, 'xb') as o: shutil.copyfileobj(t.extractfile(m), o)
                os.chmod(p, 0o755 if m.mode & 0o100 else 0o644)
    except (tarfile.TarError, EOFError, gzip.BadGzipFile, __import__('zlib').error, FileExistsError, NotADirectoryError): raise No('The package is damaged. Nothing was changed.')
    if not tops: raise No('The package is empty. Nothing was changed.')
    return os.path.join(to, tops.pop())


def conf(f):
    try: return dict(l.strip().split('=', 1) for l in open(f) if '=' in l and l[0] != '#')
    except (OSError, ValueError): return {}


def place():
    """The folder that can be renewed: the finished copy the app menu starts. None: this runs from somewhere else."""
    a = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return a if os.path.basename(a) == 'app' and os.path.basename(os.path.dirname(a)) == 'out' and os.access(os.path.dirname(a), os.W_OK) else None


def why_not():
    """Why this copy cannot renew itself, or None."""
    if where.FLATPAK: return 'This is a Flatpak: a newer version is put over it by installing the newer file, pc-interlink.flatpak. Devices and settings stay.'
    a = place()
    if not a: return 'This copy runs straight from its source. Renew it there: git pull, then ./install.sh.'
    if os.path.exists(os.path.dirname(a) + '/HOLD'): return 'The file out/HOLD keeps this copy as it is.'
    if platform.machine() != 'x86_64': return 'The finished program is made for x86-64. Here: git pull, then ./install.sh.'


def starts(app, version):
    """Does the new background program run here, and can the window's code be read? In a folder of its own, known to nobody."""
    with tempfile.TemporaryDirectory(prefix='pci-') as t:
        s = t + '/s'; env = {**os.environ, 'XDG_RUNTIME_DIR': t, 'HOME': t}
        try: p = subprocess.Popen([app + '/pc/window/pcinterlinkd', '--dir', t + '/d', '--downloads', t, '--socket', s, '--port', '0', '--no-mdns'], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError: return False
        try:
            end = time.monotonic() + 10
            while time.monotonic() < end and p.poll() is None:
                c = socket.socket(socket.AF_UNIX); c.settimeout(5)
                try:
                    c.connect(s); c.sendall(b'{"do": "status"}\n')
                    if json.loads(c.makefile().readline())['is'].get('version') != version: return False
                    break
                except (OSError, ValueError, KeyError): time.sleep(.05)
                finally: c.close()
            else: return False
        finally: p.kill(); p.wait()
        try: return subprocess.run([sys.executable, '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import app', app + '/pc/window'], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}).returncode == 0
        except subprocess.TimeoutExpired: return False


def load(version, mine, say=lambda words, part: None, stop=lambda: False):
    """Leaves the finished new copy beside the old one, as out/app.new."""
    if w := why_not(): raise No(w)
    if not newer(version, mine): raise No('That is no newer version. Nothing was changed.')
    app = place(); out = os.path.dirname(app); new = app + '.new'; shutil.rmtree(new, ignore_errors=True)
    try:
        with tempfile.TemporaryDirectory(dir=out, prefix='update-') as t:
            known = sums(version); far = lambda what: lambda n, of: say(what, n / of if of else None)
            tar = get(version, PACKAGE, known, t, 60 * MB, far('Loading'), stop); apk = get(version, PHONE, known, t, 100 * MB, far('Loading the phone app'), stop) if PHONE in known else None
            say('Checking', None); os.mkdir(t + '/x'); src = unpack(tar, t + '/x'); c = conf(src + '/app.conf')
            if c.get('version') != version or c.get('id') != conf(app + '/app.conf').get('id'): raise No('The package holds another version than it says. Nothing was changed.')
            if apk and (look_in(apk) or {}).get('version') != version: raise No('The phone app in the release is another version. Nothing was changed.')
            try:
                os.makedirs(new + '/pc'); shutil.copytree(src + '/pc/window', new + '/pc/window'); shutil.copytree(src + '/shared', new + '/shared'); shutil.copy(src + '/app.conf', new); shutil.copy(src + '/LICENSE', new)
            except OSError as e:
                if e.errno == 28: raise
                raise No('The package is not complete. Nothing was changed.')
            if apk: shutil.copy(apk, new + '/pc/window/phone.apk')
            elif os.path.exists(app + '/pc/window/phone.apk'): shutil.copy(app + '/pc/window/phone.apk', new + '/pc/window/')
            say('Trying it out', None)
            if not starts(new, version): raise No('The new version does not start on this PC. The one in use stays. It may need a newer system; or build it: git pull, then ./install.sh.')
    except BaseException as e:
        shutil.rmtree(new, ignore_errors=True)
        if isinstance(e, OSError): raise No('Not enough room on this PC. Nothing was changed.' if e.errno == 28 else f'A folder here may not be written: {e.strerror}. Nothing was changed.')
        raise


def swap():
    app = place(); old = app + '.old'; shutil.rmtree(old, ignore_errors=True); os.rename(app, old)
    try: os.rename(app + '.new', app)
    except OSError: os.rename(old, app); raise No('The new version could not be put in place. The one in use stays.')
    # waits for this window to end, starts the new one, and brings the old one back if that does not come up
    subprocess.Popen([sys.executable, old + '/pc/window/release.py', 'finish', app, str(os.getpid())], stdin=subprocess.DEVNULL, start_new_session=True)


def mark(): return os.path.join(os.path.dirname(place()), 'app.up') if place() else None
def is_up():
    """The new window says: I am here."""
    m = mark()
    if m and os.path.exists(os.path.dirname(m) + '/app.old'):
        try: open(m, 'w').close()
        except OSError: pass


def lives(pid):
    try: return open(f'/proc/{pid}/stat').read().rsplit(')', 1)[1].split()[0] != 'Z'  # ended, but its parent has not looked yet
    except (OSError, IndexError): return False


def finish(app, pid, secs=40):
    old, up = app + '.old', os.path.join(os.path.dirname(app), 'app.up')
    if os.path.exists(up): os.remove(up)
    end = time.monotonic() + 30
    while lives(pid) and time.monotonic() < end: time.sleep(.1)
    run = lambda *a: subprocess.Popen([sys.executable, app + '/pc/window/app.py', *a], stdin=subprocess.DEVNULL, start_new_session=True)
    w = run('--open', 'settings'); end = time.monotonic() + secs
    while time.monotonic() < end and not os.path.exists(up) and w.poll() is None: time.sleep(.1)
    if os.path.exists(up): os.remove(up); shutil.rmtree(old, ignore_errors=True); return True
    if w.poll() is None:
        w.terminate()
        try: w.wait(5)
        except subprocess.TimeoutExpired: w.kill(); w.wait()
    bad = app + '.bad'; shutil.rmtree(bad, ignore_errors=True); os.rename(app, bad); os.rename(old, app); shutil.rmtree(bad, ignore_errors=True)
    run('--open', 'settings', '--update-failed'); return False


# ---- the phone's app: which version is in the file? ----

def look_in(f):
    """{id, version} out of an Android package, or None. Android's own check of the signature comes on the phone."""
    try:
        with zipfile.ZipFile(f) as z:
            i = z.getinfo('AndroidManifest.xml')
            if i.file_size > 4 * MB: return None
            b = z.read(i)
        u = struct.unpack_from; words = []; at = 8
        while at + 8 <= len(b):
            kind, head, size = u('<HHI', b, at)
            if size < 8: return None
            if kind == 1:  # all the words
                n, _, flags, start, _ = u('<5I', b, at + 8)
                for k in range(min(n, 20000)):
                    p = at + start + u('<I', b, at + head + 4 * k)[0]
                    if flags & 256:
                        p += 2 if b[p] & 128 else 1; l = b[p]; p += 1
                        if l & 128: l = (l & 127) << 8 | b[p]; p += 1
                        words.append(b[p:p + l].decode('utf-8', 'replace'))
                    else: l = u('<H', b, p)[0]; words.append(b[p + 2:p + 2 + 2 * l].decode('utf-16-le', 'replace'))
            elif kind == 0x102 and words[u('<I', b, at + 20)[0]] == 'manifest':
                first, each, n = u('<HHH', b, at + 24); o = {}
                for k in range(n):
                    _, name, raw, _, _, what, v = u('<IIIHBBI', b, at + 16 + first + each * k); o[words[name]] = words[v] if what == 3 else v
                return {'id': o.get('package'), 'version': o.get('versionName')}
            at += size
    except (OSError, zipfile.BadZipFile, struct.error, IndexError, KeyError, NotImplementedError, RuntimeError, __import__('zlib').error): pass


def phone_app(here, app_id):
    """The newest phone app this PC has: (file, version). Beside the program, or built here."""
    import glob
    root = next((r for r in (here + '/../../../..', here + '/../..') if os.path.exists(r + '/dev/menu.sh')), None)
    l = [here + '/phone.apk'] + (glob.glob(root + '/out/*.apk') + glob.glob(root + '/out/handed/*.apk') if root else [])
    o = [(number(x['version']), os.path.abspath(f), x['version']) for f in l if os.path.exists(f) and (x := look_in(f)) and x['id'] == app_id and number(x['version'])]
    return max(o)[1:] if o else None


if __name__ == '__main__' and sys.argv[1:2] == ['finish']: finish(sys.argv[2], sys.argv[3])
