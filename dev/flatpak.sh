#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# One file for a Steam Deck or any PC with Flatpak: out/pc-interlink.flatpak. Installs nothing, sends nothing.
#   dev/flatpak.sh            builds the background program, then the file
#   dev/flatpak.sh --ready    the same with the program that is built already
#   dev/flatpak.sh --release  for handing out: the program and licence texts from the package dev/release.sh has made, file into out/release
set -e
R=$(dirname "$(dirname "$(readlink -f "$0")")"); W=$R/out/flatpak; A=$W/app; RUNTIME=51
conf() { sed -n "s/^$1=//p" "$R/app.conf"; }; ID=$(conf id); NAME=$(conf name); V=$(conf version)
O=$R/out/pc-interlink.flatpak; X=; [ "$1" = --release ] && X=$(mktemp -d) && trap 'rm -rf "$X"' EXIT && tar -xzf "$R/out/release/pc-interlink-linux-x86_64.tar.gz" -C "$X" --strip-components=1 && O=$R/out/release/pc-interlink.flatpak
[ "$1" = --ready ] || [ -n "$X" ] || "$R/dev/run.sh" cargo build --release --manifest-path "$R/pc/Cargo.toml"
B=$R/pc/target/release/pcinterlinkd; [ -z "$X" ] || B=$X/pc/window/pcinterlinkd
# it is built here and runs in the runtime: its C library must not be older than what the program asks for
need=$(objdump -T "$B" | grep -o 'GLIBC_2\.[0-9]*' | sort -uV | tail -1); [ "$(printf '%s\n' "$need" GLIBC_2.42 | sort -V | tail -1)" = GLIBC_2.42 ] || { echo "the program needs $need, too new for the runtime"; exit 1; }
rm -rf "$W"; S=$A/files/share; P=$S/pcinterlink; mkdir -p "$A/files/bin" "$A/var" "$P/pc/window" "$S/applications" "$S/metainfo" "$S/icons/hicolor/scalable/apps" "$S/app-info/xmls" "$S/app-info/icons/flatpak"
cp "$R"/pc/window/*.py "$R/pc/window/style.css" "$B" "$P/pc/window/"; cp -r "$R/shared" "$R/app.conf" "$P/"
mkdir -p "$S/licenses/$ID"; cp "$R/LICENSE" "$R/THIRD-PARTY.md" ${X:+"$X/THIRD-PARTY-TEXTS.txt"} "$S/licenses/$ID/"
install -m 755 "$R/pc/flatpak/start.sh" "$A/files/bin/pcinterlink"; cp "$R/pc/window/icon.svg" "$S/icons/hicolor/scalable/apps/$ID.svg"
sed "s/@ID@/$ID/g; s/@NAME@/$NAME/g; s/@VERSION@/$V/g; s/@DATE@/$(date +%F)/g" "$R/pc/flatpak/metainfo.xml" > "$S/metainfo/$ID.metainfo.xml"
cat > "$S/applications/$ID.desktop" <<X
[Desktop Entry]
Type=Application
Name=$NAME
Comment=Your phone and your PCs, on one line
Exec=pcinterlink
Icon=$ID
Terminal=false
StartupNotify=true
StartupWMClass=$ID
Categories=Utility;
Keywords=phone;files;remote;deck;
X
desktop-file-validate "$S/applications/$ID.desktop"; appstreamcli validate --no-net "$S/metainfo/$ID.metainfo.xml" || true
# what Discover shows before it installs: name, text, picture
for s in 64 128; do mkdir -p "$S/app-info/icons/flatpak/${s}x$s" "$S/icons/hicolor/${s}x$s/apps"; magick -background none "$R/pc/window/icon.svg" -resize "${s}x$s" "$S/icons/hicolor/${s}x$s/apps/$ID.png"; cp "$S/icons/hicolor/${s}x$s/apps/$ID.png" "$S/app-info/icons/flatpak/${s}x$s/"; done
{ echo '<?xml version="1.0" encoding="UTF-8"?><components version="0.16" origin="flatpak">'
  sed "1d; s|</component>|<icon type=\"cached\" width=\"64\" height=\"64\">$ID.png</icon><icon type=\"cached\" width=\"128\" height=\"128\">$ID.png</icon><bundle type=\"flatpak\" runtime=\"org.gnome.Platform/$(uname -m)/$RUNTIME\">app/$ID/$(uname -m)/stable</bundle></component>|" "$S/metainfo/$ID.metainfo.xml"; echo '</components>'; } | gzip -9n > "$S/app-info/xmls/$ID.xml.gz"
if [ -n "$X" ] && grep -rqF -e "$HOME" -e "$(readlink -f "$HOME")" "$A"; then echo "folders of this PC are in it"; exit 1; fi
printf '[Application]\nname=%s\nruntime=org.gnome.Platform/%s/%s\nsdk=org.gnome.Sdk/%s/%s\n' "$ID" "$(uname -m)" $RUNTIME "$(uname -m)" $RUNTIME > "$A/metadata"
mapfile -t may < <(sed -n 's/^\(--[^ ]*\).*/\1/p' "$R/pc/flatpak/permissions")
flatpak build-finish "$A" --command=pcinterlink "${may[@]}"
flatpak build-export "$W/repo" "$A" stable > /dev/null
flatpak build-bundle "$W/repo" "$O" "$ID" stable --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo
[ -n "$X" ] || echo "for your own devices. To hand out: dev/release.sh"; ls -l "$O"; cat "$A/metadata"
