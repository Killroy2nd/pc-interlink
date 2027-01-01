# SPDX-License-Identifier: GPL-3.0-or-later
"""The window of PC Interlink. Shows what the background program knows and passes on what the user wants."""
import json, os, re, sys, threading, time, uuid
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import look, place, qr
from give import Give
from near import NearPage
from client import Client
from look import APP, Code, Icon, Picture, Rope, Switch
from suite import Status
import panel, release
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk, Pango

PAGES = ('home', 'files', 'messages', 'remote', 'connection', 'settings')
NAV = [('home', 'Home', 'home'), ('files', 'Files', 'files'), ('messages', 'Messages', 'msg'), ('remote', 'Remote', 'remote'), ('connection', 'Connection', 'line'), ('settings', 'Settings', 'set')]
KINDS = ('phone', 'tower', 'handheld', 'laptop', 'tv')
KEEP = [('home', 'Until one of the two leaves home', 'Turns off when it leaves this Wi-Fi, comes back when it does'), ('hour', 'For one hour', 'Then it turns itself off'), ('always', 'Always', 'Uses a little more battery')]
PROBLEM = {'space': 'Not enough room on {n}', 'folder': 'The folder on {n} is not there', 'denied': '{n} may not write into that folder', 'checksum': 'It arrived damaged several times',
           'missing': 'The file is not here any more', 'unreadable': 'This file may not be read', 'changing': 'The file keeps changing', 'bad': '{n} did not accept it'}
PAIR_FAIL = {'refused_here': 'You said the words differ. Nothing was linked.', 'refused': 'The phone said no. Nothing was linked.', 'too_late': 'That took too long.', 'wrong_code': 'That was an old code.', 'lost': 'The line broke in between.'}
POWERING = {'sleep': 'sends this PC to sleep', 'restart': 'restarts this PC', 'off': 'turns this PC off'}
HERE = os.path.dirname(os.path.abspath(__file__))
APK = next((p for p in (HERE + '/phone.apk', HERE + '/../../out/PC-Interlink-debug.apk') if os.path.exists(p)), None)
UNSENT = {'signal': 'The phone has no signal', 'many': 'Too many in ten minutes, the phone holds them back', 'off': 'Turned off on the phone', 'nobody': 'Nobody can be reached there', 'long': 'Too long for a text message'}
V, H = Gtk.Orientation.VERTICAL, Gtk.Orientation.HORIZONTAL


# ---------------------------------------------------------------- small parts

def css(w, names):
    for n in names.split(): w.add_css_class(n)
    return w
def box(*kids, v=False, c='', gap=12, x=False, y=False, even=False, name=None):
    b = Gtk.Box(orientation=V if v else H, spacing=gap, homogeneous=even, hexpand=x, vexpand=y); css(b, c)
    if name: b.set_name(name)
    for k in kids:
        if k is not None: b.append(k)
    return b
def col(*k, **a): return box(*k, v=True, **a)
def text(s, c='', x=False, cut=False, center=False, width=-1):
    l = Gtk.Label(label=s, xalign=.5 if center else 0, hexpand=x, justify=Gtk.Justification.CENTER if center else Gtk.Justification.LEFT, max_width_chars=width)
    if cut: l.set_ellipsize(Pango.EllipsizeMode.END)
    else: l.set_wrap(True); l.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    l.set_natural_wrap_mode(Gtk.NaturalWrapMode.NONE if width < 0 else Gtk.NaturalWrapMode.WORD)
    return css(l, c)
def list_(*rows, c='list'): return col(*rows, c=c, gap=0)
def center(w): w.set_halign(Gtk.Align.CENTER); return w
def middle(w): w.set_valign(Gtk.Align.CENTER); return w
def start(w): w.set_halign(Gtk.Align.START); return w
def ava(s): a = text((s or '?')[0].upper(), 'ava cond', center=True); a.set_valign(Gtk.Align.CENTER); return a
def _pic(kind, big):
    p = Picture(kind, 50 if big else 40); p.set_hexpand(True); p.set_vexpand(True)
    b = box(p, c='pic l' if big else 'pic'); b.set_valign(Gtk.Align.CENTER); b.set_halign(Gtk.Align.CENTER); return b
def type_icon(name):
    e = name.lower().rsplit('.', 1)[-1]
    k = 'img' if e in 'jpg jpeg png gif webp heic svg bmp avif'.split() else 'film' if e in 'mp4 mkv webm mov avi mp3 ogg flac wav m4a'.split() else 'zip' if e in 'zip gz xz 7z rar tar zst'.split() else 'doc'
    i = Icon(k); i.set_hexpand(True); i.set_vexpand(True); b = box(i, c='type'); b.set_valign(Gtk.Align.CENTER); return b
def pic_of(d): return d['pic'] or {'pc': 'tower', 'deck': 'handheld'}.get(d.get('kind'), 'phone')
def human(n):
    for u in ('B', 'KB', 'MB', 'GB', 'TB'):
        if n < 1000 or u == 'TB': return f'{n:.0f} {u}' if u in ('B', 'KB') or n >= 10 else f'{n:.1f} {u}'
        n /= 1000
def when(at):
    s = time.time() - at; t, n = time.localtime(at), time.localtime()
    if s < 60: return 'just now'
    if s < 3600: return f'{s // 60:.0f} min ago'
    if t[:3] == n[:3]: return time.strftime('today, %H:%M', t)
    if t[:3] == time.localtime(time.time() - 86400)[:3]: return time.strftime('yesterday, %H:%M', t)
    return time.strftime('%d %b %Y', t)
HOME = os.path.expanduser('~')
def folder_words(p):
    p = str(p); p = p[len(HOME) + 1:] if p.startswith(HOME + '/') else p.strip('/')
    return ' / '.join(x for x in p.split('/') if x) or '/'

DARK = {'no_monitor': 'No screen here lets its brightness be set from a program. Some monitors have a switch for it in their own menu, called DDC/CI.',
        'no_tool': 'For an outside monitor this needs the small program ddcutil, which is not installed here.',
        'no_access': 'ddcutil is here, but your user may not reach the monitor. Its guide says how to allow it.',
        'failed': 'The screen did not take it. Maybe it is asleep.'}


def is_phone(p): return p.get('kind') not in ('pc', 'deck')


def autostart(file=True):
    """The entry that starts the background program when this person logs in; False: the program it would start."""
    if file: return os.path.join(os.environ.get('XDG_CONFIG_HOME') or os.path.join(HOME, '.config'), 'autostart', APP['id'] + '.desktop')
    return next((p for p in (os.path.join(HERE, 'pcinterlinkd'),) if os.path.exists(p)), None)
def set_autostart(on):
    f = autostart()
    if not on: return os.path.exists(f) and os.remove(f)
    prog = autostart(False).translate({ord(c): '\\' + c for c in '"`$\\'}).replace('%', '%%').replace('\\', '\\\\')  # the rules for Exec
    os.makedirs(os.path.dirname(f), exist_ok=True); open(f, 'w').write(f'[Desktop Entry]\nType=Application\nName={APP["name"]}\nComment=Keeps the line to your devices, without a window\nExec="{prog}"\nIcon={APP["id"]}\nNoDisplay=true\n')


