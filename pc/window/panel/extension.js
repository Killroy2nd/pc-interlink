// SPDX-License-Identifier: GPL-3.0-or-later
// A button in GNOME's quick settings. It only talks to this user's own background program over its local socket, one JSON
// object per line, and starts two fixed programs: that one, and the window. Names of devices are shown, never run.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';

const ID = 'io.github.killroy2nd.PCInterlink', NAME = 'PC Interlink';
// own promises: what is set on Gio's classes here would hold for the whole shell, and the other way round
const line_of = (from, stop) => new Promise((ok, no) => from.read_line_async(GLib.PRIORITY_DEFAULT, stop, (_s, r) => { try { ok(from.read_line_finish_utf8(r)[0]); } catch (e) { no(e); } }));
const connect = (path, stop) => new Promise((ok, no) => { const c = new Gio.SocketClient(); c.connect_async(Gio.UnixSocketAddress.new(path), stop, (_s, r) => { try { ok(c.connect_finish(r)); } catch (e) { no(e); } }); });

const write = (to, bytes, stop) => new Promise((ok, no) => to.write_bytes_async(bytes, GLib.PRIORITY_DEFAULT, stop, (_s, r) => { try { ok(to.write_bytes_finish(r)); } catch (e) { no(e); } }));
const TRIES = 6, WAITING = 20, STOOD = 10; // new tries in a row, orders that may wait, seconds after which a line counts as good

/** The line to the background program. Waits for its socket to appear instead of asking again and again.
 *  Nothing in here may make the shell wait, whatever the program does. */
class Program {
    constructor(folder, heard) {
        this._folder = folder; this._heard = heard; this._tries = 0; this.state = null;
        this._path = GLib.build_filenamev([GLib.get_user_runtime_dir(), `${ID}.sock`]);
        this._watch = Gio.File.new_for_path(this._path).monitor_file(Gio.FileMonitorFlags.NONE, null);
        this._watch.connect('changed', (_m, _f, _o, kind) => { if (kind === Gio.FileMonitorEvent.CREATED) this._afresh(); });
        this._connect();
    }
    /** There is a reason to hope again: a new socket, or somebody pressed the button. */
    _afresh() { this._tries = 0; this._soon(); }
    /** Each time later than before, and then no more. */
    _soon() {
        if (this._later) GLib.source_remove(this._later);
        this._later = 0;
        if (this._tries >= TRIES || !GLib.file_test(this._path, GLib.FileTest.EXISTS)) return;
        this._later = GLib.timeout_add(GLib.PRIORITY_DEFAULT, 200 << this._tries++, () => { this._later = 0; this._connect(); return GLib.SOURCE_REMOVE; });
    }
    async _connect() {
        if (this._stop) return;
        const stop = this._stop = new Gio.Cancellable(); let line = null, since = 0;
        try {
            line = await connect(this._path, stop);
            this._line = {to: line.get_output_stream(), out: [], stop};
            const from = new Gio.DataInputStream({base_stream: line.get_input_stream()});
            this.ask({do: 'watch', brief: true});
            if (this._want) { this._want = false; this.ask({do: 'switch', on: true, stay: true}); }
            for (;;) {
                const text = await line_of(from, stop);
                if (text === null) break;
                const v = JSON.parse(text);
                if (v.ev === 'brief') this._now(v); else if (v.re === 'watch') this._now(v.is);
                since ||= GLib.get_monotonic_time();
            }
        } catch { }
        // whatever ended it: this line is closed before there is another one
        stop.cancel(); this._stop = this._line = null;
        try { line?.get_socket().close(); } catch { }
        if (this.over) return;
        if (since && GLib.get_monotonic_time() - since > STOOD * 1e6) this._tries = 0;
        if (this.state) this._now(null);
        this._soon();
    }
    _now(s) { this.state = s; this._heard(); }
    /** Orders go out one after the other, in their order. */
    ask(o) {
        const line = this._line;
        if (!line) return;
        line.out.push(new GLib.Bytes(new TextEncoder().encode(`${JSON.stringify(o)}\n`)));
        if (line.out.length > WAITING) line.stop.cancel(); // it does not listen any more
        else if (line.out.length === 1) this._write(line);
    }
    async _write(line) {
        try {
            while (line.out.length) {
                let left = line.out[0];
                while (left.get_size()) { const n = await write(line.to, left, line.stop); left = GLib.Bytes.new_from_bytes(left, n, left.get_size() - n); }
                line.out.shift();
            }
        } catch { line.stop.cancel(); }
    }
    get on() { return this.state?.on ?? false; }
    switch(on) {
        if (this._line) this.ask({do: 'switch', on, stay: true});
        else if (on) { this._want = true; this.run(['pcinterlinkd']); this._afresh(); }
    }
    /** Always a program of this app itself, with words that are checked; nothing goes through a shell. */
    run([what, ...more]) {
        const f = GLib.build_filenamev([this._folder, what]);
        try { Gio.Subprocess.new(what.endsWith('.py') ? ['/usr/bin/python3', f, ...more] : [f, ...more], Gio.SubprocessFlags.NONE); } catch (e) { Main.notifyError(NAME, e.message); }
    }
    end() {
        this.over = true; this._watch.cancel(); if (this._later) GLib.source_remove(this._later);
        this._later = 0; this._stop?.cancel(); this._line = null;
    }
}

