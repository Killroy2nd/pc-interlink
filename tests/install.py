# SPDX-License-Identifier: GPL-3.0-or-later
"""install.sh on pretend systems: does it name what is missing, with the right command, and change nothing?

  python3 tests/install.py"""
import os, shutil, subprocess, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
T = tempfile.mkdtemp(); S = T + '/src dir'; os.makedirs(S + '/dev')  # a space in the path on purpose
shutil.copy(ROOT + '/install.sh', S); open(S + '/dev/menu.sh', 'w').write(f'#!/bin/bash\necho "MENU $*" >> "{T}/menu"\n'); os.chmod(S + '/dev/menu.sh', 0o755)
BIN = T + '/bin'; os.mkdir(BIN)
for c in ('bash', 'sed', 'tr', 'sort', 'head', 'awk', 'id', 'readlink', 'dirname', 'cat'): os.symlink(shutil.which(c), f'{BIN}/{c}')


def system(os_id, like='', atomic=False, rust=None, cc=False, gi=False, gtk=None, adw=False, python=True):
    for c in ('cargo', 'cc', 'python3'):
        if os.path.lexists(f'{BIN}/{c}'): os.remove(f'{BIN}/{c}')
    def tool(n, body): open(f'{BIN}/{n}', 'w').write('#!/bin/bash\n' + body); os.chmod(f'{BIN}/{n}', 0o755)
    if rust: tool('cargo', f'echo "cargo {rust} (abc 2026-01-01)"')
    if cc: tool('cc', '')
    if python: tool('python3', f'case "$2" in "import gi") exit {int(not gi)};; *Gtk*) [ -n "{gtk or ""}" ] && echo {gtk};; *Adw*) exit {int(not adw)};; esac')
    open(T + '/os', 'w').write(f'NAME="x"\nID={os_id}\n' + (f'ID_LIKE="{like}"\n' if like else ''))
    if atomic: open(T + '/atomic', 'w').close()
    elif os.path.exists(T + '/atomic'): os.remove(T + '/atomic')
    def go(*a):
        if os.path.exists(T + '/menu'): os.remove(T + '/menu')
        r = subprocess.run([S + '/install.sh', *a], capture_output=True, text=True, env={'PATH': BIN, 'HOME': T, 'OS_RELEASE': T + '/os', 'OSTREE_MARK': T + '/atomic'})
        assert not r.stderr, r.stderr
        return r.returncode, r.stdout, open(T + '/menu').read().strip() if os.path.exists(T + '/menu') else None
    return go


ALL = dict(rust='1.89.0', cc=True, gi=True, gtk='4.16', adw=True)
if os.getuid():
    for who, like, atomic, words, never in (
        ('fedora', '', False, ('sudo dnf install cargo', 'sudo dnf install gcc', 'sudo dnf install python3-gobject'), ('apt', 'rpm-ostree')),
        ('bazzite', 'fedora', True, ('sh.rustup.rs', 'toolbox create', 'rpm-ostree install python3-gobject'), ('apt', '    sudo dnf')),
        ('ubuntu', 'debian', False, ('sh.rustup.rs', 'build-essential', 'sudo apt install python3-gi'), ('dnf', 'rpm-ostree')),
        ('debian', '', False, ('sudo apt install python3-gi',), ('dnf',)), ('arch', '', False, ('package gcc of your system',), ('dnf', 'apt install'))):
        code, out, menu = system(who, like, atomic)()
        assert code == 1 and menu is None and '3 parts missing. Nothing was changed.' in out, out
        assert all(w in out for w in words) and not any(w in out for w in never), (who, out)
    code, out, menu = system('fedora', **{**ALL, 'gtk': None, 'adw': False})(); assert 'install gtk4' in out and 'install libadwaita' in out and code == 1 and menu is None
    code, out, menu = system('ubuntu', 'debian', **{**ALL, 'gtk': '4.14'})(); assert 'here is 4.14' in out and '1 part missing' in out and code == 1
    code, out, menu = system('debian', **{**ALL, 'rust': '1.85.0'})(); assert 'here is 1.85.0' in out and code == 1
    code, out, menu = system('debian', python=False, rust='1.100.1', cc=True)(); assert 'Missing: Python 3' in out and 'Rust 1.100.1' in out
    go = system('fedora', **ALL); assert go('--check')[0:3:2] == (0, None) and go()[0:3:2] == (0, 'MENU') and go('--remove')[0:3:2] == (0, 'MENU --remove') and go('--nonsense')[0:3:2] == (2, None)
    os.makedirs(S + '/pc/target/release'); open(S + '/pc/target/release/pcinterlinkd', 'w').close(); os.chmod(S + '/pc/target/release/pcinterlinkd', 0o755)
    assert system('bazzite', 'fedora', True, gi=True, gtk='4.20', adw=True)()[0:3:2] == (0, 'MENU --ready'), 'built in a toolbox'
    shutil.rmtree(S + '/pc/target'); os.makedirs(S + '/pc/window'); open(S + '/pc/window/pcinterlinkd', 'w').close(); os.chmod(S + '/pc/window/pcinterlinkd', 0o755)
    code, out, menu = system('debian', gi=True, gtk='4.18', adw=True)(); assert (code, menu) == (0, 'MENU --ready') and 'Rust' not in out, 'a finished package'
    print('all good')
shutil.rmtree(T)
# ---- an older package leaves a newer copy, which an update brought, as it is
T = tempfile.mkdtemp(); S = T + '/pkg'
for d in ('dev', 'pc/window/panel', 'shared', 'out/app'): os.makedirs(f'{S}/{d}')
shutil.copy(ROOT + '/dev/menu.sh', S + '/dev')
for f in ('a.py', 'style.css', 'icon.svg', 'pcinterlinkd'): open(f'{S}/pc/window/{f}', 'w').close()
os.chmod(S + '/pc/window/pcinterlinkd', 0o755)
for have, mine, after in (('1.10.0', '1.9.0', '1.10.0'), ('1.9.0', '1.10.0', '1.10.0'), ('1.9.0', '1.9.0', '1.9.0')):
    for f, v in (('out/app/app.conf', have), ('app.conf', mine)): open(f'{S}/{f}', 'w').write(f'id=org.example.Try\nname=Try\nversion={v}\n')
    r = subprocess.run([S + '/dev/menu.sh', '--ready'], capture_output=True, text=True, env={'PATH': os.environ['PATH'], 'HOME': T}); assert r.returncode == 0, r.stderr
    assert f'version={after}\n' in open(S + '/out/app/app.conf').read() and ('It stays' in r.stdout) == (have == '1.10.0'), r.stdout
# ---- the command for scripts: made, never over somebody else's file, and taken away again
C = T + '/.local/bin/pcinterlink'; go = lambda *a: subprocess.run([S + '/dev/menu.sh', *a], capture_output=True, text=True, env={'PATH': os.environ['PATH'], 'HOME': T})
assert os.access(C, os.X_OK) and '/out/app/pc/window/command.py' in open(C).read()
open(C, 'w').write('mine'); assert 'not ours' in go('--ready').stdout and go('--remove').returncode == 0 and open(C).read() == 'mine'
os.remove(C); go('--ready'); assert os.path.exists(C); go('--remove'); assert not os.path.exists(C) and not os.path.exists(f'{T}/.local/share/applications/org.example.Try.desktop')
shutil.rmtree(T); print('all good, menu too')
