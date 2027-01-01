#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Makes the files of a release in out/release: pc-interlink-linux-x86_64.tar.gz (the finished PC app for people without
# Rust; in the unpacked folder ./install.sh does the rest), pc-interlink.apk if a key for signing is given, and SHA256SUMS.
# The update buttons look for exactly these names in the newest release, tagged vVERSION; it must not be marked "pre-release".
# It uploads nothing and makes no release.
#   PCINTERLINK_KEY_FILE, PCINTERLINK_KEY_PASSWORD, PCINTERLINK_KEY_ALIAS   from the environment, never written down
#   PCINTERLINK_KEY_ALIAS_PASSWORD                                          only if it differs
set -e
R=$(dirname "$(dirname "$(readlink -f "$0")")"); cd "$R"
GLIBC=2.39 # the newest the program may ask for. GTK 4.16, which the window needs, is never found with an older one
[ "$(uname -m)" = x86_64 ] || { echo "only on x86-64"; exit 1; }
[ -z "$(git status --porcelain)" ] || { echo "first commit what is changed here"; exit 1; }
command -v objdump > /dev/null || { echo "needs objdump (binutils)"; exit 1; }
if [ -n "$PCINTERLINK_KEY_FILE" ]; then
  [ -f "$PCINTERLINK_KEY_FILE" ] || { echo "PCINTERLINK_KEY_FILE names no file"; exit 1; }
  (. "$R/dev/java.sh"; command -v "${JAVA_HOME:+$JAVA_HOME/bin/}javac" > /dev/null) || { echo "the phone app needs a full JDK 21, with javac. Only the part that runs Java is here, or none. Fedora: sudo dnf install java-21-openjdk-devel. Or set JAVA_HOME to a JDK 21"; exit 1; }
fi
python3 dev/app-version.py; V=$(sed -n 's/^version=//p' app.conf); NAME=pc-interlink-linux-x86_64
O=$R/out/release; T=$O/build; P=$O/$NAME; S=$O/src; rm -rf "$P" "$S"; mkdir -p "$P" "$S"
git archive HEAD | tar -x -C "$S" # exactly the commit, whatever happens in the work folder meanwhile
C=${CARGO_HOME:-$HOME/.cargo}; U=${RUSTUP_HOME:-$HOME/.rustup}; [ -d "$R/tools/cargo" ] && C=$R/tools/cargo && U=$R/tools/rustup
# no folders of this PC inside the program
M=; F=; for x in "$HOME=home" "$(readlink -f "$HOME")=home" "$S=src" "$T=build" "$C=cargo" "$U=rustup"; do M="$M --remap-path-prefix=$x"; F="$F -ffile-prefix-map=$x"; done
RUSTFLAGS="$M" CFLAGS="$F" CARGO_TARGET_DIR=$T "$R/dev/run.sh" cargo build --release --locked --manifest-path "$S/pc/Cargo.toml"
B=$T/release/pcinterlinkd
N=$(objdump -T "$B" | grep -oE 'GLIBC_[0-9.]+' | sed 's/GLIBC_//' | sort -Vu | tail -1)
[ "$(printf '%s\n%s\n' "$N" $GLIBC | sort -V | tail -1)" = $GLIBC ] || { echo "the program asks for glibc $N, newer than $GLIBC: build it on an older system"; exit 1; }
if strings "$B" | grep -qF -e "$HOME" -e "$(readlink -f "$HOME")"; then echo "folders of this PC are still in the program"; exit 1; fi
tar -c -C "$S" LICENSE README.md THIRD-PARTY.md app.conf install.sh dev/menu.sh docs pc/window shared | tar -x -C "$P"
cp "$B" "$P/pc/window/pcinterlinkd"
echo "PC Interlink $V, finished program for x86-64. Needs glibc $N or newer and GTK 4.16 or newer.
Made from commit $(git rev-parse --short HEAD). Start ./install.sh" > "$P/PACKAGE.txt"
# the licences ask that their texts come along
"$R/dev/run.sh" cargo fetch --locked --manifest-path "$S/pc/Cargo.toml" # also the parts only the tests need: the list below reads them all
"$R/dev/run.sh" cargo metadata --format-version 1 --locked --offline --filter-platform x86_64-unknown-linux-gnu --manifest-path "$S/pc/Cargo.toml" | python3 -I -c '
import glob, json, os, re, sys
m = json.load(sys.stdin); nodes = {n["id"]: n for n in m["resolve"]["nodes"]}; seen = set(); todo = [m["resolve"]["root"]]
while todo:
    i = todo.pop()
    if i not in seen: seen.add(i); todo += [d["pkg"] for d in nodes[i]["deps"] if any(k["kind"] != "dev" for k in d["dep_kinds"])]