const Button = GObject.registerClass(class PcInterlinkButton extends QuickMenuToggle {
    _init(icon, program, choice) {
        super._init({title: NAME, gicon: icon, toggleMode: false});
        this._program = program; this._choice = choice; this._rings = new Set();
        this.menu.setHeader(icon, NAME);
        this.connect('clicked', () => program.switch(!program.on));
    }
    show_(s) {
        const peers = s?.peers ?? [], on = s?.on ?? false, there = peers.filter(p => p.state === 'on');
        this.checked = on;
        this.subtitle = !on ? 'Off' : there.length === 1 ? there[0].name : there.length ? `${there.length} devices` : peers.length ? 'Nobody connected' : 'No device yet';
        const words = p => p.state === 'on' ? p.battery ? `${p.battery.pct} %${p.battery.charging ? ', charging' : ''}` : 'Connected' : p.state === 'trying' ? 'Looking for it' : 'Not connected';
        this.menu.setHeader(this.gicon, NAME, !on ? 'Off. Nothing is open to the network' : peers.length === 1 ? `${peers[0].name}   ${words(peers[0])}` : this.subtitle);
        const now = JSON.stringify([on, peers, [...this._rings]]);
        if (now === this._shown) return;
        this._shown = now; this.menu.removeAll();
        for (const p of on ? peers : []) {
            let into = this.menu;
            if (peers.length > 1) { const sub = new PopupMenu.PopupSubMenuMenuItem(`${p.name}   ${words(p)}`); this.menu.addMenuItem(sub); into = sub.menu; }
            if (!/^[0-9a-f]{64}$/.test(p.fp)) continue;
            into.addAction('Send a file', () => this._program.run(['app.py', '--pick', p.fp]));
            const ring = into.addAction(this._rings.has(p.fp) ? 'Stop ringing' : 'Ring', () => {
                const go = !this._rings.has(p.fp); this._rings[go ? 'add' : 'delete'](p.fp);
                this._program.ask({do: 'say', peer: p.fp, msg: {t: 'ring', on: go}});
                // not now: it would take away the very line that was just pressed
                Promise.resolve().then(() => { if (!this._program.over) this.show_(this._program.state); });
            });
            ring.setSensitive(p.state === 'on'); if (p.state !== 'on') this._rings.delete(p.fp);
        }
        this.menu.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
        const sign = new PopupMenu.PopupSwitchMenuItem('Sign in the top bar while connected', this._choice.sign);
        sign.connect('toggled', (_i, v) => this._choice.set(v)); this.menu.addMenuItem(sign);
        this.menu.addAction(`Open ${NAME}`, () => this._program.run(['app.py', '--open', 'home']));
    }
});

/** One small choice, kept in a file of its own. */
class Choice {
    constructor(changed) {
        this._file = Gio.File.new_for_path(GLib.build_filenamev([GLib.get_user_config_dir(), ID, 'panel.json'])); this._changed = changed; this.sign = true;
        try { this.sign = JSON.parse(new TextDecoder().decode(this._file.load_contents(null)[1])).sign !== false; } catch { }
    }
    set(v) {
        this.sign = v;
        try { GLib.mkdir_with_parents(this._file.get_parent().get_path(), 0o700); this._file.replace_contents(JSON.stringify({sign: v}), null, false, Gio.FileCreateFlags.NONE, null); } catch (e) { logError(e, NAME); }
        this._changed();
    }
}

const Sign = GObject.registerClass(class PcInterlinkSign extends SystemIndicator {
    _init(folder, path) {
        super._init();
        const icon = Gio.icon_new_for_string(GLib.build_filenamev([path, 'link-symbolic.svg']));
        this._sign = this._addIndicator(); this._sign.gicon = icon; this._sign.visible = false;
        const show = () => { const s = this._program.state; this._button.show_(s); this._sign.visible = this._choice.sign && (s?.on ?? false) && s.peers.some(p => p.state === 'on'); };
        this._choice = new Choice(show);
        this._program = new Program(folder, () => show());
        this._button = new Button(icon, this._program, this._choice); this.quickSettingsItems.push(this._button); show();
    }
    destroy() { this._program.end(); this.quickSettingsItems.forEach(i => i.destroy()); super.destroy(); }
});

export default class PcInterlink extends Extension {
    enable() {
        // installed as a link into the app's own folder, so that both always belong together
        let at = this.path;
        try { at = GLib.file_read_link(at); } catch { }
        this._sign = new Sign(GLib.path_get_dirname(at), this.path);
        Main.panel.statusArea.quickSettings.addExternalIndicator(this._sign);
    }
    disable() { this._sign?.destroy(); this._sign = null; }
}
