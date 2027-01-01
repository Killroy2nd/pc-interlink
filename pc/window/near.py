# SPDX-License-Identifier: GPL-3.0-or-later
"""The page "Another PC or Steam Deck": both have it open, one click, the same number on both, two times yes. No camera."""
import re
from gi.repository import GLib, Gtk
import place
from look import APP, Icon

NEAR_FAIL = {'refused_here': 'You said the numbers differ. Nothing was linked.', 'refused': 'The other one said no. Nothing was linked.', 'too_late': 'That took too long.', 'lost': 'The line broke in between.', 'silent': 'The other one did not answer in time.',
             'not_open': 'This page is not open on the other one any more. Open it there and press again.', 'busy': 'Another question is still open on one of the two. Press on one of them only, not on both.',
             'unreachable': 'Nobody answers there. Are both in the same network, and is this page open on the other one?', 'stranger': 'Another device answers at that address. Nothing was linked.', 'myself': 'That is the code of this device. Type the one that the other one shows.',
             'code': 'This is not a whole code. It has eight signs, such as K7QF 2M9X.', 'newer': 'This code needs a newer PC Interlink.', 'phone': 'That is the code for a phone. Type the short one, with eight signs.',
             'gone': 'It is not in the list any more.'}


class NearPage:
    def near(self):
        """Opens the page. Only as long as it is open does this device show its name in the network."""
        self.end_gift(); self.c.ask('uninvite'); self.pairing = {'step': 1, 'fail': None, 'near': True, 'busy': None, 'typed': ''}; self.code = None; self.edit = self.sheet = None; self._near_on(); self.draw(True)
    def _near_on(self):
        mine = self.pairing; self.c.do('near', on=True)
        GLib.timeout_add_seconds(540, lambda: self.pairing is mine and mine['step'] == 1 and self._near_on() and False)
    def _near_event(self, e):
        p = self.pairing
        if e['step'] == 'words': p.update(step=2, number=e['number'] or '', yes=False, who=e.get('name', ''), busy=None)
        elif e['step'] == 'done': p.update(step=3, peer=e['peer'], fail=None, busy=None); self.names = {}; self.c.ask('near', on=False)
        elif p['step'] != 3: p.update(step=1, busy=None, fail=NEAR_FAIL.get(e['why'], 'That did not work.')); self._near_on()
        self.draw(True)
    def _ask_near(self, who, **k):
        p = self.pairing; p.update(busy=who, fail=None)
        if k.get('code', '').strip().startswith('pcinterlink://pair?'):  # somebody put in what belongs into the camera of a phone
            p.update(busy=None, fail=NEAR_FAIL['newer' if re.search(r'[?&]v=(?!1(&|$))[1-9][0-9]{0,8}(&|$)', k['code'].strip()) else 'phone']); return self.draw(True)
        def got(r):
            if r is not True and self.pairing is p and p['step'] == 1: p.update(busy=None, fail=NEAR_FAIL['code' if 'code' in k else 'gone']); self.draw(True)
        self.c.ask('join_near', got, **k); self.draw(True)
    def near_page(self, T):
        """T: the small building blocks of app.py."""
        p = self.pairing; n = self.s.get('near') or {'list': [], 'code': ''}; rows = []
        for i, d in enumerate(n['list']):
            b = T.css(Gtk.Button(name=f'do-near-{i}', child=T.box(T._pic(T.pic_of({'pic': '', 'kind': d['kind']}), False), T.middle(T.col(T.text(d['name'], 'b s', cut=True), T.text('Linked already. Press to link again' if d['known'] else 'Press to link', 'soft small'), gap=0, x=True)), Icon('taut', 26), gap=16)), 'choice near')
            b.set_sensitive(not p['busy']); b.connect('clicked', lambda _, d=d: self._ask_near(d['name'], fp=d['fp'])); rows.append(b)
        if not rows:
            wait = Gtk.Spinner(spinning=True); wait.set_size_request(28, 28); rows = [T.css(T.box(T.middle(wait), T.text('Looking for it …', 'b', x=True), gap=14), 'card')]
        left = T.col(T.text('Another PC or Steam Deck', 'cond xl'), T.text(p['fail'], 'bad b s') if p['fail'] else None,
                     T.text(f'Asking {p["busy"]} …' if p['busy'] else f'Open this page on the other one too: {APP["name"]}, Add a device, Another PC or Steam Deck. Then press its name, on one of the two.', 's'), T.col(*rows, gap=10), gap=18, x=True)
        e = Gtk.Entry(text=p['typed'], max_length=2000, hexpand=True, name='do-near-code', placeholder_text='Code of the other one'); T.css(e, 's'); e.update_property([Gtk.AccessibleProperty.LABEL], ['Code of the other one'])
        e.connect('changed', lambda e: p.update(typed=e.get_text())); go = lambda *_: p['typed'].strip() and not p['busy'] and self._ask_near('the other one', code=p['typed']); e.connect('activate', go)
        link = self.button('Link', 'near-go', go, c='go'); link.set_sensitive(not p['busy'])
        right = T.css(T.col(T.text('Not in the list?', 'cond h2'), T.text('This code stands for the address of this device:', 'soft'), T.text(n['code'] or 'not in a network', 'code cond'), T.text('Type it on the other one, or type the other one’s code here:', 'soft'), T.box(e, link, gap=8),
                            T.text('The STEAM button together with X brings up the keyboard.', 'soft small') if place.DECK else None, gap=12), 'card'); right.set_size_request(400, -1); right.set_valign(Gtk.Align.START)
        return T.box(left, right, gap=40)
    def _digits(self, l): l.set_wrap(False); return l
    def number_page(self, T):
        p = self.pairing; who = p['who'] or 'the other one'
        return T.col(T.text('Same number on both?', 'cond xl'), T.box(*[self._digits(T.text(x, 'word cond number')) for x in p['number'].split()], gap=12), T.text(f'If {who} shows the same number, the two talk directly and nobody sits in between. If it shows another one, or nothing at all, say no.', 's', width=60),
                     T.text(f'Now say yes on {who} too.', 's b') if p['yes'] else T.box(self.button('Yes, the same', 'same', self._same, icon='ok', c='go tall'), self.button('No, start over', 'differ', lambda: self.c.ask('answer', yes=False), c='line tall')), gap=28)
