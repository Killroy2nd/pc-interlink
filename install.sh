#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Looks whether everything PC Interlink needs is here, then builds it and puts it into your app menu.
# It installs nothing of the system itself: what is missing it names, with the command for it.
#   ./install.sh            look, build, app menu
#   ./install.sh --check    only look
#   ./install.sh --remove   out of the app menu again (devices, settings and received files stay)
R=$(dirname "$(readlink -f "$0")"); OS=${OS_RELEASE:-/etc/os-release}; ATOMIC=${OSTREE_MARK:-/run/ostree-booted}
case "$1" in
  --remove) exec "$R/dev/menu.sh" --remove ;;
  ''|--check) ;;
  *) sed -n '3,8s/^# \{0,1\}//p' "$0"; exit 2 ;;
esac
[ "$(id -u)" = 0 ] && { echo "Please run this as yourself, without sudo: it only works in your home folder."; exit 1; }

# which family of systems
like=" $(sed -n 's/^ID=//p; s/^ID_LIKE=//p' "$OS" 2> /dev/null | tr -d '"' | tr '\n' ' ') "; kind=other
case "$like" in *" fedora "*) kind=fedora; [ -e "$ATOMIC" ] && kind=atomic ;; *" debian "*|*" ubuntu "*) kind=debian ;; esac
RUSTUP="curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh     (into your home folder; then open a new terminal)"
missing=0
lacks() { # what, for fedora, for atomic, for debian, for others
  missing=$((missing + 1)); echo; echo "  Missing: $1"
  case $kind in fedora) echo "    $2" ;; atomic) echo "    $3" ;; debian) echo "    $4" ;; *) echo "    $5" ;; esac
}
at_least() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -V | head -1)" = "$1" ]; }

echo "Looking for what PC Interlink needs ..."
ready=; [ -x "$R/pc/window/pcinterlinkd" ] && ready=1 # a finished package: nothing to build
if [ -z "$ready" ]; then
  [ -d "$R/tools/cargo/bin" ] && export RUSTUP_HOME=$R/tools/rustup CARGO_HOME=$R/tools/cargo PATH=$R/tools/cargo/bin:$PATH
  [ -d "$HOME/.cargo/bin" ] && PATH=$PATH:$HOME/.cargo/bin && export PATH
  v=$(cargo --version 2> /dev/null | awk '{print $2}')
  if [ -z "$v" ]; then
    lacks "Rust 1.89 or newer, to build the background program" "sudo dnf install cargo" "$RUSTUP" "$RUSTUP" "$RUSTUP"
  elif ! at_least 1.89 "$v"; then
    lacks "a newer Rust: here is $v, needed is 1.89" "sudo dnf upgrade cargo     or: $RUSTUP" "$RUSTUP" "$RUSTUP" "$RUSTUP"
  else echo "  Rust $v"; fi
  if command -v cc > /dev/null; then echo "  C compiler"
  else lacks "a C compiler, to build the encryption library" "sudo dnf install gcc" \
    "build it in a toolbox, which shares your home folder:
      toolbox create pc-interlink && toolbox run -c pc-interlink sudo dnf install -y gcc cargo
      toolbox run -c pc-interlink cargo build --release --manifest-path '$R/pc/Cargo.toml'
    then start ./install.sh again, outside of it: it takes the finished program" \
    "sudo apt install build-essential" "the package gcc of your system"; fi
  # built already, for example in a toolbox
  if [ $missing -gt 0 ] && [ -x "$R/pc/target/release/pcinterlinkd" ]; then echo; echo "  But the program is built already: taking that one."; missing=0; ready=1; fi
fi
py() { python3 -c "$1" 2> /dev/null; }
if ! command -v python3 > /dev/null; then
  lacks "Python 3" "sudo dnf install python3" "rpm-ostree install python3, then restart" "sudo apt install python3" "the package python3 of your system"
elif ! py 'import gi'; then
  lacks "PyGObject, which lets Python draw windows (looked for by $(command -v python3))" "sudo dnf install python3-gobject" "rpm-ostree install python3-gobject, then restart" "sudo apt install python3-gi" "the package python3-gobject or python-gobject of your system"
else
  echo "  Python and PyGObject"
  g=$(py 'import gi; gi.require_version("Gtk", "4.0"); from gi.repository import Gtk; print(f"{Gtk.MAJOR_VERSION}.{Gtk.MINOR_VERSION}")')
  if [ -z "$g" ]; then
    lacks "GTK 4, which draws the window" "sudo dnf install gtk4" "rpm-ostree install gtk4, then restart" "sudo apt install gir1.2-gtk-4.0" "the package gtk4 of your system"
  elif ! at_least 4.16 "$g"; then
    lacks "a newer GTK: here is $g, needed is 4.16. It comes with the system (Fedora 41, Debian 13, Ubuntu 24.10 or newer)" "sudo dnf upgrade" "rpm-ostree upgrade, then restart" "a newer release of your system" "a newer release of your system"
  else echo "  GTK $g"; fi
  if py 'import gi; gi.require_version("Adw", "1"); from gi.repository import Adw'; then echo "  libadwaita"
  else lacks "libadwaita, GNOME's set of window parts" "sudo dnf install libadwaita" "rpm-ostree install libadwaita, then restart" "sudo apt install gir1.2-adw-1" "the package libadwaita of your system"; fi
fi
if [ $missing -gt 0 ]; then
  echo; echo "$missing part$([ $missing -gt 1 ] && echo s) missing. Nothing was changed. Install what is named above, then start ./install.sh again."; exit 1
fi
echo "Everything is here."
[ "$1" = --check ] && exit
echo; [ -z "$ready" ] && echo "Building. The first time this takes some minutes ..."
if [ -n "$ready" ]; then "$R/dev/menu.sh" --ready; else "$R/dev/menu.sh"; fi || { echo "That did not work. The lines above say why."; exit 1; }
echo; echo "Done. PC Interlink is in your app menu. Keep this folder, the entry points into it."
P=$R/out/app/pc/window/panel.py
if [ -t 0 ] && [ -f "$P" ] && python3 "$P" --can && ! [ -L "${XDG_DATA_HOME:-$HOME/.local/share}/gnome-shell/extensions/io.github.killroy2nd.PCInterlink" ]; then
  echo; echo "GNOME can show a button for it in the top right menu, beside Wi-Fi and Bluetooth: on, off, send a file."
  echo "It is a small extension, only for you. GNOME shows it after you have logged out and in once."
  printf 'Add it? [y/N] '; read -r yes; case "$yes" in y|Y|yes) python3 "$P" --install ;; *) echo "Not added. You can do it later in the settings of PC Interlink." ;; esac
fi
[ -f "$R/out/PC-Interlink-debug.apk" ] || echo "The phone app is built separately: see \"The phone app\" in $([ -f "$R/docs/DETAILS.md" ] && echo docs/DETAILS.md || echo README.md)."
