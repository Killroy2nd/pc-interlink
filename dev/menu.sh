#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# An entry in this user's app menu. Nothing starts by itself, nothing outside the home folder.
#   dev/menu.sh            builds, puts a finished copy into out/app and the entry into the menu
#   dev/menu.sh --ready    the same with the program that is built already
#   dev/menu.sh --remove   takes the entry away again (devices, settings and received files stay)
R=$(dirname "$(dirname "$(readlink -f "$0")")"); D=${XDG_DATA_HOME:-$HOME/.local/share}
ID=$(sed -n 's/^id=//p' "$R/app.conf"); NAME=$(sed -n 's/^name=//p' "$R/app.conf")
E=$D/applications/$ID.desktop; I=$D/icons/hicolor/scalable/apps/$ID.svg
C=$HOME/.local/bin/pcinterlink; M="# made by PC Interlink, dev/menu.sh"
ours() { [ ! -e "$C" ] && [ ! -L "$C" ] || grep -qsxF "$M" "$C"; } # never somebody else's file of that name
if [ "$1" = --remove ]; then
  P=$R/out/app/pc/window/panel.py; [ -f "$P" ] && python3 "$P" --remove
  ours && rm -fv "$C"
  rm -fv "$E" "$I" "${XDG_CONFIG_HOME:-$HOME/.config}/autostart/$ID.desktop"; exit; fi
[ -e "$R/out/HOLD" ] && { echo "out/HOLD: the copy in the menu stays as it is"; exit 0; }
have=$(sed -n 's/^version=//p' "$R/out/app/app.conf" 2> /dev/null); mine=$(sed -n 's/^version=//p' "$R/app.conf")
if [ "$1" = --ready ] && [ -n "$have" ] && [ "$have" != "$mine" ] && [ "$(printf '%s\n%s\n' "$have" "$mine" | sort -V | tail -1)" = "$have" ]; then
  echo "The copy in use is version $have, newer than this folder's $mine. It stays."; exit 0; fi
set -e
B=$R/pc/window/pcinterlinkd; [ -x "$B" ] || B=$R/pc/target/release/pcinterlinkd # the first: a finished package
[ "$1" = --ready ] || "$R/dev/run.sh" cargo build --release --manifest-path "$R/pc/Cargo.toml"
# a copy, so that work on the source never breaks the app in daily use; a running one keeps its old files
N=$R/out/app.new; rm -rf "$N"; mkdir -p "$N/pc/window" "$(dirname "$E")" "$(dirname "$I")"
cp "$R"/pc/window/*.py "$R"/pc/window/style.css "$B" "$N/pc/window/"; cp -r "$R/pc/window/panel" "$N/pc/window/"; [ -f "$R/out/PC-Interlink-debug.apk" ] && cp "$R/out/PC-Interlink-debug.apk" "$N/pc/window/phone.apk"; cp -r "$R/shared" "$R/app.conf" "$N/"
rm -rf "$R/out/app"; mv "$N" "$R/out/app"
cp "$R/pc/window/icon.svg" "$I"
cat > "$E" <<X
[Desktop Entry]
Type=Application
Name=$NAME
Comment=Your phone and your PC, on one line
Exec=/usr/bin/python3 "$R/out/app/pc/window/app.py"
Icon=$ID
Terminal=false
StartupNotify=true
StartupWMClass=$ID
Categories=Utility;
Keywords=phone;files;remote;
X
command -v desktop-file-validate > /dev/null && desktop-file-validate "$E"
if ours; then
  mkdir -p "$(dirname "$C")"; printf '#!/bin/sh\n%s\nexec /usr/bin/python3 "%s" "$@"\n' "$M" "$R/out/app/pc/window/command.py" > "$C"; chmod 755 "$C"; echo "for scripts: $C"
else echo "left alone, it is not ours: $C"; fi
echo "in the menu: $E"
