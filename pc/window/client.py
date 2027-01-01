# SPDX-License-Identifier: GPL-3.0-or-later
"""The window's side of the local socket: one JSON object per line, both ways. Starts the background program if it is not there."""
import json, os, subprocess
from gi.repository import Gio, GLib


class Client:
    """`state` is always the last full answer to "status"; `on_event` hears every event, `on_state` every new state."""
    def __init__(self, path, program, on_state, on_event, extra=()):
        self.path, self.program, self.extra = path, program, list(extra)
        self.on_state, self.on_event = on_state, on_event
        self.state, self.child, self.out, self.waiting, self.n, self.asked, self.closed, self.tries = None, None, None, {}, 0, False, False, 0
        self.again()

    def again(self):
        if self.closed: return False
        c = Gio.SocketClient()
        c.connect_async(Gio.UnixSocketAddress.new(self.path), None, self._connected)
        return False

    def _connected(self, c, res):
        try: self.conn = c.connect_finish(res)
        except GLib.Error:
            self.tries += 1
            if self.program and (self.child is None or self.child.poll() is not None) and self.tries % 20 == 1:
                try: self.child = subprocess.Popen([self.program, *self.extra, '--for-window', '--socket', self.path], stdin=subprocess.DEVNULL)
                except OSError as e: print('cannot start the background program:', e)
            GLib.timeout_add(100 if self.tries < 50 else 1000, self.again); return
        self.tries = 0
        self.out = self.conn.get_output_stream(); self.inp = Gio.DataInputStream.new(self.conn.get_input_stream())
        self.ask('watch', then=self._full); self._read()

    def _read(self): self.inp.read_line_async(GLib.PRIORITY_DEFAULT, None, self._line)
    def _line(self, inp, res):
        try: line = inp.read_line_finish_utf8(res)[0]
        except GLib.Error: line = None
        if line is None:
            self.out, self.waiting = None, {}
            if not self.closed: self.state = None; self.on_state(None); GLib.timeout_add(300, self.again)
            return
        v = json.loads(line)
        if 'ev' in v:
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
    def _full(self, s): self.state = s; self.on_state(s)

    def close(self, leave_running):
        self.closed = True
        if not leave_running: self.ask('quit')  # one that an earlier window left running; it only listens if a window started it
        if self.child and not leave_running and self.child.poll() is None:
            self.child.terminate()
            try: self.child.wait(3)
            except subprocess.TimeoutExpired: self.child.kill()
