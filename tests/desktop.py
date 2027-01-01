# SPDX-License-Identifier: GPL-3.0-or-later
"""A pretend desktop for the tests: logind, one or two players, the portal for remote control and the
loudness. Everything it is told is written down and nothing ever happens.

  python3 desktop.py DIR      makes a message bus DIR/bus and writes DIR/told, one JSON list per line
  DIR/can.json  answers of logind ("yes", "no", "na", "challenge"); "fail": error name for PowerOff and so on
  DIR/portal    what the "person" answers: 0 yes, 1 no, 2 other, "wait"; DIR/players how many players"""
import json, os, subprocess, sys
from gi.repository import Gio, GLib
D = sys.argv[1]; os.makedirs(D, exist_ok=True); B = f'unix:path={D}/bus'
open(D + '/bus.conf', 'w').write(f'<busconfig><type>session</type><listen>{B}</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>')
bus = None if os.path.exists(D + '/bus') else subprocess.Popen(['dbus-daemon', '--nofork', '--config-file=' + D + '/bus.conf'])
while not os.path.exists(D + '/bus'): pass
def told(*a): open(D + '/told', 'a').write(json.dumps(a) + '\n')
def setting(f, d):
    try: return json.load(open(f'{D}/{f}'))
    except (OSError, ValueError): return d
