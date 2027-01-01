#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Builds the programs of an earlier public version into out/old. tests/hard.py then tries whether the new ones take over what
# those have stored, and whether old and new get along.   dev/old.sh [COMMIT, by default the first one that was in real use]
set -e
R=$(dirname "$(dirname "$(readlink -f "$0")")"); O=$R/out/old; rm -rf "$O"
git clone -q "${PUBLIC:-$HOME/Projects/pc-interlink-public}" "$O"; git -C "$O" checkout -q "${1:-2ff24e6}"; [ -d "$R/tools" ] && ln -s "$R/tools" "$O/tools"
"$O/dev/run.sh" cargo build --manifest-path "$O/pc/Cargo.toml"; "$O/dev/gradle.sh" :tool:installDist
ls "$O/pc/target/debug/pcinterlinkd" "$O/phone/tool/build/install/tool/lib" > /dev/null && git -C "$O" log --oneline -1
