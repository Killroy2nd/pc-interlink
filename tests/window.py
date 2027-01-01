# SPDX-License-Identifier: GPL-3.0-or-later
"""Uses the window like a person would, in the private test network with pretend devices, on a screen that only exists in memory.

  dev/window.sh            walks through everything, takes pictures of every page into pc/window/pictures"""
import hashlib, json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import net
from net import Device, ROOT, wait

net.enter()
S = '/mnt/screen'; os.makedirs(S + '/run', mode=0o700)
os.environ.update(XDG_RUNTIME_DIR=S + '/run', XDG_CONFIG_HOME=S + '/config', XDG_DATA_HOME=S + '/data', PCSUITE_STATUS=S + '/status', GSK_RENDERER='cairo', GDK_BACKEND='wayland', WAYLAND_DISPLAY='test', GTK_A11Y='none', ADW_DISABLE_PORTAL='1', GIO_USE_VFS='local', GSETTINGS_BACKEND='memory')
# a message bus of its own that starts nothing: the real desktop's helpers stay out of this
open(S + '/bus.conf', 'w').write(f'<busconfig><type>session</type><listen>unix:path={S}/bus</listen><policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy></busconfig>')
bus = subprocess.Popen(['dbus-daemon', '--nofork', '--config-file=' + S + '/bus.conf']); os.environ['DBUS_SESSION_BUS_ADDRESS'] = f'unix:path={S}/bus'
weston = subprocess.Popen(['weston', '--backend=headless', '--width=1280', '--height=900', '--socket=test', '--idle-time=0'], stdout=open(S + '/weston.log', 'w'), stderr=subprocess.STDOUT)
for _ in range(200):
    if os.path.exists(S + '/run/test'): break
    time.sleep(.05)
pc = Device('Workbench', '10.9.0.1', kind='pc', desktop=True)
HOME = os.environ['HOME'] = pc.dir  # so that folders read as the user would see them
sys.path.insert(0, ROOT + '/pc/window')
import app as A
from gi.repository import GLib, Graphene, Gtk
OUT = ROOT + '/pc/window/pictures'; os.makedirs(OUT, exist_ok=True)
loop = GLib.MainContext.default(); bad = []; good = 0


def run(secs=.15):
    t = time.time()
    while time.time() - t < secs: loop.iteration(False) or time.sleep(.005)
def until(what, f, secs=12):
    t = time.time()
    while time.time() - t < secs:
        run(.05)
        try:
            if f(): return check(what, True)
        except (AttributeError, IndexError, KeyError, StopIteration, OSError, ValueError): pass
    check(what, False)
def check(what, ok):
    if ok: global good; good += 1
    else: print('FAIL', what, '::', words()[:500], flush=True)
    if not ok: bad.append(what); shot('fail-' + str(len(bad)))
def shot(name, tries=5):
    run(.5); w = app.win; p = Gtk.WidgetPaintable.new(w); s = Gtk.Snapshot(); W, H = w.get_width(), w.get_height()
    p.snapshot(s, W, H); n = s.to_node()
    if n is None and tries: return shot(name, tries - 1)  # just being drawn anew
    if not w.get_native().get_renderer(): return  # closed already
    w.get_native().get_renderer().render_texture(n, Graphene.Rect().init(0, 0, W, H)).save_to_png(f'{OUT}/{name}.png')
def tree():
    if not os.environ.get('TREE'): return
    def walk(x, d=0):
        ok, r = x.compute_bounds(app.win); print('  ' * d, type(x).__name__, x.get_css_classes()[:3], [int(v) for v in (r.get_x(), r.get_y(), r.get_width(), r.get_height())], x.get_vexpand(), x.measure(1, x.get_width())[:2])
        k = x.get_first_child()
        while k and d < 6: walk(k, d + 1); k = k.get_next_sibling()
    walk(app.win.layers['pair'])
    sys.stdout.flush(); os._exit(0)
def words(w=None):
    o = []
    def walk(x):
        if isinstance(x, Gtk.Label): o.append(x.get_label())
        if isinstance(x, Gtk.Editable) and isinstance(x, Gtk.Entry): o.append(x.get_text())
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(w or app.win); return ' | '.join(o)
def has(*t): return all(x in words() for x in t)
def click(name):
    b = app.win.find('do-' + name)
    assert b and b.get_mapped() and b.get_sensitive(), f'no button {name}: {words()[:600]}'
    b.emit('clicked'); run()
def write(name, t): e = app.win.find('do-' + name); e.set_text(t); run(.05)
def problems(where):
    """Too small to hit, or cut off at the edge. On a busy PC a new page is there some time before it is laid out: until then nothing has a height."""
    w = app.win; W = w.get_width()
    def flat(x):
        k = x.get_first_child()
        while k:
            if isinstance(k, (Gtk.Button, Gtk.Entry)) and k.get_mapped() and k.compute_bounds(w)[1].get_height() < 1 or flat(k): return True
            k = k.get_next_sibling()
    t = time.time()
    while flat(w.over) and time.time() - t < 10: run(.05)
    if time.time() - t > 1: print(f'    {where}: laid out after {time.time() - t:.1f} s')
    def walk(x):
        if isinstance(x, (Gtk.Button, Gtk.Entry)) and x.get_mapped():
            ok, r = x.compute_bounds(w)
            if r.get_height() < 47.5 or r.get_width() < 47.5: bad.append(f'{where}: {x.get_name()} only {r.get_width():.0f}x{r.get_height():.0f}')
            if r.get_x() < 0 or r.get_x() + r.get_width() > W + 1: bad.append(f'{where}: {x.get_name()} sticks out')
        k = x.get_first_child()
        while k: walk(k); k = k.get_next_sibling()
    walk(w.over)  # the title bar belongs to the desktop
status = lambda: json.load(open(S + '/status/connect.json'))

