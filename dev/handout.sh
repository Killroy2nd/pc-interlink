#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Puts the app just built (dev/apk.sh) aside under its version, to give to somebody. Two different apps never get the same version:
# afterwards the version is counted up, so that everything built from then on has a new one.
set -e
R=$(dirname "$(dirname "$(readlink -f "$0")")"); A=$R/out/new/PC-Interlink-debug.apk; D=$R/out/handed
V=$("$(ls "$R"/tools/android-sdk/build-tools/*/aapt2 | tail -1)" dump badging "$A" | sed -n "s/.*versionName='\([^']*\)'.*/\1/p"); F=$D/PC-Interlink-$V.apk
[ -n "$V" ] && [ "$V" = "$(sed -n 's/^version=//p' "$R/app.conf")" ] || { echo "the app in out/new is version $V, not the one of app.conf: first dev/apk.sh"; exit 1; }
[ ! -e "$F" ] || { echo "version $V was handed out already"; exit 1; }
mkdir -p "$D"; cp "$A" "$F"; sha256sum "$F"; python3 "$R/dev/app-version.py" next
