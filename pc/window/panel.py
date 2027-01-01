# SPDX-License-Identifier: GPL-3.0-or-later
"""The button in GNOME's quick settings (top right menu): a link from this user's extensions to the folder "panel" beside this file.

  panel.py --can       ends with 0 if this is a GNOME that takes it
  panel.py --install   after a yes of the person; GNOME shows it after logging out and in
  panel.py --remove"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); OWN = os.path.join(HERE, 'panel')
META = json.load(open(OWN + '/metadata.json')) if os.path.exists(OWN + '/metadata.json') else {}
UUID = META.get('uuid', '')


def link(): return os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'gnome-shell', 'extensions', UUID)
def _shell():
    from gi.repository import Gio
    s = Gio.SettingsSchemaSource.get_default(); return Gio.Settings.new('org.gnome.shell') if s and s.lookup('org.gnome.shell', True) else None
def _list(key, there):
    s = _shell()
    if not s: return
    l = [x for x in s.get_strv(key) if x != UUID] + ([UUID] if there else [])
    if l != s.get_strv(key): s.set_strv(key, l)
    from gi.repository import Gio
    Gio.Settings.sync()
def can():
    if not UUID or 'GNOME' not in os.environ.get('XDG_CURRENT_DESKTOP', '').upper().split(':'): return False
    try:
        from gi.repository import Gio, GLib
        v = Gio.bus_get_sync(Gio.BusType.SESSION).call_sync('org.gnome.Shell', '/org/gnome/Shell', 'org.freedesktop.DBus.Properties', 'Get', GLib.Variant('(ss)', ('org.gnome.Shell', 'ShellVersion')), None, 0, 2000, None).unpack()[0]
        return v.split('.')[0] in META['shell-version']
    except Exception: return False
def here(): return bool(UUID) and os.path.islink(link())
def install():
    l = link(); os.makedirs(os.path.dirname(l), exist_ok=True)
    if os.path.lexists(l) and not os.path.islink(l): raise FileExistsError(17, 'something else has that name', l)
    if os.path.islink(l): os.remove(l)
    os.symlink(OWN, l); _list('enabled-extensions', True); _list('disabled-extensions', False)
def remove():
    if os.path.islink(link()): os.remove(link())
    _list('enabled-extensions', False)


if __name__ == '__main__':
    a = sys.argv[1:]
    if a == ['--can']: sys.exit(not can())
    elif a == ['--install']: install(); print('GNOME shows the button after you log out and in once.')
    elif a == ['--remove']: remove()
    else: sys.exit(__doc__)