texts = {}; none = []
for p in sorted(m["packages"], key=lambda p: p["name"]):
    if p["id"] not in seen or not p["source"]: continue
    fs = [f for f in sorted(glob.glob(os.path.dirname(p["manifest_path"]) + "/*")) if re.match(r"(?i)(licen[cs]e|copying|notice|copyright)", os.path.basename(f)) and os.path.isfile(f)]
    if not fs: none.append(p["name"] + " " + p["version"] + " (" + (p["license"] or "?") + ", " + (p["repository"] or "") + ")")
    for f in fs: texts.setdefault(open(f, errors="replace").read().strip(), []).append(p["name"] + " " + p["version"])
print("Licence texts of the parts inside pcinterlinkd. The list with versions is in THIRD-PARTY.md.\n")
for t, w in texts.items(): print("=" * 100 + "\n" + ", ".join(dict.fromkeys(w)) + "\n" + "=" * 100 + "\n\n" + t + "\n")
if none: print("=" * 100 + "\nParts whose package holds no text of its own:\n" + "\n".join(none))
' > "$P/THIRD-PARTY-TEXTS.txt"
[ "$(wc -c < "$P/THIRD-PARTY-TEXTS.txt")" -gt 20000 ] || { echo "the licence texts are missing"; exit 1; }
# the pictures stay in the repository
sed -Ei 's#(\]\(|src=")(\.\./)?pictures/#\1https://github.com/Killroy2nd/pc-interlink/raw/main/pictures/#g' "$P/README.md" "$P"/docs/*.md
# our own files were checked when they were published; the addresses in the licence texts belong to their authors and stay
if grep -rqF -e "$HOME" -e "$(readlink -f "$HOME")" "$P"; then echo "folders of this PC are in the package"; exit 1; fi
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$(git log -1 --format=%ct)" -C "$O" -c "$NAME" | gzip -n9 > "$P.tar.gz"
rm -rf "$P" "$S"; cd "$O"; rm -f pc-interlink.apk pc-interlink.flatpak SHA256SUMS; FILES=$NAME.tar.gz
if [ -n "$PCINTERLINK_KEY_FILE" ]; then
  "$R/dev/gradle.sh" :app:assembleTrial > "$O/apk.txt" 2>&1 || { echo "the phone app was not built, see out/release/apk.txt"; exit 1; }
  cp "$R/phone/app/build/outputs/apk/trial/app-trial.apk" pc-interlink.apk; FILES="$FILES pc-interlink.apk"
  [ "$(python3 -I -c 'import sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True; import release; print(release.look_in("pc-interlink.apk")["version"])' "$R/pc/window")" = "$V" ] || { echo "the phone app has another version"; exit 1; }
else echo "no key given: without the phone app"; fi
if command -v flatpak appstreamcli desktop-file-validate magick > /dev/null; then "$R/dev/flatpak.sh" --release > "$O/flatpak.txt" 2>&1 || { echo "the Flatpak was not made, see out/release/flatpak.txt"; exit 1; }; FILES="$FILES pc-interlink.flatpak"; else echo "without the Flatpak: flatpak, appstreamcli, desktop-file-validate and magick are needed"; fi
sha256sum $FILES | tee SHA256SUMS; ls -l $FILES
echo "needs glibc $N. Not uploaded: a release is made by hand."