class Window(NearPage, Gtk.ApplicationWindow):
    def __init__(self, app, client, prefs, prefs_file):
        super().__init__(application=app, title=APP['name'], default_width=1120, default_height=800, width_request=980, height_request=640)
        self.set_icon_name(APP['id']); css(self, 'pcw')
        self.c, self.prefs, self.prefs_file = client, prefs, prefs_file
        self.s, self.page, self.filter, self.pick, self.edit, self.sheet, self.pairing, self.toast_ = None, 'home', 'all', None, None, None, None, None
        self.moving, self.bars, self.ropes, self.sig, self.code, self.ringing, self.names = {}, {}, {}, None, None, False, {}
        self.hover, self.late = None, False  # while something is dragged over the window: the zones, and whether the page has to be drawn afterwards
        self.inbox, self.talk, self.talks, self.drafts, self.going, self.end_at = 'texts', None, {}, {}, [], None  # text messages: only in here, never in a file
        self.up, self.gave = {'st': '', 'words': '', 'part': None, 'stop': False}, {}  # a newer version of this program; phone apps handed on
        self.ill = self.gift = None; self.status = Status(); GLib.timeout_add(1000, self._second)
        self.over = css(Gtk.Overlay(), 'pcc'); self.base = Gtk.Overlay(); self.over.set_child(self.base); self.set_child(self.over)
        self.scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, hexpand=True, vexpand=True)
        self.rail = col(c='rail', gap=4); self.rail.set_size_request(212, -1)
        self.base.set_child(box(self.rail, self.scroll, gap=0))
        self.layers = {}
        keys = Gtk.EventControllerKey(); keys.connect('key-pressed', self._key); self.add_controller(keys)
        self.gnome = panel.can(); self._drops(); self.draw()
        if place.GAME: self.fullscreen()
        elif place.DECK: self.maximize()

    # ---- state ----

    def on_state(self, s):
        old, self.s = self.s, s
        self._texts_changed(old, s)
        if s and not old: release.is_up(); self._find_app()
        if s:
            ids = {x['id'] for x in s['outs'] + s['ins']}
            self.moving = {k: v for k, v in self.moving.items() if k in ids}
            if self.pick not in [p['fp'] for p in s['peers']]: self.pick = None
            # stays with one device: a file must not go to another one because the line to the first just broke
            if not self.pick: self.pick = next((p['fp'] for p in s['peers'] if p['state'] == 'on'), None)
        self.draw(); self._light_now()

    def on_event(self, e):
        kind = e['ev']
        if kind == 'file':
            n = self.name_of(e['peer'])
            if e['state'] == 'moving':
                new = e['id'] not in self.moving; self.moving[e['id']] = e
                if new: self.draw()
                else: self._progress(e)
                return
            self.moving.pop(e['id'], None)
            if e['state'] == 'done' and e['in']:
                if self.prefs['tell']:
                    self.say(f'{e["name"]} went to {folder_words(os.path.dirname(e["place"]))}', ('Open', lambda: self.open_file(e['place'])), ('Show in folder', lambda: self.show_file(e['place'])))
                    self.desktop(f'From {n}: {e["name"]}', 'Went to ' + folder_words(os.path.dirname(e['place'])))
            elif e['state'] == 'done': self.say(f'{e["name"]} is on {n}' + (f', in {folder_words(e["where"])}' if e.get('where') else ''))
            elif e['state'] == 'failed':
                self.say(f'{e["name"]}: ' + PROBLEM.get(e['why'], PROBLEM['bad']).format(n='this PC' if e['in'] else n), *([] if e['in'] else [('Show', lambda: self.go('files'))]))
        elif kind == 'pair' and self.pairing: self._pair_event(e)
        elif kind == 'note' and not e.get('old'): self.desktop(f'{e["note"]["app"]}: {e["note"]["title"]}', e['note']['text'])
        elif kind == 'talk': self._talk(e)
        elif kind == 'text_sent': self._sent(e)
        elif kind == 'clip': self.say(f'Copied text from {self.name_of(e["peer"])}', ('Put it into my clipboard', lambda: self.get_clipboard().set(e['text'])))
        elif kind == 'ring' and e['on']: self.say(f'{self.name_of(e["peer"])} is looking for this PC'); self.get_display().beep(); self.present()
        elif kind == 'line' and e['state'] == 'on': self.ringing = False
        elif kind == 'power':
            if e['state'] == 'counting': self.desktop(f'{self.name_of(e["peer"])} {POWERING[e["do"]]}', 'Open this window to undo it'); self.present()
            elif e['state'] == 'undone': self.say('Undone. This PC stays on')
            elif e['state'] == 'failed' and e['why'] != 'off_here': self.say('This PC did not do it: ' + {'busy': 'a program is holding it', 'forbidden': 'the system does not allow it'}.get(e['why'], 'it cannot'))

    def _second(self):
        if self.c.closed: return False
        if self.s and self.s['remote']['power']: self.c.refresh()
        if not self.s and self.c.trouble() != self.ill: self.draw(True)
        if self.hover is not None and not self.files_in.get_current_drop(): self._gone()  # should never happen
        if self.prefs['look'] and time.time() - self.prefs['looked'] > 86400 and self.s: self.look_up(False)
        self.status.tick(self.s, self.moving); return True
    def desktop(self, title, body):
        if self.is_active(): return
        n = Gio.Notification.new(title); n.set_body(body); self.get_application().send_notification(None, n)
    def name_of(self, fp): return next((p['name'] for p in (self.s or {}).get('peers', []) if p['fp'] == fp), 'A device')
    def peers(self): return (self.s or {}).get('peers', [])
    def peer(self):
        """The device that the big things on the page are about."""
        l = self.peers()
        return next((p for p in l if p['fp'] == self.pick), None) or next((p for p in l if p['state'] == 'on'), None) or (l[0] if l else None)
    def shown(self, p): return 'on' if p['state'] == 'on' else 'trying' if p['state'] == 'trying' else 'off'

    # ---- drawing ----

    def draw(self, force=False):
        """Builds the page again if anything on it changed. While a name is being typed only the user's own clicks do that."""
        if self.edit and self.edit[0] == self.page and not force and not self.pairing: return
        if self.hover is not None: self.late = True; return  # nothing moves under the hand of somebody who is about to let go
        s = self.s and {k: v for k, v in self.s.items() if k != 'log' or self.page == 'connection'}
        if s: s['remote'] = {**s['remote'], 'light': (self.light() or {}) | {'pct': None}}  # the slider is moved in place, not built again
        sig = json.dumps([s, self.page, self.filter, self.pick, self.edit, self.sheet, self.pairing, sorted(self.moving), self.ringing, self.prefs, self.code, int(time.time() / 60), self.inbox, self.talk, self.going, {k: v if k != 'part' else None for k, v in self.up.items()} if self.up['st'] != 'loading' or self.page == 'settings' else 0, int((self.up['part'] or 0) * 50), {' '.join(k): v for k, v in self.talks.items()}], default=str)
        if sig == self.sig and not force: return
        self.sig = sig; self.bars = {}
        for r in self.ropes.values():
            if r.get_parent(): r.get_parent().remove(r)
        at = self.scroll.get_vadjustment().get_value(); same = getattr(self, 'drawn', None) == self.page; self.drawn = self.page
        focus = self._focus_name(); at_ = (lambda w: w.get_position() if isinstance(w, Gtk.Entry) else None)(focus and self.find(focus))
        self._rail()
        off = self.s and not self.s.get('on', True) and self.page not in ('files', 'settings')
        body = self.waiting() if not self.s else self.switched_off() if off else getattr(self, 'page_' + self.page)(); css(body, 'page'); self.scroll.set_child(body)
        GLib.idle_add(lambda: self.scroll.get_vadjustment().set_value(at if same else 0) and False)
        self._layer('pair', self.pair_page() if self.pairing and self.s else None)
        self._layer('sheet', self._dim(self.sheet_page()) if self.sheet and self.s else None)
        count = self.s and self.s['remote']['power']; self._layer('power', self._dim(self.count_page(count)) if count else None)
        over = bool(self.pairing or self.sheet or count); self.base.set_can_target(not over); self.base.set_can_focus(not over)
        for m in self.moving.values(): self._progress(m)
        if focus and (w := self.find(focus)):
            w.grab_focus()
            if at_ is not None and isinstance(w, Gtk.Entry): w.set_position(at_)
    def _focus_name(self):
        w = self.get_focus()
        while w and not w.get_name().startswith('do-'): w = w.get_parent()
        return w and w.get_name()
    def _layer(self, k, w):
        if old := self.layers.pop(k, None): self.over.remove_overlay(old)
        if w:
            if k != 'toast': w = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=w)  # an overlay would stretch tall text
            self.over.add_overlay(w); self.layers[k] = w
    def _dim(self, w):
        w.set_size_request(540, -1); css(w, 'sheet'); w.set_halign(Gtk.Align.CENTER); w.set_valign(Gtk.Align.CENTER)
        return css(Gtk.CenterBox(center_widget=w), 'dim')
    def _key(self, _, key, *__):
        if key != Gdk.KEY_Escape: return False
        if self.sheet: self.sheet = None
        elif self.edit: self.edit = None
        else: return False
        self.draw(True); return True
    def _progress(self, e):
        f = e['at'] / e['size'] if e['size'] else 1
        for b, l in self.bars.get(e['id'], []):
            b.set_fraction(f); l.set_label(f'{human(e["at"])} of {human(e["size"])}')
        p = self.peer()
        if p and e['peer'] == p['fp']:
            for r in self.ropes.values(): r.set(self.shown(p), f, e['in'] is False)

    def button(self, label, name, do, icon=None, c='', x=False, cut=False, tip=None, size=24):
        b = css(Gtk.Button(name='do-' + name, hexpand=x), c)
        if label is None: b.set_child(Icon(icon, size)); b.set_tooltip_text(tip); b.update_property([Gtk.AccessibleProperty.LABEL], [tip])
        else:
            l = text(label, cut=True, center=True); l.set_ellipsize(Pango.EllipsizeMode.END if cut else Pango.EllipsizeMode.NONE)
            b.set_child(center(box(Icon(icon, size) if icon else None, l, gap=10)))
        b.connect('clicked', lambda _: do()); return b
    def switch(self, on, name, do, title, sub=''):
        s = Switch(on); s.set_name('do-' + name); s.update_property([Gtk.AccessibleProperty.LABEL], [title + (', on' if on else ', off')]); s.connect('clicked', lambda _: do(not on))
        r = box(middle(col(text(title, 'b'), text(sub, 'soft small') if sub else None, gap=0, x=True)), s); r.set_size_request(-1, 64); return r
    def segment(self, name, opts, v, do): return box(*[self.button(l, f'{name}-{k}', lambda k=k: do(k), c='on' if k == v else '', x=True) for k, l in opts], c='seg', gap=2, even=True)
    def place(self, p, small=False): return box(Icon('files', 18 if small else 20), text(folder_words(p), 'small' if small else '', cut=True, x=True), c='place', gap=8)
    def rope(self, key, height=70):
        r = self.ropes.get(key)
        if not r: r = self.ropes[key] = Rope(height)
        p = self.peer(); r.set(self.shown(p) if p else 'off'); return r
    def hero(self, key):
        p, me = self.peer(), self.s['me']
        end = lambda d, k: (lambda b: (b.set_size_request(110, -1), b)[1])(col(_pic(d['pic'] or k, True), center(text(d['name'], 'b small', cut=True, center=True, width=14)), gap=6))
        r = self.rope(key); m = col(r); m.set_margin_top(26); m.set_hexpand(True)
        return box(end(p, pic_of(p)), m, end(me, pic_of(me)), gap=0, x=True)
    def set(self, **k):
        for a, v in k.items(): setattr(self, a, v)
        self.draw(True)
    def go(self, page):
        self.set(page=page if page in PAGES else 'home', edit=None, sheet=None)
        if self.page == 'remote': self.c.ask('light')

    def _rail(self):
        while w := self.rail.get_first_child(): self.rail.remove(w)
        self.rail.append(box(Icon('taut', 28), text(APP['name']), c='brand cond', gap=9))
        for k, l, i in NAV:
            b = self.button(None, 'go-' + k, lambda k=k: self.go(k), icon=i, tip=l, c='here' if k == self.page else ''); b.set_tooltip_text(None)
            b.set_child(box(Icon(i), text(l))); self.rail.append(b)
        self.rail.append(box(y=True))
        if p := self.s and self.peer():
            pct = f', {p["battery"]["pct"]} %' if p.get('battery') and p['state'] == 'on' else ''
            b = self.button('', 'go-line', lambda: self.go('connection'), c='state'); r = self.rope('rail', 30); r.k = .7
            b.set_child(col(r, text(p['name'] + pct, 'b small', cut=True), text(self.state_word(p), 'soft small'), gap=4)); self.rail.append(b)

    def waiting(self):
        self.ill = self.c.trouble()
        if not self.ill: return col(box(y=True), center(text('One moment …', 'cond l soft')), box(y=True))
        what, helps, words = self.ill
        return col(box(y=True), center(text(what, 'cond l', center=True)), center(text(helps, 's soft', center=True)), center(text(words, 'small soft', center=True)) if words else None, center(self.button('Try again', 'once-more', lambda: (self.c.once_more(), self.draw(True)), c='go tall')), box(y=True), gap=20)

    # ---- words ----

    def state_word(self, p): return {'on': 'Connected', 'trying': 'Connecting …'}.get(p['state']) or ('Turned off' if p['why'] in ('off_here', 'off_there') or not p['line'] else 'Not connected')
    def keep_word(self, p):
        if p['keep'] == 'hour' and p['until']: return f'Turns itself off in {max(1, round((p["until"] - time.time()) / 60))} minutes'
        return 'Stays on until you turn it off' if p['keep'] == 'always' else 'Stays on until it leaves home'
    def why(self, p):
        """Headline, sentence, what helps. Says what is known and no more."""
        n = p['name']; off = next((l['at'] for l in reversed(self.s['log']) if l['peer'] == p['fp']), None); ago = f' {when(off)}' if off else ''
        if not p['line'] or p['why'] == 'off_here': return 'You turned the line off', 'Nothing comes through until you turn it on again.', []
        if p['why'] == 'off_there': return f'{n} turned the line off', f'Somebody turned it off on {n}. Turn it on there again.', []
        if p['why'] == 'not_paired': return f'{n} does not know this PC any more', 'It was removed there. Add it again, your folders and settings stay.', []
        if p['why'] == 'stranger': return 'Another device answers instead', f'The address of {n} now belongs to somebody else. Nothing was sent to them.', [('Look whether ' + n + ' is in this Wi-Fi.', 'It may have moved to another one.'), ('Press Reconnect.', 'We search the network for it.')]
        if p['why'] in ('silent', 'unreachable', 'closed') and not is_phone(p): return f'{n} is probably asleep', f'It stopped answering{ago}. The line comes back by itself when it wakes up, mostly within half a minute.', [(f'Wake {n} up.', f'It also needs {APP["name"]} running there.'), ('Still nothing? Press Reconnect.', 'Both must be in the same network.')]
        if p['why'] == 'silent': return f'{n} is probably asleep', f'It stopped answering{ago}. Phones cut off apps to save battery.', [(f'Pick up {n} and unlock it.', 'Mostly that is enough.'), ('Still nothing? Press Reconnect.', 'Both must be in the same Wi-Fi.'), ('Happens often?', f'Open {APP["name"]} on {n} and tap “Let it stay awake”.')]
        return f'{n} cannot be reached', f'It is turned off, or not in this Wi-Fi. Last connected{ago}.' if ago else 'It is turned off, or not in this Wi-Fi.', [(f'Look whether {n} is on and in the same Wi-Fi.', ''), (f'Open {APP["name"]} on {n}.', ''), ('Press Reconnect.', 'We also keep trying by ourselves.')]
    def steps(self, l): return col(*[box(self._top(text(str(i + 1), 'step cond', center=True)), text(f'<b>{GLib.markup_escape_text(a)}</b> {GLib.markup_escape_text(b)}', x=True), gap=12) for i, (a, b) in enumerate(l)])
    def markup(self, w):
        k = w.get_first_child()
        while k:
            if isinstance(k, Gtk.Label) and '<b>' in k.get_label(): k.set_use_markup(True)
            self.markup(k); k = k.get_next_sibling()
        return w

    # ---- newer versions: of this program, and of the app on a phone ----

    def _find_app(self):
        """Tells the background program which phone app it can hand on. Looked at again with every start and after an update."""
        def go():
            a = release.phone_app(HERE, APP['id']); GLib.idle_add(lambda: self.c.do('phone_app', path=a[0] if a else '', version=a[1] if a else '') and False)
        threading.Thread(target=go, daemon=True).start()
    def _up(self, **k): self.up = {**self.up, **k}; self.draw(); return False
    def look_up(self, asked=True):
        """Asks GitHub for the newest version. Only after a press, or once a day if that was switched on."""
        if self.up['st'] in ('looking', 'loading', 'waiting'): return
        self._up(st='looking', words=''); self.pref('looked', int(time.time()))
        def go():
            try: n = release.look(APP['version']); k = dict(st='new', **n) if n else dict(st='newest')
            except release.No as e: k = dict(st='no' if asked else '', words=str(e))
            GLib.idle_add(lambda: self._up(**k))
        threading.Thread(target=go, daemon=True).start()
    def load_up(self):
        v = self.up['version']; last = [0]; self._up(st='loading', words='Loading', part=0., stop=False)
        def say(words, part):
            if part is None or time.monotonic() - last[0] > .2: last[0] = time.monotonic(); GLib.idle_add(lambda: self._up(words=words, part=part))
        def go():
            try: release.load(v, APP['version'], say, lambda: self.up['stop']); GLib.idle_add(self._swap_up)
            except release.No as e: m = str(e); GLib.idle_add(lambda: self._up(st='no', words=m))
            except Exception as e: print('update:', repr(e)); GLib.idle_add(lambda: self._up(st='no', words='That did not work. The version in use stays.'))
        threading.Thread(target=go, daemon=True).start()
    def _swap_up(self):
        if self.moving or self.pairing: self._up(st='waiting', words='Ready. It goes on when the files that are moving are through.'); GLib.timeout_add(500, self._swap_up); return False
        try: release.swap()
        except (release.No, OSError) as e: return self._up(st='no', words=str(e) if isinstance(e, release.No) else 'That did not work. The version in use stays.')
        self.close(); return False
    def up_card(self):
        """This program: which version, and is there a newer one?"""
        u = self.up; st = u['st']; no = release.why_not(); go = None; more = []
        if st == 'looking': go = text('Asking GitHub …', 'soft')
        elif st in ('loading', 'waiting'):
            b = Gtk.ProgressBar(valign=Gtk.Align.CENTER); b.set_fraction(u['part']) if u['part'] is not None else b.pulse()
            more = [text(u['words'] + (' …' if st == 'loading' else ''), 'b'), b, start(self.button('Stop', 'up-stop', lambda: self._up(stop=True), c='line')) if st == 'loading' else None]
        elif st == 'new':
            more = [text(f'Version {u["version"]} is there', 'cond h2'), text(u['news'], 'small') if u['news'] else None, text(no, 'soft small') if no else start(self.button('Update', 'up-go', self.load_up, c='go')), None if no else text('The window closes for a moment and comes back. Your devices and settings stay.', 'soft small')]
        else: go = self.button('Look for updates', 'up-look', self.look_up, c='line')
        if place.FLATPAK and st != 'new': more += [text(no, 'soft small')]
        said = {'newest': 'No newer version yet. This is the newest.', 'no': u['words']}.get(st)
        return col(box(middle(text(f'{APP["name"]} {APP["version"]}', 'b', x=True)), middle(go) if go else None), text(said, 'bad' if st == 'no' else 'soft') if said else None, *more,
                   self.switch(self.prefs['look'], 'up-daily', lambda on: self.pref('look', on), 'Look once a day', 'Asks GitHub while this window is open. Nothing is loaded by itself'), c='card', gap=10)
    def app_state(self, p):
        """None, or (newer?, headline, words, can be sent) about the app on this phone."""
        mine, x = self.s['phone_app'], p.get('app')
        if p['kind'] != 'phone' or p['state'] != 'on' or not p.get('v'): return None
        has = x['version'] if x else '0.1.2'; n = p['name']; say = (p.get('app_state') or {}).get('state') if (p.get('app_state') or {}).get('version') in (mine, '') else None; knows = bool(x and x['own'] and not release.newer('0.2.4', x['version']))  # earlier ones close when it comes this way, see extras.rs
        if release.newer(has, APP['version']): return False, f'{n} has version {has}', f'That is newer than this PC’s {APP["version"]}. Look for updates here.', False
        if not release.newer(mine, has): return False, f'{n} has version {has}' if x else f'{n} has an older version', 'No newer app for it on this PC.', False
        if any(o['peer'] == p['fp'] and o.get('app') and not o['problem'] for o in self.s['outs']): return True, f'New app for {n}', 'On its way …', False
        why = {'ready': f'Version {mine} is on {n}. Say yes there, Android asks you.', 'refused': f'It was not installed on {n}. You can do it there, in its settings.',
               'key': f'Version {mine} carries another signature than the app on {n}, so Android cannot put it over the old one. Once only: remove the app there, add the phone here again, and take the new app from there. Files it has received stay.',
               'broken': 'The file arrived damaged.', 'older': f'{n} says that it has a newer one.', 'other': f'{n} says that this is another app.', 'failed': 'It did not come through. You can send it once more.'}.get(say)
        if why: return True, f'New app for {n}', why, say in ('broken', 'failed')
        if self.gave.get(p['fp']) == mine and not knows: return True, f'New app for {n}', f'PC-Interlink-{mine}.apk is on {n}, in the folder for files from this PC. Open it there; Android asks you.', False
        return True, f'New app for {n}', f'Version {mine}, it has {"an older one" if not x else has}. ' + ('Android asks on the phone before it is installed.' if knows else 'It goes there as a file, which you open on the phone.'), True
    def send_app(self, p): self.gave[p['fp']] = self.s['phone_app']; self.c.do('app_send', peer=p['fp'])
    def app_cards(self, home=False):
        o = []
        for p in self.peers():
            a = self.app_state(p)
            if not a or home and (not a[0] or self.gave.get('later' + p['fp']) == self.s['phone_app']): continue
            acts = box(self.button('Send it', 'app-send-' + p['fp'][:8], lambda p=p: self.send_app(p), c='go') if a[3] else None, self.button('Later', 'app-later-' + p['fp'][:8], lambda p=p: (self.gave.__setitem__('later' + p['fp'], self.s['phone_app']), self.draw(True)), c='line') if home else None, gap=10)
            o.append(col(text(a[1], 'b'), text(a[2], 'soft small', width=42), start(acts) if a[3] or home else None, c='card', gap=8))
        return o

    # ---- pages ----

    def no_device(self):
        b = self.button('Add your phone', 'add', self.add, icon='plus', c='go tall')
        c = self.button('Another PC or Steam Deck', 'add-near', self.near, icon='taut', c='line tall')
        return col(box(y=True), center(text('Your phone is not here yet', 'cond xl', center=True)), center(text('Point its camera at a code on this screen. It takes about a minute and needs no account.', 's soft', center=True, width=46)), center(box(b, c)), box(y=True), gap=20)

    def switched_off(self):
        return col(box(y=True), center(text(f'{APP["name"]} is switched off', 'cond xl', center=True)), center(text('No line, no search, nothing open to the network. It stays so, also after a restart, until you switch it on.', 's soft', center=True, width=46)),
                   center(self.button('Switch on', 'switch-on', lambda: self.c.do('switch', on=True), c='go tall')), box(y=True), gap=20)
    def page_home(self):
        p = self.peer()
        if not p: return self.no_device()
        on = p['state'] == 'on'
        word = col(text(self.state_word(p), 'cond l' + ('' if p['state'] != 'off' else ' bad')), text(self.keep_word(p) if on else '' if p['state'] == 'trying' else self.why(p)[0], 'soft'),
                   None if p['state'] != 'off' else self.turn_on(p, 'btn'), gap=4); word.set_size_request(240, -1); word.set_valign(Gtk.Align.CENTER)
        top = box(self.hero('home'), word, c='hero', gap=26)
        devs = list_(*[self.dev_row(d) for d in self.peers()])
        past = [f for f in reversed(self.s['past']) if f['incoming'] and f['ok']][:2]
        new = list_(*[self._pad(box(type_icon(f['name']), middle(col(text(f['name'], 'b', cut=True), self.place(os.path.dirname(f['place']), True), gap=2, x=True)), middle(self.button('Open', f'open-{i}', lambda f=f: self.open_file(f['place'])))), 10) for i, f in enumerate(past)]) if past else text('Nothing yet.', 'soft')
        ring = self.button('Stop ringing' if self.ringing else f'Ring {p["name"]}', 'ring', self.ring, icon='ring', x=True, cut=True, c='line'); clip = self.button('Send copied text', 'clip', self.clip, icon='clip', x=True, cut=True, c='line')
        ring.set_sensitive(on); clip.set_sensitive(on)
        right = col(*self.app_cards(True), text('My devices', 'cond h2'), devs, text('Just arrived', 'cond h2'), new, box(y=True), box(ring, clip, gap=10, even=True)); right.set_size_request(360, -1)
        return col(top, box(self.drop(p), right, gap=22, y=True), gap=18)
    def _pad(self, w, n): w.set_margin_top(n); w.set_margin_bottom(n); w.set_hexpand(True); return box(w, gap=0)

    def drop(self, p):
        m = [e for e in self.moving.values() if not e['in'] and e['peer'] == p['fp']]; wait = sum(o['peer'] == p['fp'] and not o['problem'] for o in self.s['outs'])
        says = f'{m[0]["name"]} is on its way …' if m else f'{wait} waiting until {p["name"]} is there' if wait and p['state'] != 'on' else 'They go by themselves once it is there' if p['state'] != 'on' else 'Or pick them from a folder'
        who = None
        if len(self.peers()) > 1: who = center(self.segment('for', [(d['fp'], d['name'][:16]) for d in self.peers()[:4]], p['fp'], lambda k: self.set(pick=k)))
        up = Icon('up', 54)
        b = col(box(y=True), up, center(text(f'Drop files for {p["name"]}', 'cond', center=True, width=20)), center(text(says, 'soft', center=True, width=34)), center(self.button('Choose files', 'choose', self.choose, c='go')), who, box(y=True), c='drop', x=True, y=True)
        b.get_first_child().get_next_sibling().get_next_sibling().add_css_class('m'); return b

    # ---- something is dragged over the window ----

    def _drops(self):
        """One target for the whole window. It belongs to the window and not to a page, so it is there on every page and through every redraw."""
        t = self.files_in = Gtk.DropTarget.new(Gdk.FileList, Gdk.DragAction.COPY); t.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
        t.connect('enter', lambda _, x, y: self._over(x, y)); t.connect('motion', lambda _, x, y: self._over(x, y)); t.connect('leave', lambda _: self._gone()); t.connect('drop', self._dropped); self.add_controller(t)
        # what is no file gets an answer too. After the page, so that text can still be dragged into a field
        o = Gtk.DropTarget.new(Gdk.Texture, Gdk.DragAction.COPY); o.set_gtypes([Gdk.Texture, GObject.TYPE_STRING]); o.connect('drop', lambda _, v, *__: self.say('That is text, not a file. Copy it and press “Send copied text”' if isinstance(v, str) else 'That is a picture out of another program, not a file. Save it first, then drop the file') or True); self.add_controller(o)
    def _zones(self):
        z = []
        for p in self.peers():
            big = text(f'Drop to send to {p["name"]}', 'cond l', center=True, width=18); soft = text('' if p['state'] == 'on' else 'Goes by itself once it is there', 'soft', center=True)
            z.append((p['fp'], css(col(box(y=True), center(Icon('up', 64)), center(big), center(soft), box(y=True), gap=14, x=True, y=True), 'zone')))
        if not z: z = [(None, css(col(box(y=True), center(text('First add your phone', 'cond l')), center(text('Then you can drop files here.', 'soft')), box(y=True), gap=14, x=True, y=True), 'zone'))]
        return z
    def _at(self, x, l): return l[min(len(l) - 1, max(0, int(x * len(l) / max(1, self.get_width()))))] if l else None
    def _over(self, x, y):
        if self.hover is None:
            self.hover = self._zones(); w = css(box(*[z for _, z in self.hover], gap=16, even=True, x=True, y=True), 'zones'); w.set_can_target(False); self.over.add_overlay(w); self.layers['drop'] = w
        here = self._at(x, self.hover)
        for z in self.hover: (z[1].add_css_class if z is here else z[1].remove_css_class)('here')
        return Gdk.DragAction.COPY
    def _gone(self):
        if self.hover is None: return
        self.hover = None
        if w := self.layers.pop('drop', None): self.over.remove_overlay(w)
        if self.late: self.late = False; self.draw()
    def _dropped(self, _, v, x, y):
        fp = self._at(x, [z[0] for z in self.hover] if self.hover else [d['fp'] for d in self.peers()]); self._gone()
        p = next((d for d in self.peers() if d['fp'] == fp), None); l = v.get_files()
        if not p: self.say('First add your phone, then drop files here', ('Add your phone', self.add)); return False
        if not l: self.say('That program handed over no file'); return False
        return self.send(p, [f.get_path() or f.get_uri() for f in l])

    def dev_row(self, d, me=False):
        k = 'me' if me else d['fp']; editing = self.edit and self.edit[:2] == (self.page, k)
        sub = 'This PC' if me else self.state_word(d) + (f', battery {d["battery"]["pct"]} %' if d['state'] == 'on' and d.get('battery') else '')
        if not editing:
            r = box(_pic(pic_of(d), False), middle(col(text(d['name'], 'b', cut=True), text(sub, 'soft small', cut=True), gap=0, x=True)), middle(self.button(None, 'rename-' + k[:8], lambda: self.set(edit=(self.page, k, d['name'], d['pic'])), icon='pen', tip=f'Rename {d["name"]}', c='ico')))
            return self._pad(r, 12)
        e = self.entry(d['name'], 'name', lambda t: self.save_name(k, t))
        picks = box(*[self.pick_pic(p, d['pic'], lambda p: self.save_name(k, self.find('do-name').get_text(), p)) for p in KINDS], gap=8)
        return self._pad(col(box(_pic(pic_of(d), False), middle(e), middle(self.button('Save', 'save', lambda: self.save_name(k, e.get_text()), c='go'))), picks), 12)
    def entry(self, value, name, enter, c=''):
        e = css(Gtk.Entry(text=value, max_length=24, hexpand=True, name='do-' + name), c); e.update_property([Gtk.AccessibleProperty.LABEL], ['Name'])
        e.connect('activate', lambda _: enter(e.get_text())); GLib.idle_add(lambda: e.get_root() and e.grab_focus() and False); return e
    def pick_pic(self, p, now, do):
        b = css(Gtk.Button(name='do-pic-' + p, child=_pic(p, False)), 'pick' + (' on' if p == now else '')); b.update_property([Gtk.AccessibleProperty.LABEL], ['Picture: ' + p]); b.connect('clicked', lambda _: do(p)); return b
    def save_name(self, k, name, pic=''):
        name = name.strip()
        self.edit = None
        if name or pic: self.c.do('rename', **({} if k == 'me' else {'peer': k}), name=name or self.name_of(k), pic=pic)
        self.draw(True)

    def page_files(self):
        if not self.peer(): return self.no_device()
        folders = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=18, row_spacing=12, min_children_per_line=min(2, len(self.peers())), max_children_per_line=2)
        for p in self.peers():
            folders.append(box(_pic(pic_of(p), False), middle(col(text(f'Files from {p["name"]} go to', 'soft small', cut=True), self.place(p['folder']), gap=2, x=True)), middle(self.button('Change', 'folder-' + p['fp'][:8], lambda p=p: self.set(sheet=('folder', p['fp'])))), c='card'))
            folders.get_child_at_index(len(list(folders)) - 1).set_focusable(False)
        seg = start(self.segment('filter', [('all', 'All'), ('in', 'Received'), ('out', 'Sent')], self.filter, lambda k: self.set(filter=k))); seg.set_size_request(380, -1)
        want = lambda inc: self.filter == 'all' or (self.filter == 'in') == inc
        rows = [self.live_row(x, False) for x in self.s['outs'] if want(False)] + [self.live_row(x, True) for x in self.s['ins'] if want(True)]
        rows += [self.past_row(i, f) for i, f in enumerate([f for f in reversed(self.s['past']) if f['ok'] and want(f['incoming'])][:100])]
        body = list_(*rows, c='card list') if rows else css(text('Nothing here yet. Files you send or receive show up with the folder they went to.', 'soft'), 'card')
        return col(box(text('Files', 'cond h1', x=True), self.button('Send a file', 'choose', self.choose, icon='up', c='go')), folders, seg, body, gap=18)
    def row4(self, name, sub, mid, end):
        a = middle(col(text(name, 'b', cut=True), text(sub, 'soft small', cut=True), gap=0, x=True)); mid = middle(mid); mid.set_hexpand(True)
        two = box(a, mid, gap=16, even=True, x=True); end = middle(end); end.set_size_request(238, -1); end.set_halign(Gtk.Align.END)
        r = box(type_icon(name), two, end, gap=16); r.set_size_request(-1, 76); return r
    def past_row(self, i, f):
        n = self.name_of(f['peer'])
        if not f['incoming']: return self.row4(f['name'], f'Sent to {n}, {when(f["at"])}', col(text('On ' + n, 'soft small', cut=True), self.place(f['place']) if f['place'] else None, gap=0), text('Delivered', 'soft'))
        gone = not os.path.exists(f['place'])
        end = text('Moved or deleted since', 'soft') if gone else box(self.button('Open', f'open-{i}', lambda: self.open_file(f['place'])), self.button('Show in folder', f'show-{i}', lambda: self.show_file(f['place'])), gap=8)
        return self.row4(f['name'], f'From {n}, {when(f["at"])}', col(text('Went to', 'soft small'), self.place(os.path.dirname(f['place'])), gap=0), end)
    def live_row(self, x, inc):
        n = self.name_of(x['peer']); m = self.moving.get(x['id']); on = any(p['fp'] == x['peer'] and p['state'] == 'on' for p in self.peers())
        if not inc and x['problem']: mid = text(PROBLEM.get(x['problem'], PROBLEM['bad']).format(n=n), 'bad b')
        elif m and on:
            b = Gtk.ProgressBar(valign=Gtk.Align.CENTER); l = text('', 'soft small num'); self.bars.setdefault(x['id'], []).append((b, l)); mid = col(b, l, gap=6)
        else: mid = text('Goes next' if on else 'Waits until you are connected', 'soft')
        again = self.button('Try again', 'retry-' + x['id'][:6], lambda: self.c.do('retry', id=x['id'])) if not inc and x['problem'] else None
        return self.row4(x['name'], f'{"From" if inc else "To"} {n}, {human(x["size"])}', mid, box(again, self.button('Cancel', 'cancel-' + x['id'][:6], lambda: self.c.do('cancel', id=x['id']), c='line'), gap=8))

    def page_messages(self):
        p = self.peer()
        if not p: return self.no_device()
        if not is_phone(p): return self._inbox(p, self._phones_only('Messages come from phones', f'{p["name"]} has none to show here.'))
        if self.inbox == 'texts': return self.page_texts(p)
        n = p['name']
        if not p['notes_on']:
            left = col(text('Notifications are off', 'cond h2'), text(f'{n} keeps them to itself. Turn them on and they show up here while you are connected. Nothing is stored on this PC.', 'soft'), start(self.button('Turn on', 'notes-on', lambda: self.c.do('notes', peer=p['fp'], on=True), c='go')), c='card', x=True)
        else:
            rows = [box(ava(x['app']), middle(col(text(f'{x["app"]}, {when(x["at"])}', 'soft small', cut=True), text(x['title'], 'b', cut=True) if x['title'] else None, text(x['text']) if x['text'] else None, self.answer(p, x, i) if x['answer'] else None, gap=2, x=True)),
                        self._top(self.button(None, f'gone-{i}', lambda x=x: self.clear_note(p, x), icon='x', tip='Clear', c='ico')), c='card') for i, x in enumerate(p['notes'])]
            left = col(*rows or [css(text('Nothing new.' if p['state'] == 'on' else 'Nothing here. They come back when you are connected.', 'soft'), 'card')], x=True)
        right = col(list_(self.switch(p['notes_on'], 'notes', lambda on: self.c.do('notes', peer=p['fp'], on=on), 'Show notifications', 'From ' + n), c='card list'), text(f'Which apps may send theirs is set on {n}.', 'soft small')); right.set_size_request(330, -1); self._top(right)
        return self._inbox(p, box(left, right, gap=18))
    def _phones_only(self, a, b): return css(col(text(a, 'cond h2'), text(b, 'soft'), gap=6), 'card')
    def _inbox(self, p, body):
        who = self.segment('of', [(d['fp'], d['name'][:16]) for d in self.peers()[:4]], p['fp'], lambda k: self.set(pick=k)) if len(self.peers()) > 1 else None
        return col(box(text('Messages', 'cond h1', x=True), who, self.segment('inbox', [('texts', 'Texts'), ('notes', 'Notifications')], self.inbox, lambda k: self.set(inbox=k, edit=None)) if is_phone(p) else None), body, gap=18)

    def steps_page(self):
        """The same list as docs/first-ten-minutes.md; both are made from shared/first-steps.json."""
        who = {'pc': 'PC', 'phone': 'Phone', 'android': 'Android', 'both': 'Both'}; plain = lambda s: s.replace('*', '')
        steps = json.load(open(look._find('first-steps.json')))
        if not APK: steps[0]['do'][:2] = [['phone', 'This copy cannot hand out the phone app. On the phone, take pc-interlink.apk from github.com/Killroy2nd/pc-interlink/releases, and open it.']]
        rows = [col(text(f'{i}. {s["title"]}', 'cond h2'), *[box(self._top(css(text(who[w], 'b small'), 'who')), text(plain(d), x=True), gap=12) for w, d in s['do']], text(plain(s['then']), 'soft'), text('If not: ' + plain(s['ifnot']), 'soft small'), gap=8, c='step-by') for i, s in enumerate(steps, 1)]
        return col(box(text('First steps', 'cond m', x=True), self.button(None, 'close', lambda: self.set(sheet=None), icon='x', tip='Close', c='ico')), *rows, gap=22)

    # ---- text messages ----

    def page_texts(self, p):
        n = p['name']; t = p['texts'] or {}; l = t.get('list', []); card = lambda *k: css(col(*k, gap=12), 'card')
        flip = lambda on: (self._forget_texts(p['fp']), self.c.do('texts', peer=p['fp'], on=on))
        if not p['texts_on']:
            return self._inbox(p, card(text('Text messages are off', 'cond h2'), text(f'Turn them on and you can read and answer the texts of {n} here while it is connected. This PC keeps no copy: when {n} goes, they are gone from the screen too.', 'soft'), start(self.button('Turn on', 'texts-on', lambda: flip(True), c='go'))))
        if p['state'] != 'on': body = card(text('Not connected', 'cond h2'), text(f'The texts are on {n}. They show up here as soon as it is connected.', 'soft'))
        elif t.get('state') == 'off': body = card(text(f'Now turn them on in {n} too', 'cond h2'), text(f'There: {APP["name"]}, Messages, Text messages. The phone asks you for permission then.', 'soft'))
        elif t.get('state') == 'denied': body = card(text(f'{n} may not read its texts', 'cond h2'), text(f'The permission is missing. On {n}: {APP["name"]}, Messages, turn on Text messages.', 'soft'))
        elif t.get('state') != 'ready': body = card(text('Waiting for the texts …' if not t else 'The phone could not read its texts', 'cond h2'), text('Usually takes a moment.' if not t else 'Press Reconnect on the page Connection to try again.', 'soft'))
        elif not l: body = card(text('No texts yet', 'cond h2'), text(f'There are none on {n}.', 'soft'))
        else: body = self._two(p, l)
        foot = col(list_(self.switch(True, 'texts', flip, 'Show text messages on this PC', 'This PC keeps no copy'), c='card list'), text('Chats of the newer kind (RCS), pictures and group messages are closed to other apps. Answer those under Notifications.', 'soft small'), gap=8)
        r = self._inbox(p, body); r.append(foot); return r
    def _two(self, p, l):
        k = next((x for x in l if x['id'] == self.talk), None)
        if not k: k = l[0]; self.talk = k['id']
        if (p['fp'], k['id']) not in self.talks: self.talks[p['fp'], k['id']] = None; self._open(p['fp'], k['id'])
        rows = []
        for i, x in enumerate(l):
            at = when(x['at']); at = at.split(', ')[1] if at.startswith('today') else at.split(',')[0]
            b = css(Gtk.Button(name=f'do-talk-{i}', child=box(ava(x['who']), middle(col(box(text(x['who'], 'b', cut=True, x=True), text(at, 'soft small'), gap=8), text(('You: ' if x['me'] else '') + x['last'].replace('\n', ' '), 'small' + (' b' if x['new'] else ' soft'), cut=True), gap=0, x=True)), gap=12)), 'thread' + (' on' if x is k else ''))
            b.connect('clicked', lambda _, x=x: (setattr(self, 'end_at', None), self._open(p['fp'], x['id']), self.set(talk=x['id']))); rows.append(b)
        names = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=css(col(*rows, gap=4), 'threads'), vexpand=True); names.set_size_request(290, -1)
        w = self.talks[p['fp'], k['id']]; say = []
        if w and w['more']: say.append(center(self.button('Show older ones', 'older', lambda: self._open(p['fp'], k['id'], w['list'][0]['at']), c='line')))
        day = None
        for m in (w or {'list': []})['list']:
            d = time.strftime('%A, %d %B', time.localtime(m['at']))
            if d != day: say.append(center(text(d, 'soft small', center=True))); day = d
            say.append(self._bubble(m['text'] or 'A message without words', m['me'], {'sending': 'On its way …', 'failed': 'Not sent'}.get(m['state']) or time.strftime('%H:%M', time.localtime(m['at']))))
        for i, g in enumerate(x for x in self.going if x['peer'] == p['fp'] and x['id'] == k['id']):
            say.append(self._bubble(g['text'], True, 'On its way …' if g['state'] == 'sending' else g['why']))
            if g['state'] != 'sending':
                r = box(self.button('Try again', f'again-{i}', lambda g=g: (self.going.remove(g), self._answer(p['fp'], k['id'], g['text']))), self.button('Drop it', f'drop-{i}', lambda g=g: (self.going.remove(g), self.draw(True)), c='line'), gap=8); r.set_halign(Gtk.Align.END); say.append(r)
        if not w: say.append(text('One moment …', 'soft'))
        inner = col(box(y=True), *say, gap=8); pane = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=inner, vexpand=True)
        a = pane.get_vadjustment(); back = self.end_at  # how far from the end the reader was
        def settle(*_):
            if pane.get_root(): a.set_value(a.get_upper() - a.get_page_size() - (back or 0)); pane.seen = True
            return False
        # afterwards, not while the sizes are being worked out: that would move the bar and not the words
        a.connect('changed', lambda _: GLib.idle_add(settle)); a.connect('value-changed', lambda a: setattr(self, 'end_at', a.get_upper() - a.get_page_size() - a.get_value()) if pane.get_root() and getattr(pane, 'seen', False) else None)
        key = (p['fp'], k['id'])
        if k['answer']:
            e = Gtk.Entry(text=self.drafts.get(key, ''), max_length=1500, hexpand=True, name='do-reply', placeholder_text='Answer ' + k['who']); e.update_property([Gtk.AccessibleProperty.LABEL], ['Answer ' + k['who']])
            go = lambda *_: self._answer(p['fp'], k['id'], e.get_text()); e.connect('activate', go); e.connect('changed', lambda e: self.drafts.__setitem__(key, e.get_text())); low = box(e, self.button('Send', 'reply-send', go, c='go'))
        else: low = text('This sender or group cannot be answered from here.', 'soft')
        right = css(col(text(k['who'], 'cond h2', cut=True), pane, low, gap=10, x=True), 'talk')
        r = box(names, right, c='card two', gap=0, y=True); r.set_size_request(-1, 440); return r
    def _bubble(self, t, me, sub):
        l = text(t, 'bub' + (' me' if me else ''), width=46); l.set_selectable(True); l.set_can_focus(False); l.set_halign(Gtk.Align.END if me else Gtk.Align.START)
        s = text(sub, 'soft small'); s.set_halign(l.get_halign()); return col(l, s, gap=2)
    def _open(self, fp, id, before=None): self.c.ask('say', peer=fp, msg={'t': 'texts_open', 'id': id, 'before': before})
    def _talk(self, e):
        k = (e['peer'], e['id']); old = self.talks.get(k)
        if k not in self.talks or not any(p['fp'] == k[0] and p['texts_on'] and p['state'] == 'on' for p in self.peers()): return
        new = e['list']
        if old:
            ids = {m['id'] for m in new}; first = new[0]['at'] if new else 0
            rest = [m for m in old['list'] if m['id'] not in ids and (e['before'] is not None or m['at'] <= first)]  # fresh ones replace, older ones stay
            new = sorted(rest + new, key=lambda m: m['at']); more = e['more'] if e['before'] is not None or not rest else old['more']
        else: more = e['more']
        self.talks[k] = {'list': new[-1000:], 'more': more}
    def _answer(self, fp, id, t):
        t = t.strip()
        if not t: return
        g = {'ref': uuid.uuid4().hex, 'peer': fp, 'id': id, 'text': t, 'state': 'sending', 'why': ''}; self.going.append(g); self.drafts.pop((fp, id), None); self.end_at = None
        def told(ok):
            if ok is not True: g.update(state='failed', why='Not connected'); self.draw(True)
        self.c.ask('say', told, peer=fp, msg={'t': 'text_send', 'ref': g['ref'], 'id': id, 'text': t}); self.draw(True)
    def _sent(self, e):
        g = next((g for g in self.going if g['ref'] == e['ref'] and g['peer'] == e['peer']), None)
        if not g: return
        if e['state'] == 'sent': self.going.remove(g); self._open(g['peer'], g['id'])
        elif e['state'] == 'failed': g.update(state='failed', why='Not sent. ' + UNSENT.get(e['why'], 'The phone could not send it'))
        self.draw()
    def _forget_texts(self, fp):
        for d in (self.talks, self.drafts):
            for k in [k for k in d if k[0] == fp]: del d[k]
        self.going = [g for g in self.going if g['peer'] != fp]
    def _texts_changed(self, old, s):
        """Something new in the list: read the open conversation again, tell about what came in."""
        was = {p['fp']: p for p in (old or {}).get('peers', [])}
        for p in (s or {}).get('peers', []):
            if p['state'] != 'on' or not p['texts_on']:
                for k in [k for k in self.talks if k[0] == p['fp']]: del self.talks[k]
                for g in self.going:
                    if g['peer'] == p['fp'] and g['state'] == 'sending': g.update(state='failed', why=f'The line broke. Look on {p["name"]} whether it went out')
                continue
            a = (was.get(p['fp'], {}).get('texts') or {}).get('list'); b = (p['texts'] or {}).get('list')
            if a is None or b is None or a == b: continue
            before = {x['id']: x for x in a}
            for x in b:
                if x == before.get(x['id']): continue
                if (p['fp'], x['id']) in self.talks:
                    if x['id'] == self.talk: self._open(p['fp'], x['id'])
                    else: del self.talks[p['fp'], x['id']]
                # the phone's own notification comes too if those are on: once is enough
                if x['new'] and not x['me'] and not p['notes_on'] and (x['at'], x['last']) != (before.get(x['id'], {}).get('at'), before.get(x['id'], {}).get('last')): self.desktop('Text from ' + x['who'], x['last'])
    def _top(self, w): w.set_valign(Gtk.Align.START); return w
    def answer(self, p, x, i):
        if not (self.edit and self.edit[:2] == (self.page, x['id'])): return start(self.button('Answer', f'answer-{i}', lambda: self.set(edit=(self.page, x['id']))))
        def send(t):
            if t.strip(): self.c.do('say', peer=p['fp'], msg={'t': 'note_answer', 'id': x['id'], 'text': t.strip()}); self.say('Answer is on its way')
            self.set(edit=None)
        e = self.entry('', 'answer-text', send); e.set_max_length(2000); return box(e, self.button('Send', 'answer-send', lambda: send(e.get_text()), c='go'))
    def clear_note(self, p, x):
        p['notes'] = [y for y in p['notes'] if y['id'] != x['id']]; self.c.do('say', peer=p['fp'], msg={'t': 'note_close', 'id': x['id']}); self.draw(True)

    def count_page(self, c):
        return col(center(text(f'{self.name_of(c["peer"])} {POWERING[c["do"]]} in {max(1, c["left"])}', 'cond l', center=True)), center(text('Everything stays open.' if c['do'] == 'sleep' else 'Open programs are closed. What is not saved is lost.', 'soft')), self.button('Undo', 'undo', lambda: self.c.do('power_undo'), icon='x', c='go tall'), gap=18)
    def page_remote(self):
        p = self.peer()
        if not p: return self.no_device()
        n = p['name']; allow = lambda what: lambda on: self.c.do('allow', peer=p['fp'], what=what, on=on)
        who = self.segment('of', [(d['fp'], d['name'][:16]) for d in self.peers()[:4]], p['fp'], lambda k: self.set(pick=k)) if len(self.peers()) > 1 else None
        if not is_phone(p): return col(box(text('Remote', 'cond h1', x=True), who), self._phones_only('Only a phone can be the remote', f'{n} cannot control this PC, and this PC cannot control {n}. Files and copied text go both ways.'), self.light_card(), gap=16)
        a = css(self.switch(p['may_control'], 'control', allow('control'), f'{n} may control this PC', 'Pointer, keyboard, music, videos and brightness. You can take it back here at any time.'), 'card slim')
        b = css(self.switch(p['may_power'], 'power', allow('power'), f'{n} may turn this PC off', 'Also sleep, restart and lock. The phone asks first, and there are five seconds to undo it.'), 'card slim')
        state = self.s['remote']['portal']; again = lambda: (self.c.ask('allow', peer=p['fp'], what='control', on=False), self.c.do('allow', peer=p['fp'], what='control', on=True))
        ask = self.button('Ask again', 'ask-again', again, c='go'); hint = None
        if p['may_control']:
            t = {'asking': ('Your system is asking right now', 'Look for the question “Remote Desktop”. Turn on “Allow Remote Interaction”, tick “Remember This Selection” and press Share. Then it does not ask again.', None),
                 'denied': ('Your system was told no', 'So the pointer and the keyboard stay with this PC. Music and videos work anyway.', ask),
                 'late': ('Nobody answered the question', 'Without a yes the pointer and the keyboard stay with this PC.', ask),
                 'missing': ('The pointer does not work in game mode', 'Steam’s game mode has no way to ask you. Switch to desktop mode for pointer and keyboard. Music and videos work here too.', None) if place.GAME else ('The pointer does not work here right now', 'This system has no way to ask you, or the screen is locked. Music and videos work anyway.', ask)}.get(state)
            if t: hint = col(text(t[0], 'cond h2'), text(t[1]), start(t[2]) if t[2] else None, c='card' if state == 'asking' else 'trouble')
        pair = lambda i, h, s: self._pad(box(Icon(i, 28), middle(col(text(h, 'b'), text(s, 'soft small'), gap=0, x=True)), gap=16), 12)
        can = list_(pair('remote', 'Pointer', 'Slide to move, tap to click, two fingers to scroll'), pair('pen', 'Keyboard', 'Type on the phone, it appears here'), pair('play', 'Music and videos', 'Play, pause, next, volume. Nothing runs on the phone for it'), pair('power', 'Power', 'Turn off, restart, sleep, lock'), c='card list')
        return col(box(text('Remote', 'cond h1', x=True), who), a, b, hint, self._caged() if p['may_control'] else None, self.light_card(), text(f'On {n}, open Remote', 'cond h2'), can, gap=16)

    def _caged(self):
        """What the walls of a Flatpak keep from us."""
        if not place.FLATPAK: return None
        return css(col(text('What the Flatpak cannot do', 'cond h2'), text('The volume of this whole device: the phone changes the volume of the player instead, where the player allows that.', 'soft'), text('The brightness of an outside monitor. A built-in screen works.', 'soft'), gap=6), 'card')

    # ---- how bright the screen is ----

    def light(self): return self.s and self.s['remote'].get('light')
    def light_card(self):
        l = self.light(); self.dimmer = None
        if not l: return None
        if l['state'] != 'ready':
            return col(text('Brightness of this screen', 'cond h2'), text('There is no built-in screen here, and an outside monitor cannot be reached from inside a Flatpak.' if l['why'] == 'no_tool' and place.FLATPAK else DARK.get(l['why'], DARK['failed']), 'soft'), start(self.button('Look again', 'light-again', lambda: self.c.ask('light'))) if l['why'] != 'no_tool' or not place.FLATPAK else None, c='card')
        s = self.dimmer = Gtk.Scale(name='do-light', hexpand=True, draw_value=False, adjustment=Gtk.Adjustment(lower=5, upper=100, step_increment=5, page_increment=10)); s.set_value(l['pct'] or 5)
        s.update_property([Gtk.AccessibleProperty.LABEL], ['Brightness of this screen']); self.percent = css(text('', 'num b'), 'pct'); self.percent.set_label(f'{l["pct"]} %')
        s.connect('change-value', lambda _, __, v: self._light_set(round(max(5, min(100, v)))))
        night = {'dim': ('Dim for the night', 'moon', 'dim'), 'back': ('Back as before', 'sun', 'back')}.get(l['night'])
        go = night and css(self.button(night[0], 'night', lambda: self.c.ask('light', to=night[2]), icon=night[1]), 'tall')
        return col(text('Brightness of this screen', 'cond h2'), box(Icon('sun', 24), s, self.percent, gap=14), go, c='card')
    def _light_set(self, v):
        self.light_hand = time.monotonic(); self.percent.set_label(f'{v} %'); self.c.ask('light', set=v); return False
    def _light_now(self):
        """The screen's own word, unless a hand was on the slider a moment ago."""
        l = self.light(); s = getattr(self, 'dimmer', None)
        if not (l and s and l['pct']): return False
        if (left := getattr(self, 'light_hand', -9) + 1.5 - time.monotonic()) > 0: GLib.timeout_add(int(left * 1000) + 20, self._light_now)
        else: s.set_value(l['pct']); self.percent.set_label(f'{l["pct"]} %')
        return False

    def turn_on(self, p, c=''):
        big = c != 'btn'
        if p['why'] == 'not_paired': l, i, sub, do = 'Add it again', 'plus', 'Takes half a minute', self.add
        elif not p['line'] or p['why'] == 'off_here': l, i, sub, do = 'Turn on again', 'again', 'Connects at once if it is near', lambda: self.c.do('line', peer=p['fp'], on=True)
        else: l, i, sub, do = 'Reconnect', 'again', 'If something feels stuck' if p['state'] == 'on' else 'Try now', lambda: self.reconnect(p)
        if not big: b = start(self.button(l, 'reconnect', do, icon=i, c='go')); b.set_margin_top(6); return b
        b = self.button('', 'reconnect', do, c='big'); b.set_child(box(Icon(i, 38), middle(col(text(l, 'cond l'), text(sub), gap=0)), gap=18)); return b
    def reconnect(self, p):
        self.c.do('nudge', peer=p['fp'])
        if p['state'] == 'on': self.say('The line is fine')
        else: p['state'] = 'trying'; self.draw(True)

    def page_connection(self):
        p = self.peer()
        if not p: return self.no_device()
        if p['state'] != 'off': top = col(self.hero('line'), center(text(self.state_word(p), 'cond l', center=True)), center(text(self.keep_word(p) if p['state'] == 'on' else 'Usually takes a few seconds', 'soft', center=True)), c='hero', gap=4)
        else:
            a, b, st = self.why(p); w = [o for o in self.s['outs'] if o['peer'] == p['fp'] and not o['problem']]
            top = self.markup(col(self.hero('line'), text(a, 'cond m bad'), text(b), self.steps(st) if st else None, text(f'{len(w)} file{"s" * (len(w) != 1)} wait{"s" * (len(w) == 1)}. Sending starts by itself once you are connected.', 'b') if w else None, c='trouble'))
        left = col(top, self.turn_on(p), self.button('Turn off now', 'off', lambda: self.c.do('line', peer=p['fp'], on=False), c='line') if p['state'] == 'on' else None, gap=12)
        what = {'on': 'Connected', 'silent': 'Stopped answering', 'off_here': 'Turned off here', 'off_there': f'Turned off on {p["name"]}', 'closed': 'Line ended', 'not_paired': 'Removed on the other side'}
        day = [l for l in self.s['log'] if l['peer'] == p['fp'] and time.localtime(l['at'])[:3] == time.localtime()[:3]][-6:]
        log = list_(*[self._pad(box(text(time.strftime('%H:%M', time.localtime(l['at'])), 'soft num'), text(what.get(l['what'], 'Line broke'), x=True)), 10) for l in reversed(day)]) if day else text('Nothing yet today.', 'soft')
        right = col(text('How long should it stay on?', 'cond h2'), self.keep_cards(p), text('Today', 'cond h2'), log)
        who = self.segment('of', [(d['fp'], d['name'][:16]) for d in self.peers()[:4]], p['fp'], lambda k: self.set(pick=k)) if len(self.peers()) > 1 else None
        g = box(left, right, gap=22, even=True); self._top(left); self._top(right)
        return col(box(text('Connection', 'cond h1', x=True), who), g, gap=18)
    def keep_cards(self, p):
        r = []
        for k, a, b in KEEP:
            w = css(Gtk.Button(name='do-keep-' + k, child=box(middle(box(c='dot')), middle(col(text(a, 'b'), text(b, 'soft small'), gap=0, x=True)), gap=14)), 'choice' + (' on' if p['keep'] == k else ''))
            w.update_property([Gtk.AccessibleProperty.LABEL], [a + (', chosen' if p['keep'] == k else '')]); w.connect('clicked', lambda _, k=k: self.c.do('keep', peer=p['fp'], mode=k)); r.append(w)
        return col(*r)

    def page_settings(self):
        p = self.peer(); t = lambda s: text(s, 'cond h2')
        rows = [self.dev_row(self.s['me'], True)]
        for d in self.peers():
            rows.append(col(self.dev_row(d), start(self.button('Remove', 'forget-' + d['fp'][:8], lambda d=d: self.set(sheet=('forget', d['fp'])), c='line')) if self.edit and self.edit[:2] == (self.page, d['fp']) else None))
            if rows[-1].get_last_child() is not rows[-1].get_first_child(): rows[-1].get_last_child().set_margin_bottom(12)
        a = col(t('My devices'), list_(*rows, c='card list'), self.button('Add a device', 'add', self.add, icon='plus', c='line'))
        fr = [self._pad(box(middle(col(text('From ' + d['name'], 'soft small', cut=True), text(folder_words(d['folder']), 'b', cut=True), gap=0, x=True)), self.button('Change', 'folder-' + d['fp'][:8], lambda d=d: self.set(sheet=('folder', d['fp'])))), 8) for d in self.peers()]
        pr = lambda k: lambda on: self.pref(k, on)
        b = col(t('Received files go to'), list_(*fr, self.switch(self.prefs['tell'], 'tell', pr('tell'), 'Tell me when a file arrives'), c='card list'))
        e = col(t('Look'), self.segment('theme', [('dark', 'Dark'), ('light', 'Light')], self.prefs['theme'], lambda k: self.pref('theme', k)))
        c = col(t('Show on this PC'), list_(*[self.switch(d['texts_on'], 'texts-' + d['fp'][:8], lambda on, d=d: (self._forget_texts(d['fp']), self.c.do('texts', peer=d['fp'], on=on)), 'Text messages from ' + d['name']) for d in self.peers() if is_phone(d)], *[self.switch(d['notes_on'], 'notes-' + d['fp'][:8], lambda on, d=d: self.c.do('notes', peer=d['fp'], on=on), 'Notifications from ' + d['name']) for d in self.peers() if is_phone(d)], c='card list')) if any(map(is_phone, self.peers())) else None
        if place.GAME: stay = self._pad(text('In game mode the line lasts as long as this window. It may stay open behind a game.', 'soft'), 12)
        else: stay = self.switch(self.prefs['stay'], 'stay', lambda on: (self.pref('stay', on), on and place.FLATPAK and self._background()), 'Stay connected when this window is closed', 'Otherwise the line ends with the window')
        power = self.switch(self.s.get('on', True), 'switch', lambda on: self.c.do('switch', on=on), APP['name'], 'Off closes every line and stays off after a restart')
        auto = None if place.FLATPAK or not autostart(False) else self.switch(os.path.exists(autostart()), 'autostart', self._autostart, 'Start with the computer', 'The line comes up after you log in, without this window')
        bar = self.switch(panel.here(), 'panel', self._panel, 'Button in the top right menu', 'On and off beside Wi-Fi and Bluetooth. GNOME shows it after you log out and in once') if not place.FLATPAK and (panel.here() or self.gnome) else None
        others = self.switch(self.s['programs'], 'programs', lambda on: self.c.do('programs', on=on), 'Let other programs of mine send files and notices', 'Through the command pcinterlink. What they sent is listed here')
        asked = [self._pad(box(text(when(x['at']), 'soft num small'), text(f'{x["by"]}: {x["file"] or "a notice"} to {self.name_of(x["peer"])}', 'small', x=True)), 8) for x in reversed(self.s['asked'][-5:])]
        f = col(t('This PC'), list_(*[x for x in (power, stay, auto, bar, others, *asked) if x], c='card list'))
        d = col(t(f'Stay connected to {p["name"]}'), self.keep_cards(p)) if p else None
        g = text(f'{APP["name"]} {APP["version"]}. Free, and open to everyone (GPL 3.0 or later). No account, no adverts. Your data only travels between your own devices.', 'soft small')
        h = self.button('First steps', 'first-steps', lambda: self.set(sheet=('steps', None)), c='line')
        up = col(t('Updates'), self.up_card(), *self.app_cards())
        l, r = col(a, b, e, gap=18), col(up, c, f, d, h, g, gap=18); self._top(l); self._top(r)
        return col(text('Settings', 'cond h1'), box(l, r, gap=22, even=True), gap=18)
    def _autostart(self, on):
        try: set_autostart(on)
        except OSError as e: self.say(f'That did not work: {e.strerror}')
        self.draw(True)
    def _panel(self, on):
        try: panel.install() if on else panel.remove(); on and self.say('Log out and in once, then it is there')
        except OSError as e: self.say(f'That did not work: {e.strerror}')
        self.draw(True)
    def _background(self):
        """Tells the desktop that this goes on without a window; it may ask, or say no."""
        c = self.get_application().get_dbus_connection(); t = f'pcinterlink{uuid.uuid4().hex[:8]}'
        def answer(_, __, ___, ____, _____, v):
            c.signal_unsubscribe(sub); r = v.unpack()
            if r[0] or not r[1].get('background', True): self.pref('stay', False); self.say('Your system does not allow that')
        def asked(c, r):
            try: c.call_finish(r)
            except GLib.Error: c.signal_unsubscribe(sub)  # a system that does not ask at all
        sub = c.signal_subscribe('org.freedesktop.portal.Desktop', 'org.freedesktop.portal.Request', 'Response', f'/org/freedesktop/portal/desktop/request/{c.get_unique_name()[1:].replace(".", "_")}/{t}', None, Gio.DBusSignalFlags.NONE, answer)
        c.call('org.freedesktop.portal.Desktop', '/org/freedesktop/portal/desktop', 'org.freedesktop.portal.Background', 'RequestBackground', GLib.Variant('(sa{sv})', ('', {'handle_token': GLib.Variant('s', t), 'reason': GLib.Variant('s', 'Files from your other devices arrive while the window is closed'), 'autostart': GLib.Variant('b', False)})), None, Gio.DBusCallFlags.NONE, 10000, None, asked)
    def pref(self, k, v):
        self.prefs[k] = v
        try:
            os.makedirs(os.path.dirname(self.prefs_file), exist_ok=True); open(self.prefs_file + '.new', 'w').write(json.dumps(self.prefs)); os.replace(self.prefs_file + '.new', self.prefs_file)
        except OSError: self.say('This setting could not be saved')
        if k == 'theme': look.theme(v)
        self.draw(True)

    # ---- sheets ----

    def sheet_page(self):
        kind, fp = self.sheet
        if kind == 'steps': return self.steps_page()
        p = next((p for p in self.peers() if p['fp'] == fp), None)
        if not p: self.sheet = None; return box()
        head = lambda t: box(text(t, 'cond m', x=True), self.button(None, 'close', lambda: self.set(sheet=None), icon='x', tip='Close', c='ico'))
        if kind == 'forget':
            return col(head(f'Remove {p["name"]}?'), text('It can no longer reach this PC. Files that are here stay here. You can add it again at any time.'), self.button('Remove', 'forget-yes', lambda: (self.c.do('forget', peer=fp), self.set(sheet=None, edit=None)), c='go tall'), self.button('Cancel', 'forget-no', lambda: self.set(sheet=None), c='line'), gap=14)
        special = lambda d, or_: GLib.get_user_special_dir(d) or os.path.join(HOME, or_)
        D = GLib.UserDirectory; n = re.sub(r'[/\\:*?"<>|\0]', '_', p['name']).strip('. ') or 'Phone'
        l = [os.path.join(special(D.DIRECTORY_PICTURES, 'Pictures'), n), os.path.join(special(D.DIRECTORY_DOWNLOAD, 'Downloads'), n), special(D.DIRECTORY_DESKTOP, 'Desktop'), special(D.DIRECTORY_DOCUMENTS, 'Documents')]
        if place.FLATPAK: l = [l[1], os.path.dirname(l[1])]  # any other folder in here would only look real
        if p['folder'] not in l: l = [p['folder']] + l[:3]
        rows = []
        for i, f in enumerate(l):
            w = css(Gtk.Button(name=f'do-to-{i}', child=box(middle(box(c='dot')), text(folder_words(f), 'b', cut=True, x=True), gap=14)), 'choice' + (' on' if f == p['folder'] else '')); w.connect('clicked', lambda _, f=f: self.set_folder(p, f, True)); rows.append(w)
        return col(head(f'Files from {p["name"]} go to'), col(*rows), text('This Flatpak may only write into Downloads.', 'soft') if place.FLATPAK else self.button('Another folder …', 'to-other', lambda: self.ask_folder(p), icon='files', c='line'), text('Files that are already here stay where they are.', 'soft small'), self.button('Done', 'close-2', lambda: self.set(sheet=None), c='go'), gap=14)
    def set_folder(self, p, f, make=False):
        try:
            if make: os.makedirs(f, exist_ok=True)
        except OSError: return self.say('This folder cannot be made')
        self.c.do('folder', peer=p['fp'], path=f, then=lambda r: None if r is True else self.say('This folder cannot be used'))
    def ask_folder(self, p):
        def got(d, r):
            try: self.set_folder(p, d.select_folder_finish(r).get_path())
            except GLib.Error: pass
        Gtk.FileDialog(title=f'Files from {p["name"]} go to', initial_folder=Gio.File.new_for_path(p['folder'])).select_folder(self, None, got)

    # ---- doing ----

    def choose(self):
        p = self.peer()
        def got(d, r):
            try: self.send(p, [f.get_path() for f in d.open_multiple_finish(r)])
            except GLib.Error: pass
        Gtk.FileDialog(title=f'Send to {p["name"]}').open_multiple(self, None, got)
    def send(self, p, paths):
        good = [x for x in paths if x and os.path.isfile(x)]; bad = [x for x in paths if x not in good]
        for x in good: self.c.do('send', peer=p['fp'], path=x, then=lambda r, x=x: self.say(f'{os.path.basename(x)} cannot be read') if 'error' in r else None)
        if bad:
            why = 'Folders cannot be sent yet. Pack it into one file first' if any(x and os.path.isdir(x) for x in bad) else 'That is an address in the web, not a file. Save it first' if any(x and re.match('https?:', x) for x in bad) else 'That is not a file on this PC that can be read'
            self.say(why + (f'. The other {len(good)} are on their way' if len(good) > 1 else '. The other one is on its way' if good else ''), hold=True)
        elif p['state'] != 'on' and good: self.say(f'Goes by itself once {p["name"]} is there')
        elif good and self.page != 'home': self.say(f'{os.path.basename(good[0])} is on its way to {p["name"]}' if len(good) == 1 else f'{len(good)} files are on their way to {p["name"]}')
        return bool(good)
    def open_file(self, f):
        if not os.path.exists(f): return self.say('The file was moved or deleted')
        Gtk.FileLauncher.new(Gio.File.new_for_path(f)).launch(self, None, self._opened)
    def _opened(self, l, r):
        try: l.launch_finish(r)
        except GLib.Error as e:
            if not e.matches(Gtk.DialogError.quark(), Gtk.DialogError.DISMISSED): self.say('No app on this PC opens this file')
    def show_file(self, f): Gtk.FileLauncher.new(Gio.File.new_for_path(f)).open_containing_folder(self, None, lambda l, r: None)
    def ring(self): self.ringing = not self.ringing; self.c.do('say', peer=self.peer()['fp'], msg={'t': 'ring', 'on': self.ringing}); self.draw(True)
    def clip(self):
        p = self.peer()
        def got(c, r):
            try: t = c.read_text_finish(r)
            except GLib.Error: t = None
            if not t: return self.say('There is no copied text')
            if len(t.encode()) > 100_000: return self.say('That text is too long')
            self.c.do('say', peer=p['fp'], msg={'t': 'clip', 'text': t}, then=lambda ok: self.say(f'Sent to {p["name"]}' if ok else 'Not connected'))
        self.get_clipboard().read_text_async(None, got)
    def say(self, t, *acts, hold=False):
        """hold: an answer to what the user just did; good news that comes right behind waits until it could be read."""
        if (left := getattr(self, 'hold', 0) - time.monotonic()) > 0 and not hold: GLib.timeout_add(int(left * 1000) + 20, lambda: self.say(t, *acts) and False); return
        self.hold = time.monotonic() + 4 if hold else 0
        b = box(text(t, 'b', x=True), *[self.button(l, f'toast-{i}', lambda f=f: (self._layer('toast', None), f())) for i, (l, f) in enumerate(acts)], c='toast', gap=8)
        b.set_halign(Gtk.Align.END); b.set_valign(Gtk.Align.END); b.set_margin_end(24); b.set_margin_bottom(24); b.set_size_request(460, -1)
        b.get_first_child().set_max_width_chars(44); self._layer('toast', b); self.toast_ = (t, b)
        GLib.timeout_add(6000, lambda: self.layers.get('toast') is b and self._layer('toast', None) and False)

    # ---- adding a device ----

    def add(self):
        self.pairing = {'step': 1, 'fail': None}; self.code = None; self.edit = self.sheet = None; self._invite(); self.draw(True)
    def _invite(self):
        def got(r): self.code = r['code']; self.draw(True)
        self.c.ask('invite', then=got)
        mine = self.pairing; GLib.timeout_add_seconds(540, lambda: self.pairing is mine and mine['step'] == 1 and self._invite() and False)
    def _pair_event(self, e):
        p = self.pairing
        if p.get('near'): return self._near_event(e)
        if e['step'] == 'words': self.end_gift(); p.update(step=2, words=e['words'], yes=False, who=e.get('name', ''))
        elif e['step'] == 'done': p.update(step=3, peer=e['peer'], fail=None); self.names = {}
        elif p['step'] != 3: p.update(step=1, fail=PAIR_FAIL.get(e['why'], 'That did not work.')); self._invite()
        self.draw(True)
    def leave_pairing(self):
        self.end_gift()
        self.c.ask('near', on=False); self.c.ask('uninvite'); self.set(pairing=None, code=None)
    def pair_page(self):
        p = self.pairing; st = p['step']
        bars = box(*[box(c='bar' + (' on' if i <= st else ''), x=True) for i in (1, 2, 3)], gap=8); bars.set_size_request(220, -1); bars.set_valign(Gtk.Align.CENTER)
        top = box(Icon('taut', 28), text(APP['name'], 'cond h2', x=True), bars, self.button('Later' if st < 3 else 'Close', 'later', self.leave_pairing, c='line'), gap=14)
        T = sys.modules[__name__]
        if p.get('near') and st < 3: b = self.near_page(T) if st == 1 else self.number_page(T)
        elif st == 1 and self.gift: b = self.gift_page()
        elif st == 1:
            q = Code(qr.make(self.code)) if self.code else box(c='qr'); q.set_valign(Gtk.Align.CENTER)
            if not self.code: q.set_size_request(330, 330)
            right = col(text('Point your phone’s camera at this', 'cond xl'), text(p['fail'] + ' Here is a new code.', 'bad b s') if p['fail'] else None, text(f'Open {APP["name"]} on the phone and tap “Add a PC”. The code links the two over your Wi-Fi. No account.', 's'),
                        self.steps([('Both in the same Wi-Fi?', 'They only find each other there.'), ('Compare three words.', 'They show up on both screens in a moment.'), ('Done.', 'Nothing is turned on until you turn it on.')]), start(box(self.button('The app is not on my phone yet', 'get-app', self.give, icon='down', c='line') if APK else None, self.button('Another PC or Steam Deck', 'add-near', self.near, icon='taut', c='line'), gap=10)), gap=18, x=True); self.markup(right)
            b = box(q, middle(right), gap=44)
        elif st == 2:
            b = col(text('Same words on both?', 'cond xl'), box(*[text(w, 'word cond') for w in p['words']], gap=10), text('If the phone shows the same three words, it really is your phone and nobody sits in between.', 's', width=60),
                    text('Now say yes on the phone too.', 's b') if p['yes'] else box(self.button('Yes, the same', 'same', self._same, icon='ok', c='go tall'), self.button('No, start over', 'differ', lambda: self.c.ask('answer', yes=False), c='line tall')), gap=28)
        else:
            d = next((x for x in self.peers() if x['fp'] == p['peer']), None); me = self.s['me']
            if not d: return css(col(top), 'cover')
            def card(k, who, x, kind):
                n = self.names.setdefault(k, {'name': x['name'], 'pic': x['pic'] or kind})
                if n['name'] == 'New device': n['name'] = x['name']
                e = self.entry(n['name'], 'name-' + k, lambda t: None, 's'); e.connect('changed', lambda e: n.update(name=e.get_text()))
                def choose(pic): n['pic'] = pic; self.draw(True)
                return col(box(_pic(n['pic'], True), middle(col(text(who, 'soft small'), e, gap=4, x=True))), box(*[self.pick_pic(q, n['pic'], choose) if k == 'me' else self._other_pic(q, n['pic'], choose) for q in KINDS], gap=8), c='card', x=True)
            b = col(text('What do you call them?', 'cond xl'), box(card('peer', 'Your phone' if d.get('kind') == 'phone' else 'The other device', d, pic_of(d)), card('me', 'This PC', me, pic_of(me)), gap=18, even=True), start(self.button('Done, connect them', 'paired', lambda: self._named(d, me), c='go tall')), gap=28)
        return col(top, box(y=True), b, box(y=True), c='cover', gap=26)
    def gift_page(self):
        q = Code(qr.make(self.gift.url)); q.set_valign(Gtk.Align.CENTER)
        right = col(text('The app is on your phone' if self.gift.got else 'First the app', 'cond xl'), text('It was fetched. Open it there, then go on.' if self.gift.got else 'Point your phone’s own camera at this and open the link. The phone gets the app straight from this PC.', 's'),
                    self.steps([('Same Wi-Fi as this PC.', 'The link works nowhere else, and only while this page is open.'), ('The phone warns once.', 'It does that with every app from outside a store. Allow your browser to install it.'), ('Tap Install, then Open.', ''), ('Does a switch stay off later?', f'Try it once, then on the phone: Settings, Apps, {APP["name"]}, the three dots at the top right, “Allow restricted settings”. The app shows the way too. Files and the remote work without it.')]),
                    box(self.button('Go on', 'have-app', self.end_gift, c='go tall'), gap=10), gap=18, x=True); self.markup(right)
        return box(q, middle(right), gap=44)
    def give(self):
        def got(): self.gift and setattr(self.gift, 'got', True); self.draw(True); return False
        try: self.gift = Give(APK, 'PC-Interlink.apk', lambda: GLib.idle_add(got)); self.gift.got = False
        except OSError: self.say('This PC is not in a network right now')
        mine = self.gift; GLib.timeout_add_seconds(1200, lambda: mine is not None and self.gift is mine and self.end_gift() and False)
        self.draw(True)
    def end_gift(self):
        if self.gift: self.gift.end(); self.gift = None; self.draw(True)
    def _other_pic(self, q, now, do): w = self.pick_pic(q, now, do); w.set_name('do-peer-pic-' + q); return w
    def _same(self): self.pairing['yes'] = True; self.c.ask('answer', yes=True); self.draw(True)
    def _named(self, d, me):
        a, b = self.names['peer'], self.names['me']
        if (a['name'].strip(), a['pic']) != (d['name'], d['pic']): self.c.ask('rename', peer=d['fp'], name=a['name'].strip() or d['name'], pic=a['pic'])
        if (b['name'].strip(), b['pic']) != (me['name'], me['pic']): self.c.ask('rename', name=b['name'].strip() or me['name'], pic=b['pic'])
        self.pick = d['fp']; self.c.refresh(); self.set(pairing=None, code=None, page='home')

    # ---- for the tests ----

    def find(self, name, at=None):
        """The topmost widget of this name."""
        found = None
        def walk(w):
            nonlocal found
            if w.get_name() == name: found = w
            k = w.get_first_child()
            while k: walk(k); k = k.get_next_sibling()
        walk(at or self); return found


