# SPDX-License-Identifier: GPL-3.0-or-later
"""The window's side of the local socket: one JSON object per line, both ways. Starts the background program if it is not there."""
import json, os, signal, subprocess, tempfile, time
from gi.repository import Gio, GLib
import place


class Client:
    """`state` is always the last full answer to "status"; `on_event` hears every event, `on_state` every new state."""
    def __init__(self, path, program, version, engaged, on_state, on_event, extra=()):
        self.path, self.program, self.extra = path, program, list(extra)
        self.version, self.engaged, self.ended, self.looking, self.stir = version, engaged, None, False, 0
        self.on_state, self.on_event = on_state, on_event
        self.state, self.child, self.out, self.waiting, self.n, self.asked, self.closed, self.tries = None, None, None, {}, 0, False, False, 0
        self.since, self.failed, self.said, self.timer = time.monotonic(), '', None, 0
        self.again()

    def again(self):
        self.timer = 0
        if self.closed: return False
        c = Gio.SocketClient()
        c.connect_async(Gio.UnixSocketAddress.new(self.path), None, self._connected)
        return False

    def _connected(self, c, res):
        try: self.conn = c.connect_finish(res)
        except GLib.Error:
            self.tries += 1
            if self.program and (self.child is None or self.child.poll() is not None) and self.tries % 20 == 1:
                if self.child: self._why()
                # the second time its words are kept, to show them: into a file, because a closed pipe would end it later
                self.said = tempfile.TemporaryFile() if self.child else None
                try: self.child = subprocess.Popen([self.program, *self.extra, '--for-window', '--socket', self.path], stdin=subprocess.DEVNULL, stderr=self.said); self.failed = self.failed if self.said else ''
                except OSError as e: self.failed = e.strerror or str(e); print('cannot start the background program:', e)
            self.timer = GLib.timeout_add(100 if self.tries < 50 else 1000, self.again); return
        self.tries, self.stir = 0, time.monotonic()
        self.out = self.conn.get_output_stream(); self.inp = Gio.DataInputStream.new(self.conn.get_input_stream())
        self.ask('watch', then=self._full); self._read()

    def _why(self):
        if self.said:
            self.said.seek(0); l = [x for x in self.said.read(4000).decode(errors='replace').splitlines() if x.strip()]
            if l: self.failed = l[-1].strip()[:200]
    def trouble(self):
        """None while all is well or it is only a moment; else a sentence what is wrong, one what helps, and the program's own words."""
        if self.state or self.closed or time.monotonic() - self.since < 5: return None
        if self.out: return 'The background program runs but does not answer.', 'Press “Try again”. If that does not help, log out and in again.', ''
        if not self.program or not os.path.exists(self.program): return 'The background program, pcinterlinkd, is missing.', 'It belongs to this window and holds the line to your devices. Run install.sh again in the folder PC Interlink came from, or unpack the package once more.', ''
        if self.child is None or self.child.poll() is not None: self._why(); return 'The background program does not start.', 'Press “Try again”. If it stays like this, run install.sh again in the folder PC Interlink came from: it says what is missing.', self.failed
        return 'The background program has started but cannot be reached.', 'Press “Try again”. If that does not help, log out and in again.', self.failed
    def once_more(self):
        """The button. Ends only what this window started itself."""
        self.since = time.monotonic()
        if self.timer: GLib.source_remove(self.timer); self.timer = 0
        if self.child and self.child.poll() is None:
            self.child.terminate()
            try: self.child.wait(2)
            except subprocess.TimeoutExpired: self.child.kill(); self.child.wait()
        if self.out: self.conn.get_socket().shutdown(True, True); return  # reading ends, and that calls again
        self.tries = 0; self.again()

    def _read(self): self.inp.read_line_async(GLib.PRIORITY_DEFAULT, None, self._line)
    def _line(self, inp, res):
        try: line = inp.read_line_finish_utf8(res)[0]
        except GLib.Error: line = None
        if line is None:
            self.out, self.waiting = None, {}
            if not self.closed: self.state = None; self.since = time.monotonic(); self.on_state(None); GLib.timeout_add(300, self.again)
            return
        v = json.loads(line)
        if 'ev' in v:
            if v['ev'] == 'file': self.stir = time.monotonic()
            self.on_event(v)
            if not (v['ev'] == 'file' and v.get('state') == 'moving'): self.refresh()
        elif f := self.waiting.pop(v.get('n'), None): f(v['is'])
        self._read()

    def ask(self, do, then=None, **k):
        if not self.out: return
        self.n += 1
        if then: self.waiting[self.n] = then
        try: self.out.write_all((json.dumps({'do': do, 'n': self.n, **k}) + '\n').encode())
        except GLib.Error: pass

    def do(self, order, then=None, **k): self.ask(order, then, **k); self.refresh()
    def refresh(self):
        """Many events at once cause one question only."""
        if self.asked: return
        self.asked = True
        def go(): self.asked = False; self.ask('status', then=self._full); return False
        GLib.timeout_add(30, go)
    def _full(self, s):
        self.state = s; self.on_state(s)
        if not self.looking and self._older(s): self.looking = True; self._replace()

    # ---- after an update: a background program older than this window goes, and the new one comes
    def _older(self, s):
        number = lambda v: [int(x) for x in v.split('.')]
        return bool(self.program) and number(s.get('version', '0')) < number(self.version)  # the first ones did not say their version

    def _replace(self):
        if self.closed or not self.state or not self._older(self.state): self.looking = False; return False
        on = {p['fp'] for p in self.state['peers'] if p['state'] == 'on'}
        runs = any(x['peer'] in on and not x.get('problem') for x in self.state['outs'] + self.state['ins']) and time.monotonic() - self.stir < 10
        if runs or self.engaged(): GLib.timeout_add(500, self._replace); return False  # first the files that are moving, and no pairing cut off
        self.looking = False
        try:
            c = self.conn.get_socket().get_credentials(); pid = c.get_unix_pid()
            if self.ended not in (None, pid): return False  # the one started instead is no newer: once is enough
            if c.get_unix_user() == os.getuid() and os.path.basename(os.readlink(f'/proc/{pid}/exe')).split(' ')[0] == 'pcinterlinkd':
                if self.ended is None: os.kill(pid, signal.SIGTERM)
                self.ended = pid
        except (GLib.Error, OSError) as e:
            if place.FLATPAK and self.ended is None: self.ended = -1; self.ask('quit', newer=self.version)  # started by an earlier window in walls of its own: not ours to stop, but it listens
            else: print('the older background program stays:', e)
        return False

    def close(self, leave_running):
        self.closed = True
        if not leave_running: self.ask('quit')  # one that an earlier window left running; it only listens if a window started it
        if self.child and not leave_running and self.child.poll() is None:
            self.child.terminate()
            try: self.child.wait(3)
            except subprocess.TimeoutExpired: self.child.kill()