app = A.App(socket=pc.sock); app.register(None); app.activate()
try:
    until('window is there', lambda: app.win.s and has('Your phone is not here yet')); shot('01-no-device')
    until('status file: nothing added', lambda: status()['line'] == 'No phone added yet', 8)
    # ---- pairing
    click('add'); until('code', lambda: app.win.code); shot('02-code'); tree(); problems('code')
    open('/mnt/qr.txt', 'w').write(app.win.code + '\n' + '\n'.join(''.join('#' if c else '.' for c in r) for r in A.qr.make(app.win.code)))
    phone = Device('Pocket', '10.9.0.2', kind='phone', java=bool(os.environ.get('PHONE_CP')))
    # ---- the app itself for a phone that has nothing yet
    A.APK = '/mnt/app.apk'; open(A.APK, 'wb').write(os.urandom(3_000_000))
    with net.Inside(pc): click('get-app')
    url = app.win.gift.url; get = lambda u, *a: subprocess.run(['nsenter', '-t', str(phone.ns), '-n', 'curl', '-s', '-m', '5', '-w', '%{http_code}', '-o', '/mnt/got', *a, u], capture_output=True, text=True).stdout
    check('address of the PC in its network', url.startswith('http://10.9.0.1:')); shot('30-get-the-app'); problems('get the app')
    check('nothing else is given', get(url.rsplit('/', 1)[0] + '/') == '404' and get(url.replace('PC-Interlink.apk', '../../../etc/passwd'), '--path-as-is') == '404' and not app.win.gift.got)
    check('the phone gets it whole', get(url) == '200' and open('/mnt/got', 'rb').read() == open(A.APK, 'rb').read()); until('and the PC says so', lambda: has('The app is on your phone'))
    click('have-app'); run(.6); check('closed afterwards', get(url) == '000'); until('the other code again', lambda: has('Point your phone’s camera at this'))
    e = phone.watch(); phone.ask('join', code=app.win.code)
    until('words', lambda: has('Same words on both?'))
    while (x := json.loads(e.readline())).get('step') != 'words': pass
    check('same words on both sides', has(*x['words'])); shot('03-words')
    click('differ'); until('said no: nothing linked, new code', lambda: has('You said the words differ', 'Here is a new code')); check('nothing stored', not pc.status()['peers']); shot('04-words-differ')
    run(.5); phone.ask('join', code=app.win.code); until('words again', lambda: has('Same words on both?')); click('same'); check('waits for the phone', has('Now say yes on the phone too')); phone.ask('answer', yes=True)
    until('names', lambda: app.win.pairing['step'] == 3 and has('What do you call them?', 'Pocket')); shot('05-names')
    write('name-peer', 'Pocket phone <b>&'); click('peer-pic-phone'); check('typed name stays when a picture is picked', has('Pocket phone <b>&')); write('name-peer', 'Pocket'); click('paired')
    until('connected', lambda: has('Connected', 'Drop files for Pocket')); phone.ask('say', peer=pc.fp_, msg={'t': 'battery', 'pct': 82, 'charging': False}); until('battery', lambda: has('battery 82 %'))
    # ---- files
    def make(d, n, size): p = d.dir + '/out'; os.makedirs(p, exist_ok=True); p += '/' + n; open(p, 'wb').write(os.urandom(size)); return p
    phone.send(pc, make(phone, 'harbour-walk.jpg', 3_100_000)); until('told where it went', lambda: has('harbour-walk.jpg went to Downloads / Pocket')); shot('06-arrived')
    f = make(pc, 'shelf-plan.pdf', 420_000); app.win.send(app.win.peer(), [f]); until('delivered', lambda: has('shelf-plan.pdf is on Pocket'))
    app.win.send(app.win.peer(), [pc.dir]); run(); check('folder refused kindly', has('Folders cannot be sent yet'))
    deck = Device('Couch Deck', '10.9.0.3', kind='deck'); click('go-settings'); click('add'); until('code', lambda: app.win.code); deck.ask('join', code=app.win.code)
    until('words for the second device', lambda: has('Same words on both?')); click('same'); deck.ask('answer', yes=True); until('names', lambda: app.win.pairing['step'] == 3 and app.win.find('do-peer-pic-handheld')); click('peer-pic-handheld'); click('paired')
    until('both there', lambda: has('Pocket', 'Couch Deck') and len([p for p in app.win.peers() if p['state'] == 'on']) == 2); deck.send(pc, make(deck, 'level-04-save.zip', 12_000_00)); until('from the second', lambda: has('level-04-save.zip'))
    app.win._layer('toast', None); shot('07-home'); problems('home')
    until('status: counts only', lambda: status()['line'] == '2 devices connected' and status()['state'] == 'ok', 8)
    click('go-files'); check('list says where', has('harbour-walk.jpg', 'Went to', 'Downloads / Pocket', 'Sent to Pocket', 'Delivered')); shot('08-files'); problems('files')
    click('filter-in'); check('filter', not has('shelf-plan.pdf') and has('harbour-walk.jpg')); click('filter-all')
    fp = phone.fp_[:8]; click('folder-' + fp); shot('09-change-folder'); problems('folder'); click('to-0'); until('new folder', lambda: pc.peer(phone)['folder'].endswith('/Pictures/Pocket')); click('close-2')
    phone.send(pc, make(phone, 'kitchen.jpg', 5000)); until('next one goes there', lambda: has('kitchen.jpg went to Pictures / Pocket')); check('really', os.path.exists(pc.dir + '/Pictures/Pocket/kitchen.jpg'))
    os.remove(pc.dir + '/Pictures/Pocket/kitchen.jpg'); click('go-home'); click('go-files'); check('honest when it was moved', has('Moved or deleted since'))
    # ---- on the way, asleep, waiting
    app.win.set(pick=phone.fp_); pc.slow(2); app.win.send(app.win.peer(), [make(pc, 'rain-on-tent.mp4', 30_000_000)]); until('on its way', lambda: app.win.bars and has(' of 30 MB')); run(1); app.win._layer('toast', None); shot('10-on-the-way')
    until('status: busy', lambda: (lambda s: s['state'] == 'busy' and s['line'] == '1 file on the way' and 0 < s['progress'] < 1)(status()), 9)
    click('go-home'); run(.5); shot('11-home-on-the-way')
    phone.freeze(True); until('asleep, and the page stays with this device', lambda: has('Pocket is probably asleep')); run(1); shot('12-home-asleep'); click('go-connection'); check('says what helps', has('Pick up Pocket and unlock it', '1 file waits')); shot('13-connection-trouble'); problems('trouble')
    click('reconnect'); check('button answers at once', has('Connecting …')); phone.freeze(False); pc.slow(0); until('back by itself, file whole', lambda: phone.status()['past'] and any(p['name'] == 'rain-on-tent.mp4' and p['ok'] for p in phone.status()['past']), 20)
    until('connected', lambda: has('Connected')); app.win._layer('toast', None); shot('14-connection'); problems('connection')
    click('keep-hour'); until('hour, on both', lambda: has('Turns itself off in 60 minutes') and phone.peer(pc)['keep'] == 'hour'); phone.ask('keep', peer=pc.fp_, mode='always'); run(1.2); phone.ask('keep', peer=pc.fp_, mode='always'); until('changed on the phone, seen here', lambda: has('Stays on until you turn it off'))
    click('off'); until('off', lambda: has('You turned the line off', 'Turn on again')); shot('15-turned-off'); click('reconnect'); until('on again', lambda: has('Connected') and pc.on(phone))
    # ---- names from either side
    click('go-settings'); app.win._layer('toast', None); shot('16-settings'); problems('settings'); click('rename-' + fp); run(.3); shot('17-rename'); write('name', 'Trail phone'); phone.ask('say', peer=pc.fp_, msg={'t': 'battery', 'pct': 81}); run(.5)
    check('typing is not disturbed by news', app.win.find('do-name').get_text() == 'Trail phone'); click('save'); until('renamed there too', lambda: phone.status()['me']['name'] == 'Trail phone' and has('Trail phone'))
    phone.ask('rename', peer=pc.fp_, name='Desk'); until('renamed from the phone', lambda: has('Desk')); phone.ask('rename', name='Pocket'); until('phone renames itself', lambda: has('Notifications from Pocket'))
    click('rename-me'); write('name', '   '); click('save'); check('an empty name changes nothing', pc.status()['me']['name'] == 'Desk')
    # ---- notifications
    # ---- text messages
    click('go-messages'); check('texts off at first', has('Text messages are off')); shot('31-texts-off'); problems('texts off'); click('texts-on'); until('asks the phone', lambda: has('Waiting for the texts')); N = int(time.time())
    def heard(t):
        run(.6)
        while True:
            x = json.loads(e.readline())
            if x.get('ev') == 'msg' and x['msg']['t'] == t: return x['msg']
    tx = lambda **m: phone.ask('say', peer=pc.fp_, msg=m); th = lambda id, who, last, at, **k: {'id': id, 'who': who, 'last': last, 'at': at, 'me': False, 'new': False, 'answer': True, **k}
    tx(t='texts', state='off'); until('says what to do', lambda: has('Now turn them on in Pocket too'))
    L = [th('7', 'Ines', 'Great! Can you bring it on Saturday?', N - 4000, new=True), th('8', 'Garage Holm', 'Your bike is ready. We are open until 18:00.', N - 9000), th('9', 'PARCELS', 'Your code is 4711', N - 90000, answer=False)]; tx(t='texts', state='ready', list=L)
    until('list', lambda: has('Garage Holm')); check('asks for the first', heard('texts_open')['id'] == '7'); M = [{'id': str(i), 'at': N - 9000 + i, 'text': f'older {i}', 'me': i % 3 == 0} for i in range(20)] + [{'id': '100', 'at': N - 5000, 'text': 'Did you find the long ladder?', 'me': False}, {'id': '101', 'at': N - 4500, 'text': 'Yes, it was behind the <b>shed</b> & dry.', 'me': True}, {'id': '102', 'at': N - 4000, 'text': L[0]['last'], 'me': False}]
    tx(t='talk', id='7', list=M, more=True); until('bubbles', lambda: has('behind the <b>shed</b> & dry.')); app.win._layer('toast', None); shot('32-texts'); problems('texts')
    def in_sight(t):
        def walk(w):
            if isinstance(w, Gtk.Label) and w.get_label() == t and w.has_css_class('bub'): ok, r = w.compute_bounds(app.win); return 100 < r.get_y() < app.win.find('do-reply').compute_bounds(app.win)[1].get_y()
            k = w.get_first_child()
            while k:
                if (x := walk(k)) is not None: return x
                k = k.get_next_sibling()
        return walk(app.win)
    check('the newest is in sight, not the oldest', in_sight(L[0]['last']) and not in_sight('older 0'))
    click('older'); q = heard('texts_open'); check('older ones', q['before'] == M[0]['at']); tx(t='talk', id='7', before=q['before'], list=[{'id': '1', 'at': N - 99999, 'text': 'the very first', 'me': False}], more=False); until('joined', lambda: has('the very first', 'long ladder') and not app.win.find('do-older'))
    write('reply', 'On Sat'); tx(t='texts', state='ready', list=[dict(L[0], last='Or Sunday?', at=N), *L[1:]]); check('reads again', heard('texts_open')['id'] == '7'); tx(t='talk', id='7', list=M + [{'id': '103', 'at': N, 'text': 'Or Sunday?', 'me': False}], more=True); until('the new one', lambda: has('Or Sunday?')); check('half an answer stays', app.win.find('do-reply').get_text() == 'On Sat')
    write('reply', 'Saturday is fine'); click('reply-send'); g = heard('text_send'); check('goes to the phone', (g['id'], g['text']) == ('7', 'Saturday is fine') and has('On its way') and app.win.find('do-reply').get_text() == '')
    tx(t='text_sent', ref=g['ref'], state='failed', why='signal'); until('honest', lambda: has('Not sent. The phone has no signal')); until('what was just written is in sight', lambda: in_sight('Saturday is fine'), 3); shot('33-text-failed'); problems('text failed'); click('again-0'); g2 = heard('text_send'); check('a new order', g2['ref'] != g['ref']); tx(t='text_sent', ref=g2['ref'], state='sent'); heard('texts_open'); tx(t='talk', id='7', list=M + [{'id': '104', 'at': N + 1, 'text': 'Saturday is fine', 'me': True}], more=True); until('sent', lambda: not has('On its way') and words().count('Saturday is fine') == 1)
    click('talk-2'); check('cannot be answered', has('cannot be answered from here') and not app.win.find('do-reply'))
    phone.stop(); until('gone with the phone', lambda: has('Not connected') and not has('Ines') and not app.win.talks); phone.start(); e = phone.watch(); until('line', lambda: pc.on(phone))
    left = subprocess.run(['grep', '-rlE', 'long ladder|Garage Holm|Saturday is fine', S, pc.dir], capture_output=True, text=True).stdout; check('no text in any file of the PC ' + left, not left)
    click('texts'); until('off', lambda: has('Text messages are off')); click('inbox-notes'); check('off at first', has('Notifications are off')); shot('18-messages-off'); click('notes-on'); until('on', lambda: has('Nothing new.')); note = lambda **m: phone.ask('say', peer=pc.fp_, msg={'t': 'note', **m})
    note(id='a', app='Calendar', title='Dentist', text='Tomorrow at 9:30'); note(id='b', app='Parcel Post', title='Arriving today', text='Between 15:00 and 17:00.'); note(id='c', app='Chatterbox', title='Mira <i>', text='The tickets are here, look!', answer=True)
    until('shown', lambda: has('Mira <i>', 'Dentist', 'Chatterbox')); shot('19-messages'); problems('messages')
    w = phone.watch(); click('answer-0'); write('answer-text', 'On my way'); note(id='d', app='Weather', title='Rain', text='soon'); run(.4); check('answer is not lost when news come', app.win.find('do-answer-text').get_text() == 'On my way'); click('answer-send')
    if phone.java:
        while (x := json.loads(w.readline())).get('ev') != 'note_answer': pass
        check('answer arrives', x['id'] == 'c' and x['text'] == 'On my way')
    until('the late one is there now', lambda: has('Rain')); click('gone-0'); check('cleared', not has('Rain'))
    # ---- small things
    click('go-home'); click('ring'); until('ring', lambda: has('Stop ringing')); click('ring'); app.win.get_clipboard().set('copied words'); run(.3); click('clip'); until('copied text', lambda: has('Sent to Pocket') or has('There is no copied text'))
    phone.ask('say', peer=pc.fp_, msg={'t': 'clip', 'text': 'x'}); until('from the phone', lambda: has('Copied text from Pocket'))
    small = pc.dir + '/small'; os.mkdir(small); net.sh(f'mount -t tmpfs -o size=2m t {small}'); pc.ask('folder', peer=phone.fp_, path=small); big = phone.send(pc, make(phone, 'too-big.bin', 9_000_000)); until('full disk said', lambda: has('too-big.bin: Not enough room on this PC')); phone.ask('cancel', id=big)
    deck.fp_; deck.stop(); gone = make(pc, 'gone.txt', 50); app.win.pick = deck.fp_; until('deck is away', lambda: not pc.on(deck)); app.win.send(next(p for p in app.win.peers() if p['fp'] == deck.fp_), [gone]); until('waits', lambda: has('Goes by itself once Couch Deck is there')); os.remove(gone); deck.start(); until('problem named', lambda: has('gone.txt: The file is not here any more')); click('go-files'); check('with a way out', has('The file is not here any more', 'Try again')); shot('20-problem')
    until('status: look', lambda: status()['state'] == 'look' and status()['line'] == '1 file could not be sent', 9); click('cancel-' + app.win.s['outs'][0]['id'][:6]); until('gone', lambda: not app.win.s['outs'])
    for d in (S + '/status/connect.json',): check('status names nobody', not any(n in open(d).read() for n in ('Pocket', 'Deck', 'Desk', 'gone', '10.9')))
    # ---- light, small window
    click('go-settings'); click('theme-light'); app.win._layer('toast', None); shot('21-settings-light'); click('go-home'); shot('22-home-light'); click('go-files'); shot('23-files-light'); check('remembered', json.load(open(S + '/config/' + A.APP['id'] + '/window.json'))['theme'] == 'light'); click('go-settings'); click('theme-dark')
    app.win.set_default_size(980, 640); run(.5)
    for p in A.PAGES: app.show_page(p); run(.3); problems(f'{p}, small window'); shot('24-small-' + p) if p in ('home', 'connection') else None
    # ---- --open
    for page, want in (('files', 'files'), ('connection', 'connection'), ('nonsense', 'home'), ('', 'home'), ('../../etc', 'home'), ('A' * 5000, 'home'), ('files\n', 'home'), ('pair', 'home'), ('-', 'home'), ('settings', 'settings')):
        app.show_page(page); check(f'--open {page[:12]!r}', app.win.page == want and not app.win.pairing)
    r = subprocess.run([sys.executable, '-c', f'import sys; sys.path.insert(0, {ROOT + "/pc/window"!r}); import app; app.GLib.set_prgname(app.APP["id"]); sys.exit(app.App().run(["x", "--open", "messages"]))'], timeout=None) if False else subprocess.Popen([sys.executable, ROOT + '/pc/window/app.py', '--open', 'messages'])
    until('a second start brings the page to the open window', lambda: app.win.page == 'messages'); until('and ends', lambda: r.poll() == 0)
    app.win.add(); app.show_page('files'); check('--open leaves an open question open', app.win.pairing); app.win.leave_pairing()
    # ---- the status folder makes trouble
    st = app.win.status
    def tick(): st.at = 0; st.last = None; return st.tick(app.win.s, {})
    import shutil; shutil.rmtree(S + '/status'); check('status folder missing: made again', tick() and status()['app'] == 'connect')
    shutil.rmtree(S + '/status'); open(S + '/status', 'w').close(); check('a file in its place: no harm', tick() is False); os.remove(S + '/status'); os.mkdir(S + '/status'); net.sh(f'mount -t tmpfs -o ro t {S}/status'); check('write-protected: no harm', tick() is False); net.sh(f'umount {S}/status')
    s0 = {'peers': [{'state': 'on', 'why': None}], 'outs': []}; st.at, st.last = 0, None; mv = {'a': {'size': 100, 'at': 50}}
    check('pace: at most every 5 s, busy at least every 2 min, quiet otherwise', [st.tick(s0, {}, 1000), st.tick(s0, mv, 1002), st.tick(s0, mv, 1005), st.tick(s0, mv, 1100), st.tick(s0, mv, 1116), st.tick(s0, {}, 1122), st.tick(s0, {}, 9999)] == [True, False, True, False, True, True, False])
    lines = [A.Status.tick.__globals__['words'](a, b)[0] for a in (None, {'peers': [], 'outs': []}, s0, {'peers': s0['peers'], 'outs': [{'problem': None}] * 3}, {'peers': s0['peers'], 'outs': [{'problem': 'x'}]}, {'peers': [{'state': 'off', 'why': 'not_paired'}], 'outs': []}, {'peers': [{'state': 'off', 'why': None}], 'outs': []}) for b in ({}, mv)]
    check('sentences are short', all(len(l) <= 80 for l in lines)); print('   ', sorted(set(lines)))
    # ---- the remote, against a pretend desktop
    wait('line', lambda: pc.on(phone)); app.show_page('remote'); app.win.set(pick=phone.fp_); say = lambda **m: phone.ask('say', peer=pc.fp_, msg=m); app.win._layer('toast', None)
    check('both switches off at first', not pc.peer(phone)['may_control'] and not pc.peer(phone)['may_power']); shot('26-remote'); problems('remote')
    until('brightness', lambda: has('Dim for the night') and app.win.dimmer.get_value() == 80); check('looking changes nothing', not pc.told('ddc'))
    app.win.dimmer.emit('change-value', A.Gtk.ScrollType.JUMP, 45.0); app.win.dimmer.emit('change-value', A.Gtk.ScrollType.JUMP, 2.0); until('the last one counts, not below 5', lambda: pc.told('ddc') and pc.told('ddc')[-1][1] == 'setvcp 10 5'); until('read back', lambda: app.win.dimmer.get_value() == 5, 6)
    pc.ask('light', set=60); until('follows', lambda: app.win.dimmer.get_value() == 60 and has('60 %') and has('Dim for the night')); click('night'); until('dimmed', lambda: has('Back as before') and has('10 %')); shot('26-remote-dimmed'); click('night'); until('as before', lambda: has('Dim for the night') and has('60 %'))
    open(pc.dir + '/desk/light.no', 'w').write('Display not found'); pc.ask('light'); until('says why not', lambda: has('No screen here lets')); shot('26-remote-no-monitor'); os.remove(pc.dir + '/desk/light.no'); click('light-again'); until('there again', lambda: has('Dim for the night'))
    pc.set('portal', 1); click('control'); until('told no', lambda: has('Your system was told no')); shot('27-remote-no'); pc.set('portal', 'wait'); click('ask-again'); until('asking', lambda: has('Your system is asking right now')); shot('28-remote-asking')
    click('power'); until('allowed', lambda: pc.peer(phone)['may_power'])
    say(t='power', do='off'); until('counts down here too', lambda: has('Pocket turns this PC off in')); shot('29-countdown'); problems('countdown'); click('undo'); until('undone', lambda: has('This PC stays on') and not has('turns this PC off in')); run(5.5); check('nothing was turned off', not pc.told('PowerOff'))
    click('power'); until('off again', lambda: not pc.peer(phone)['may_power'])
    # ---- every switch there is: flipped, and still so after the window and the background program were started anew
    pc.set('portal', 0); pc.ask('light', set=60); S_ = A.look.Switch
    def switches():
        o = {}
        for page in A.PAGES:
            app.show_page(page); run(.2)
            def walk(w):
                if isinstance(w, S_): o[w.get_name()[3:]] = (page, w.on)
                k = w.get_first_child()
                while k: walk(k); k = k.get_next_sibling()
            walk(app.win.over)
        return o
    def anew():
        app.win.close(); run(.3); app.win = None; pc.stop(); pc.start(); app.activate(); until('window again', lambda: app.win.s and pc.on(phone) and app.win.peer()); app.win.set(pick=phone.fp_); run(.3)
    first = switches(); fp = phone.fp_[:8]; print('    switches:', ', '.join(sorted(k.split('-')[0] for k in first)))
    check('all known switches are there', {k.split('-')[0] for k in first} >= {'tell', 'stay', 'texts', 'notes', 'control', 'power'})
    for turn in ('flipped', 'and back'):
        now = switches()
        for k, (page, on) in now.items():
            app.show_page(page); run(.2)
            if k not in ('switch', 'autostart') and app.win.find('do-' + k) and isinstance(app.win.find('do-' + k), S_) and app.win.find('do-' + k).on == on: click(k); run(.3)
        want = {k: not on if k not in ('switch', 'autostart') else on for k, (page, on) in now.items()}; anew(); got = {k: False for k in want} | {k: on for k, (page, on) in switches().items()}  # on the page Messages one that is off is a button
        check(f'every switch {turn}, and kept: ' + str({k: (v, got.get(k)) for k, v in want.items() if got.get(k) != v}), all(got.get(k) == v for k, v in want.items()))
    # off means off, here as well as for the phone; "start with the computer" is one file; the button for GNOME only where it can be
    app.show_page('settings'); check('no button offered where there is no GNOME', not app.win.find('do-panel')); click('switch'); until('off', lambda: pc.status()['on'] is False); app.show_page('home'); until('the page says so', lambda: has('PC Interlink is switched off')); until('the phone knows why', lambda: phone.peer(pc)['why'] == 'off_there'); shot('switched-off'); problems('switched off')
    for p in ('connection', 'messages', 'remote'): app.show_page(p); check('off on ' + p, has('PC Interlink is switched off'))
    app.show_page('files'); check('files can still be looked at', not has('PC Interlink is switched off')); app.show_page('home'); click('switch-on'); until('on again', lambda: pc.on(phone) and not has('PC Interlink is switched off'))
    own, A.autostart = A.autostart, lambda file=True: own() if file else '/odd "$place"/100%/pcinterlinkd'; app.show_page('settings'); f = own(); check('not with the computer at first', not os.path.exists(f) and f.startswith(S)); click('autostart'); run(.2)
    from gi.repository import GLib as G_; k = G_.KeyFile(); k.load_from_file(f, 0); check('the entry names the program, letter by letter', G_.shell_parse_argv(k.get_string('Desktop Entry', 'Exec').replace('%%', '%'))[1] == ['/odd "$place"/100%/pcinterlinkd']); shot('settings-computer'); click('autostart'); run(.2); check('and off again', not os.path.exists(f)); A.autostart = own
    app.pick_for('f' * 64); run(.2); check('an unknown device opens nothing', app.win.page == 'settings')
    chosen = []; was = app.win.choose; app.win.choose = lambda: chosen.append(app.win.pick); app.pick_for(phone.fp_); run(.2); check('from the panel: the question which files, for that device', chosen == [phone.fp_] and app.win.page == 'files'); app.win.choose = was
    # other programs of this user: refused, allowed, seen
    app.show_page('settings'); check('other programs may do nothing at first', 'error' in pc.ask('program_notice', by='PC Print', peer=phone.fp_, title='x', text='') and not app.win.find('do-programs').on)
    click('programs'); until('allowed', lambda: pc.status()['programs']); pc.ask('program_send', by='PC Print', peer=phone.fp_, path=make(pc, 'label.pdf', 10)); pc.ask('program_notice', by='backup', peer=phone.fp_, title='Done', text='')
    until('the list says who sent what to whom', lambda: has('PC Print: label.pdf to Pocket', 'backup: a notice to Pocket')); problems('other programs'); run(1); app.win._layer('toast', None); run(.3); v = app.win.scroll.get_vadjustment(); v.set_value(v.get_upper()); shot('settings-programs'); click('programs'); until('and off', lambda: not pc.status()['programs'])
    for k in ('hour', 'always', 'home'): app.show_page('connection'); click('keep-' + k); run(.1)
    for k in ('home', 'always'): click('keep-' + k)
    app.show_page('settings'); click('theme-light'); click('folder-' + fp); click('to-1'); run(.3); f = pc.peer(phone)['folder']; anew()
    check('how long, the same on both', pc.peer(phone)['keep'] == 'always' and phone.peer(pc)['keep'] == 'always'); check('folder', pc.peer(phone)['folder'] == f); check('look', app.win.prefs['theme'] == 'light'); app.show_page('settings'); click('theme-dark')
    # what the switches promise
    if app.win.prefs['tell']: click('tell')
    app.win._layer('toast', None); phone.send(pc, make(phone, 'quiet.txt', 10)); until('arrived', lambda: any(x['name'] == 'quiet.txt' for x in pc.status()['past'])); run(.5); check('not a word about it', 'toast' not in app.win.layers)
    click('tell'); phone.send(pc, make(phone, 'loud.txt', 10)); until('now it says so', lambda: has('loud.txt went to')); app.win._layer('toast', None)
    popped = []; was = app.win.desktop; app.win.desktop = lambda *a: popped.append(a[0]); pc.ask('notes', peer=phone.fp_, on=True); app.win.set(inbox='notes', page='messages'); note = lambda i, **k: say(t='note', id=i, app='Post', title='Card ' + i, text='Hello', answer=False, **k)
    note('n1'); note('n2', old=True); until('both are listed', lambda: has('Card n1', 'Card n2')); check('only the new one pops up', popped == ['Post: Card n1'])
    phone.stop(); until('gone with the phone', lambda: not has('Card n1')); phone.start(); until('line', lambda: pc.on(phone) and phone.on(pc)); note('n1', old=True); until('there again', lambda: has('Card n1')); check('without popping up again', len(popped) == 1)
    say(t='note_gone', id='n1'); until('taken back', lambda: not has('Card n1')); app.win.desktop = was; pc.ask('notes', peer=phone.fp_, on=False)
    # "stay connected when this window is closed", with the real programs
    two = S + '/two'; os.makedirs(two + '/run', mode=0o700); os.makedirs(two + '/config/' + A.APP['id']); env2 = {**os.environ, 'XDG_RUNTIME_DIR': two + '/run', 'XDG_CONFIG_HOME': two + '/config', 'XDG_DATA_HOME': two + '/data', 'WAYLAND_DISPLAY': S + '/run/test', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/none', 'PCINTERLINKD': net.PC_BIN}
    import socket as so
    def lives():
        c = so.socket(so.AF_UNIX); c.settimeout(2)
        try: c.connect(f'{two}/run/{A.APP["id"]}.sock'); return True
        except OSError: return False
        finally: c.close()
    for turn, stay, after in (('on', True, True), ('off again in a later window', False, False), ('off from the start', False, False)):
        json.dump({'stay': stay}, open(f'{two}/config/{A.APP["id"]}/window.json', 'w')); w = subprocess.Popen([sys.executable, ROOT + '/pc/window/app.py'], env=env2, stderr=subprocess.DEVNULL)
        until('it runs', lives); run(1.5); w.terminate(); until('window closed', lambda: w.poll() is not None); run(1); check(f'stay connected, {turn}', lives() == after)
    # ---- a start without the background program: a plain sentence after some seconds, and a way on
    bare = S + '/bare'; os.makedirs(bare); C = A.Client; real = (app.win.c, app.win.s)
    def start(program, kind=0o755):
        f = bare + '/pcinterlinkd'; os.path.exists(f) and os.remove(f)
        if program: open(f, 'w').write(program); os.chmod(f, kind)
        app.win.c = C(bare + '/sock', f, A.APP['version'], lambda: False, app.win.on_state, lambda e: None); app.win.on_state(None); until('first only a moment', lambda: has('One moment …'), 3); return f
    for what, program, kind, says in (('missing', None, 0, ('pcinterlinkd, is missing', 'install.sh')), ('broken', '#!/bin/sh\necho "libfoo.so.9: not found" >&2; exit 127\n', 0o755, ('does not start', 'libfoo.so.9: not found')), ('not allowed', 'x', 0o644, ('does not start', 'Permission denied')), ('silent', '#!/bin/sh\nexec sleep 99\n', 0o755, ('has started but cannot be reached',))):
        f = start(program, kind); until('no program, ' + what, lambda: has(*says)); check('a button', app.win.find('do-once-more')); problems('no program'); what == 'broken' and shot('no-program')
        if what != 'silent': app.win.c.close(False)
    os.remove(f); open(f, 'w').write(f'#!/bin/sh\nexec {net.PC_BIN} --dir {bare}/d --downloads {bare} --port 0 --no-mdns "$@"\n'); os.chmod(f, 0o755); click('once-more'); until('there it is', lambda: app.win.s and not has('One moment …'))
    pid = app.win.c.child.pid; os.kill(pid, 19); app.win.c.state = None; app.win.c.since -= 9; app.win.on_state(None); until('runs but does not answer', lambda: has('does not answer')); click('once-more'); until('a new one', lambda: app.win.s and app.win.c.child.pid != pid); app.win.c.close(False)
    app.win.c, s = real; app.win.on_state(s)
    # ---- after an update: the older background program goes by itself, but not in the middle of a file
    OLD = ROOT + '/out/old/pc/target/debug/pcinterlinkd'
    if os.path.exists(OLD):
        def inside(**k):
            c = so.socket(so.AF_UNIX); c.settimeout(5); c.connect(f'{two}/run/{A.APP["id"]}.sock'); c.sendall((json.dumps({'n': 1, **k}) + '\n').encode()); f = c.makefile()
            while True:
                v = json.loads(f.readline())
                if v.get('n') == 1: c.close(); return v['is']
        conf = f'{two}/config/{A.APP["id"]}/window.json'; log = open(S + '/old.txt', 'w')
        for stay in (True, False):
            old = subprocess.Popen([OLD, '--socket', f'{two}/run/{A.APP["id"]}.sock', '--no-mdns', '--port', '47190'], env=env2, stderr=log); until('the old one runs', lives); check('it says no version', 'version' not in inside(do='status')); me = inside(do='status')['me']['fp']
            json.dump({'stay': stay}, open(conf, 'w')); w = subprocess.Popen([sys.executable, ROOT + '/pc/window/app.py'], env=env2, stderr=subprocess.DEVNULL)
            until('the old one went', lambda: old.poll() is not None); until('the new one came', lambda: lives() and inside(do='status').get('version') == A.APP['version'], 20); check('the same PC', inside(do='status')['me']['fp'] == me)
            run(1.5); w.terminate(); until('window closed', lambda: w.poll() is not None); run(1); check(f'after the update, stay connected {"on" if stay else "off"}', lives() == stay)
            if stay: inside(do='quit'); until('ended', lambda: not lives())
    c = app.win.c; kills = []; real = A.os.kill; A.os.kill = lambda *a: kills.append(a); was, c.version = c.version, '99.0.0'; prog, c.program = c.program, c.program or 'x'
    pc.slow(1); pc.send(phone, make(pc, 'long.bin', 6_000_000)); until('on the way', lambda: app.win.moving); run(1.5); check('no restart while a file moves', app.win.moving and not kills)
    until('restart after it', lambda: kills, 30); pc.slow(0); check('the file is there', any(x['name'] == 'long.bin' and x['ok'] for x in pc.status()['past'])); run(1.5); check('only once', len(kills) == 1 and kills[0][0] == pc.proc.pid)
    A.os.kill, c.version, c.program = real, was, prog
    app.show_page('settings'); check('the version in the settings', has(A.APP['name'] + ' ' + A.APP['version']))
    # ---- a newer phone app for a linked phone
    def hello(app): phone.ask('say', peer=pc.fp_, msg={'t': 'hello', 'v': 1, 'name': 'Pocket', 'kind': 'phone', 'pic': 'phone', 'port': phone.port, **({'app': app} if app else {})}); run(.4)
    ap = '/mnt/next.apk'; open(ap, 'wb').write(os.urandom(2_000_000)); c = app.win.c; M = A.APP['version']; later = '9' + M[1:]; fp = phone.fp_[:8]; real_up = A.release.why_not
    c.do('phone_app', path='', version=''); hello({'version': M, 'own': True}); until('says honestly that there is none', lambda: has(f'Pocket has version {M}', 'No newer app for it on this PC')); app.win._layer('toast', None); shot('35-updates'); problems('updates')
    hello({'version': later, 'own': True}); until('phone is newer', lambda: has(f'newer than this PC’s {M}'))
    hello({'version': '0.1.2', 'own': True}); c.do('phone_app', path=ap, version=M); until('a newer app', lambda: has('New app for Pocket', 'Version ' + M)); app.win._layer('toast', None); shot('36-app-for-phone'); problems('app for the phone')
    check('the phone is told', pc.status()['phone_app'] == M); click('go-home'); check('also on the first page', has('New app for Pocket')); app.win._layer('toast', None); shot('37-app-home'); problems('app on the first page'); click('app-later-' + fp); check('later', not has('New app for Pocket'))
    app.show_page('settings'); click('app-send-' + fp); until('handed over', lambda: any(x['name'] == f'PC-Interlink-{M}.apk' and x['ok'] for x in phone.status()['past']))
    for st, t in (('ready', 'Say yes there'), ('key', 'another signature'), ('refused', 'not installed'), ('broken', 'damaged'), ('failed', 'did not come through')): phone.ask('say', peer=pc.fp_, msg={'t': 'app_state', 'version': M, 'state': st}); until('phone answers ' + st, lambda: has(t))
    n = len(phone.status()['past']); phone.ask('say', peer=pc.fp_, msg={'t': 'app_get'}); until('the phone asks for it', lambda: len(phone.status()['past']) == n + 1)
    open(ap, 'ab').write(b'x'); run(1.1); phone.ask('say', peer=pc.fp_, msg={'t': 'app_get'}); run(1); check('a file that changed is not handed on', len(phone.status()['past']) == n + 1)
    c.do('phone_app', path=ap, version=M); app.win.gave.clear(); hello(None); until('an older app without this', lambda: has('It goes there as a file')); click('app-send-' + fp); until('tells how to open it', lambda: has('Open it there')); c.do('phone_app', path='', version='')
    for bad_ in ('1.2', 'x', '1.2.3;'): c.do('phone_app', path=ap, version=bad_); run(.2); check('no such version', pc.status()['phone_app'] is None)
    # ---- a newer version of this program
    L, LO, SW = A.release.look, A.release.load, A.release.swap; gate = []
    def no(m): raise A.release.No(m)
    check('this copy runs from its source', 'git pull' in (real_up() or '')); A.release.look = lambda v: None; click('up-look'); until('nothing newer', lambda: has('No newer version yet'))
    A.release.look = lambda v: no('GitHub cannot be reached. Is this PC online?'); click('up-look'); until('no network', lambda: has('GitHub cannot be reached'))
    A.release.look = lambda v: {'version': later, 'news': 'New\n• Brightness has a button of its own\n• Updates'}; click('up-look'); until('something newer', lambda: has(f'Version {later} is there', 'button of its own', 'git pull')); check('no button where it cannot work', not app.win.find('do-up-go'))
    A.release.why_not = lambda: None; app.win.draw(True); app.win._layer('toast', None); shot('38-update'); problems('update')
    def slow(v, mine, say, stop):
        for i in range(400):
            if stop(): no('Stopped. Nothing was changed.')
            if gate: return
            say('Loading', .42); time.sleep(.05)
    A.release.load = slow; click('up-go'); until('on its way', lambda: has('Loading …')); run(.5); app.win._layer('toast', None); shot('39-update-loading'); click('up-stop'); until('stopped', lambda: has('Stopped. Nothing was changed.'))
    A.release.swap = lambda: gate.append('swapped') or no('The new version could not be put in place. The one in use stays.'); click('up-look'); until('again', lambda: app.win.find('do-up-go')); app.win.moving['x'] = {'id': 'x', 'in': True, 'peer': '', 'name': 'x', 'size': 1, 'at': 0, 't': 0}; gate.append('through'); click('up-go'); until('waits for files', lambda: has('Ready. It goes on when')); check('not yet', gate == ['through'])
    app.win.moving.pop('x'); until('then it goes on', lambda: has('could not be put in place')); check('swapped once', gate == ['through', 'swapped'])
    asked = []; A.release.look = lambda v: asked.append(1); app.win.prefs['looked'] = 0; run(1.5); check('never by itself', not asked); click('up-daily'); until('once a day, if wanted', lambda: asked); run(2); check('only once', len(asked) == 1); click('up-daily')
    A.release.look, A.release.load, A.release.swap, A.release.why_not = L, LO, SW, real_up; app.win.up['st'] = ''
    # ---- first steps
    app.show_page('settings'); click('first-steps'); steps = json.load(open(ROOT + '/shared/first-steps.json')); check('first steps, all of them', has('First steps', *[x['title'] for x in steps])); shot('34-first-steps'); problems('first steps'); click('close'); check('closed', not has(steps[0]['title']))
    # ---- background program dies, window lives
    pc.kill(); until('says so', lambda: has('One moment')); pc.start(); until('goes on', lambda: app.win.s and not has('One moment'))
    # ---- removing
    app.show_page('settings'); click('rename-' + deck.fp_[:8]); click('forget-' + deck.fp_[:8]); check('asks first', has('Remove Couch Deck?')); shot('25-remove'); check('not yet', len(pc.status()['peers']) == 2); click('forget-yes'); until('removed', lambda: len(pc.status()['peers']) == 1)
    app.win.close(); run(.5); check('status file goes with the window', not os.path.exists(S + '/status/connect.json')); check('a program we did not start keeps running', pc.status())
    # ---- started alone: brings its background program and takes it away again, unless told to let it stay
    env = {**os.environ, 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/none', 'PCINTERLINKD': net.PC_BIN}; sock = f'{S}/run/{A.APP["id"]}.sock'
    def alone(): return subprocess.Popen([sys.executable, ROOT + '/pc/window/app.py', '--open', 'files'], env=env, stderr=subprocess.DEVNULL)
    def there():
        import socket
        s = socket.socket(socket.AF_UNIX)
        try: s.connect(sock); return True
        except OSError: return False
        finally: s.close()
    w = alone(); until('brings its background program', there); run(1); w.terminate(); w.wait(10); until('and ends it', lambda: not there())
    f = S + '/config/' + A.APP['id'] + '/window.json'; v = json.load(open(f)); v['stay'] = True; open(f, 'w').write(json.dumps(v))
    w = alone(); until('again', there); run(1); w.terminate(); w.wait(10); run(1); check('stays when the user wants it', there())
    # ---- the swap itself, with the real window: the new one comes up, or the old one comes back
    import shutil
    M = A.APP['version']; N = '9' + M[1:]; X = S + '/three'; out = X + '/out'; env = {**os.environ, 'XDG_RUNTIME_DIR': S + '/run', 'XDG_CONFIG_HOME': X + '/config', 'XDG_DATA_HOME': X + '/data', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/none'}; env.pop('PCINTERLINKD', None)
    def tree(to, v, break_=False):
        shutil.copytree(ROOT + '/pc/window', to + '/pc/window', ignore=shutil.ignore_patterns('pictures', '__pycache__', 'pcinterlinkd')); shutil.copytree(ROOT + '/shared', to + '/shared')
        t = open(ROOT + '/app.conf').read(); open(to + '/app.conf', 'w').write(t.replace('version=' + M, 'version=' + v)); b = open(net.PC_BIN, 'rb').read(); d = to + '/pc/window/pcinterlinkd'; open(d, 'wb').write(b.replace(b'version=' + M.encode(), b'version=' + v.encode())); os.chmod(d, 0o755)
        if break_: f = to + '/pc/window/app.py'; t = open(f).read(); open(f, 'w').write(t.replace('def main():\n', 'def main():\n    sys.exit(3)\n'))
    def version():
        import socket as so
        c = so.socket(so.AF_UNIX); c.settimeout(5); c.connect(sock); c.sendall(b'{"do": "status"}\n'); v = json.loads(c.makefile().readline())['is']['version']; c.close(); return v
    def windows(): return [int(p) for p in os.listdir('/proc') if p.isdigit() and (lambda b: b'app.py' in b and out.encode() in b)(open(f'/proc/{p}/cmdline', 'rb').read())]
    import signal
    subprocess.run(['pkill', '-f', 'pcinterlinkd --for-window']); until('nothing runs', lambda: not there())
    tree(out + '/app', M); first = subprocess.Popen([sys.executable, out + '/app/pc/window/app.py'], env=env, stderr=subprocess.DEVNULL); until('the old one runs', lambda: there() and version() == M, 20); run(1)
    def swap(v, break_):
        tree(out + '/app.new', v, break_); p = subprocess.Popen([sys.executable, '-c', f'import os, sys; sys.path.insert(0, {out + "/app/pc/window"!r}); import release; os.getpid = lambda: {windows()[0]}; release.swap()'], env=env); p.wait(); os.kill(windows()[0], signal.SIGTERM)
    conf = lambda: A.release.conf(out + '/app/app.conf')['version']
    swap(N, False); until('the new one is up', lambda: there() and version() == N and conf() == N and windows(), 30); until('the old copy is gone', lambda: sorted(os.listdir(out)) == ['app'], 20); first.wait()
    swap(N, True); until('one that does not come up goes, the old one is back', lambda: there() and conf() == N and 'sys.exit(3)' not in open(out + '/app/pc/window/app.py').read() and sorted(os.listdir(out)) == ['app'] and windows(), 40)
    check('told so', b'--update-failed' in open(f'/proc/{windows()[0]}/cmdline', 'rb').read()); os.kill(windows()[0], signal.SIGTERM); run(1)
except Exception:
    import traceback; traceback.print_exc(); bad.append('stopped'); shot('fail-stop'); print(words()[:1500])
finally: weston.kill(); bus.kill()
print(f'all good: {good} checks' if not bad else f'{len(bad)} bad:\n' + '\n'.join(map(str, bad[:40]))); sys.stdout.flush(); os._exit(bool(bad))
