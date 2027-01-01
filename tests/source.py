# SPDX-License-Identifier: GPL-3.0-or-later
"""A small window to drag something out of, for tests/drag.py. Says on its standard output where the pointer is in it."""
import json, sys
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk
kind, what = sys.argv[1], json.loads(sys.argv[2])


def content():
    if kind == 'files': return Gdk.ContentProvider.new_for_value(Gdk.FileList.new_from_list([Gio.File.new_for_path(x) for x in what]))
    if kind == 'uris': return Gdk.ContentProvider.new_for_bytes('text/uri-list', GLib.Bytes.new(''.join(Gio.File.new_for_path(x).get_uri() + '\r\n' if x[0] == '/' else x + '\r\n' for x in what).encode()))
    return Gdk.ContentProvider.new_for_value(what[0])


def start(app):
    w = Gtk.ApplicationWindow(application=app, title='source', default_width=260, default_height=160, decorated=False); l = Gtk.Label(label='drag me', hexpand=True, vexpand=True); w.set_child(l)
    d = Gtk.DragSource(actions=Gdk.DragAction.COPY | Gdk.DragAction.MOVE); d.connect('prepare', lambda *_: content()); d.connect('drag-begin', lambda *_: print('begin', flush=True)); d.connect('drag-end', lambda *_: print('end', flush=True)); d.connect('drag-cancel', lambda _, __, r: print('cancel', r.value_nick, flush=True) or False); l.add_controller(d)
    m = Gtk.EventControllerMotion(); f = lambda _, x, y: print('at', int(x), int(y), flush=True); m.connect('enter', f); m.connect('motion', f); w.add_controller(m); w.present()


a = Gtk.Application(application_id='test.source', flags=Gio.ApplicationFlags.NON_UNIQUE); a.connect('activate', start); a.run([])