class App(Adw.Application):
    def __init__(self, socket=None, program=None, extra=()):
        super().__init__(application_id=APP['id'], flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.socket = socket or place.socket(APP['id'])
        self.program, self.extra, self.win = program, extra, None
        self.add_main_option('update-failed', 0, GLib.OptionFlags.HIDDEN, GLib.OptionArg.NONE, '', None)
        self.add_main_option('pick', 0, 0, GLib.OptionArg.STRING, 'Ask which files to send to this device', 'ID')
        self.add_main_option('open', 0, 0, GLib.OptionArg.STRING, 'Show this page: ' + ', '.join(PAGES), 'PAGE')
    def do_command_line(self, line):
        v = line.get_options_dict().lookup_value('open', None); self.do_activate()
        if line.get_options_dict().contains('update-failed'): self.win._up(st='no', words='The new version did not come up on this PC. The old one is back.')
        if v: self.show_page(v.get_string())
        if v := line.get_options_dict().lookup_value('pick', None): self.pick_for(v.get_string())
        return 0
    def pick_for(self, fp, tries=100):
        """From the button in the panel. The person still chooses the files and presses Open."""
        if not self.win.s: return tries and GLib.timeout_add(100, lambda: self.pick_for(fp, tries - 1) and False)
        if any(p['fp'] == fp for p in self.win.peers()): self.show_page('files'); self.win.set(pick=fp); self.win.choose()
    def show_page(self, page):
        """Only shows. Never starts, sends or confirms anything, and leaves an open question open."""
        if not self.win.pairing: self.win.go(page if re.fullmatch('[a-z0-9-]{1,24}', page) and page in PAGES else 'home')
        self.win.present()
    def do_activate(self):
        if self.win: return self.win.present()
        f = os.path.join(os.environ.get('XDG_CONFIG_HOME') or HOME + '/.config', APP['id'], 'window.json'); prefs = {'theme': 'dark', 'tell': True, 'stay': False, 'look': False, 'looked': 0}
        try: prefs |= {k: v for k, v in json.load(open(f)).items() if k in prefs and type(v) is type(prefs[k])}
        except (OSError, ValueError, AttributeError): pass
        if prefs['theme'] not in look.THEMES: prefs['theme'] = 'dark'
        look.theme(prefs['theme']); look.setup(Gdk.Display.get_default())
        c = Client(self.socket, self.program, APP['version'], lambda: self.win and (self.win.code or self.win.pairing), lambda s: self.win and self.win.on_state(s), lambda e: self.win and self.win.on_event(e), self.extra)
        self.win = Window(self, c, prefs, f); self.win.connect('close-request', lambda _: self.end()); self.win.present()
    def end(self): self.win.end_gift(); self.win.c.close(self.win.prefs['stay'] and not place.GAME); self.win.status.end(); return False


def main():
    here = os.path.dirname(os.path.abspath(__file__)); w = os.environ.get('PCINTERLINKD')
    p = w or next((x for x in (here + '/pcinterlinkd', here + '/../target/release/pcinterlinkd', here + '/../target/debug/pcinterlinkd') if os.path.exists(x)), None)
    GLib.set_application_name(APP['name']); GLib.set_prgname(APP['id'])
    d = place.downloads(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)) if place.FLATPAK else None
    a = App(program=p, extra=['--downloads', d] if d else ())
    for s in (2, 15): GLib.unix_signal_add(GLib.PRIORITY_HIGH, s, lambda: (a.win and a.win.close(), a.quit()) and False)
    sys.exit(a.run(sys.argv))


if __name__ == '__main__': main()