con = Gio.DBusConnection.new_for_address_sync(B, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
V = GLib.Variant
def own(n, c=None): (c or con).call_sync('org.freedesktop.DBus', '/org/freedesktop/DBus', 'org.freedesktop.DBus', 'RequestName', V('(su)', (n, 0)), None, 0, -1, None)
def serve(path, xml, call, get=None, c=None):
    for i in Gio.DBusNodeInfo.new_for_xml('<node>' + xml + '</node>').interfaces: (c or con).register_object_with_closures2(path, i, call, get, None) if hasattr(con, 'register_object_with_closures2') else (c or con).register_object(path, i, call, get, None)
def m(name, i='', o=''): return f'<method name="{name}">' + ''.join(f'<arg type="{t}" direction="in"/>' for t in i.split()) + ''.join(f'<arg type="{t}" direction="out"/>' for t in o.split()) + '</method>'

# ---- logind
def login(_c, _s, _p, _i, name, a, inv):
    can = setting('can.json', {})
    if name.startswith('Can'): return inv.return_value(V('(s)', (can.get(name, 'yes'),)))
    if can.get('fail') and name != 'Lock': return inv.return_dbus_error(can['fail'], 'pretend')
    if name == 'SetBrightness':
        try: open(f'/sys/class/backlight/{a.unpack()[1]}/brightness', 'w').write(str(a.unpack()[2]))
        except OSError: return inv.return_dbus_error('org.freedesktop.DBus.Error.Failed', 'pretend')
    told(name, *a.unpack()); inv.return_value(None)
serve('/org/freedesktop/login1', '<interface name="org.freedesktop.login1.Manager">' + ''.join(m(n, 'b') for n in ('PowerOff', 'Reboot', 'Suspend')) + ''.join(m(n, '', 's') for n in ('CanPowerOff', 'CanReboot', 'CanSuspend')) + '</interface>', login)
serve('/org/freedesktop/login1/session/auto', '<interface name="org.freedesktop.login1.Session">' + m('Lock') + m('SetBrightness', 's s u') + '</interface>', login); own('org.freedesktop.login1')

# ---- the tray
def tray(_c, sender, _p, _i, name, a, inv): told(name, a.unpack()[0], sender); inv.return_value(None)
serve('/StatusNotifierWatcher', '<interface name="org.kde.StatusNotifierWatcher">' + m('RegisterStatusNotifierItem', 's') + '</interface>', tray); own('org.kde.StatusNotifierWatcher')

# ---- players
class Player:
    def __init__(s, n, name, songs, state):
        s.n, s.name, s.songs, s.i, s.state, s.vol = n, name, songs, 0, state, .6
        s.c = Gio.DBusConnection.new_for_address_sync(B, Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
        P = lambda n, t, w='read': f'<property name="{n}" type="{t}" access="{w}"/>'
        serve('/org/mpris/MediaPlayer2', '<interface name="org.mpris.MediaPlayer2">' + P('Identity', 's') + '</interface><interface name="org.mpris.MediaPlayer2.Player">' + ''.join(map(m, ('PlayPause', 'Play', 'Pause', 'Next', 'Previous'))) + P('PlaybackStatus', 's') + P('Metadata', 'a{sv}') + P('CanPlay', 'b') + P('CanGoNext', 'b') + P('CanGoPrevious', 'b') + P('Volume', 'd') + '</interface>', s.call, s.get, s.c)
        own('org.mpris.MediaPlayer2.' + n, s.c)
    def call(s, _c, _s, _p, _i, name, a, inv):
        told(s.n, name); s.i += {'Next': 1, 'Previous': -1}.get(name, 0); s.i %= len(s.songs)
        s.state = {'Play': 'Playing', 'Pause': 'Paused', 'PlayPause': 'Paused' if s.state == 'Playing' else 'Playing'}.get(name, s.state); inv.return_value(None)
    def get(s, _c, _s, _p, _i, k):
        t, a = s.songs[s.i]
        return {'Identity': V('s', s.name), 'PlaybackStatus': V('s', s.state), 'Volume': V('d', s.vol), 'Metadata': V('a{sv}', {'xesam:title': V('s', t), 'xesam:artist': V('as', [a])})}.get(k) or V('b', True)
players = [Player('music', 'Music', [('Slow River', 'The Harbour Lights'), ('Paper Boats', 'The Harbour Lights')], 'Playing'), Player('film', 'Videos', [('Holiday', '')], 'Paused')][:setting('players', 2)]

# ---- the portal
open_ = []
def answer(path, code, res): con.emit_signal(None, path, 'org.freedesktop.portal.Request', 'Response', V('(ua{sv})', (code, res)))
def portal(_c, sender, _p, _i, name, a, inv):
    u = a.unpack()
    if name.startswith('Notify'):
        if not open_: return inv.return_dbus_error('org.freedesktop.DBus.Error.AccessDenied', 'Invalid session')
        told(name, *u[1:]); return inv.return_value(None)
    o = u[-1]; path = '/org/freedesktop/portal/desktop/request/' + sender[1:].replace('.', '_') + '/' + o['handle_token']; inv.return_value(V('(o)', (path,)))
    if name == 'CreateSession':
        s = '/org/freedesktop/portal/desktop/session/' + sender[1:].replace('.', '_') + '/' + o['session_handle_token']
        serve(s, '<interface name="org.freedesktop.portal.Session">' + m('Close') + '</interface>', lambda *a: (told('Close'), open_.clear(), a[-1].return_value(None)))
        answer(path, 0, {'session_handle': V('s', s)}); setattr(portal, 's', s)
    elif name == 'SelectDevices': told(name, {k: v for k, v in o.items() if k != 'handle_token'}); answer(path, 0, {})
    else:
        code = setting('portal', 0); told('Start')
        if code == 'wait': return
        if code == 0: open_[:] = [1]
        GLib.timeout_add(50, lambda: answer(path, code, {'devices': V('u', 3), 'restore_token': V('s', f'token-{len(open(D + "/told").readlines())}')} if code == 0 else {}))
serve('/org/freedesktop/portal/desktop', '<interface name="org.freedesktop.portal.RemoteDesktop">' + m('CreateSession', 'a{sv}', 'o') + m('SelectDevices', 'o a{sv}', 'o') + m('Start', 'o s a{sv}', 'o') + m('NotifyPointerMotion', 'o a{sv} d d') + m('NotifyPointerButton', 'o a{sv} i u') + m('NotifyPointerAxis', 'o a{sv} d d') + m('NotifyKeyboardKeysym', 'o a{sv} i u') + '</interface>', portal); own('org.freedesktop.portal.Desktop')
# ---- what a Flatpak asks for besides: to go on without a window, and notifications. DIR/background: the answer
def background(_c, sender, _p, _i, name, a, inv):
    _w, o = a.unpack(); path = '/org/freedesktop/portal/desktop/request/' + sender[1:].replace('.', '_') + '/' + o['handle_token']; inv.return_value(V('(o)', (path,))); told(name, o.get('reason', ''), o.get('autostart'))
    yes = setting('background', True); GLib.timeout_add(50, lambda: answer(path, 0 if yes else 1, {'background': V('b', yes), 'autostart': V('b', False)}))
serve('/org/freedesktop/portal/desktop', '<interface name="org.freedesktop.portal.Background">' + m('RequestBackground', 's a{sv}', 'o') + '</interface>', background)
serve('/org/freedesktop/portal/desktop', '<interface name="org.freedesktop.portal.Notification">' + m('AddNotification', 's a{sv}') + m('RemoveNotification', 's') + '<property name="version" type="u" access="read"/></interface>', lambda _c, _s, _p, _i, name, a, inv: (told(name, *a.unpack()[1:]), inv.return_value(None)), lambda *a: V('u', 1))
def locked():
    """DIR/lock appears: the desktop ends the remote control by itself."""
    if os.path.exists(D + '/lock') and open_: open_.clear(); con.emit_signal(None, portal.s, 'org.freedesktop.portal.Session', 'Closed', None); os.remove(D + '/lock')
    return True
GLib.timeout_add(50, locked)

# ---- the loudness: a pretend wpctl
os.makedirs(D + '/bin', exist_ok=True)
open(D + '/bin/wpctl', 'w').write(f'#!/bin/bash\ncd {D}; [ "$1" = set-volume ] && {{ echo "$3" > vol; echo "[\\"vol\\", \\"$3\\"]" >> told; }}; [ "$1" = get-volume ] && echo "Volume: $(cat vol 2>/dev/null || echo 0.60)"; exit 0\n'); os.chmod(D + '/bin/wpctl', 0o755)
# ---- an outside monitor: a pretend ddcutil. DIR/light: "now max"; DIR/light.no: what it says instead; DIR/light.slow: seconds
open(D + '/light', 'w').write('80 100')
open(D + '/bin/ddcutil', 'w').write(f"""#!/bin/bash
cd {D}; [ -e light.busy ] && echo '["two at once"]' >> told; touch light.busy; trap 'rm -f light.busy' EXIT
[ -e light.slow ] && sleep "$(cat light.slow)"
[ -e light.no ] && {{ cat light.no >&2; exit 1; }}
read now max < light
case "$*" in
  "--brief getvcp 10") echo "VCP 10 C $now $max" ;;
  "setvcp 10 "*) echo "$3 $max" > light; echo "[\\"ddc\\", \\"$*\\", $(date +%s.%N)]" >> told ;;
  *) echo "[\\"other ddc\\", \\"$*\\"]" >> told ;;
esac
"""); os.chmod(D + '/bin/ddcutil', 0o755)
open(D + '/told', 'a').close(); open(D + '/ready', 'w').close()
GLib.MainLoop().run()
