#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# everything one after the other: PC with PC, phone with PC, window, app, then the package and the menu entry
R=$(dirname "$(dirname "$(readlink -f "$0")")"); ok=1
t() { echo "== $*"; "$@" > "$R/out/last.txt" 2>&1 && echo good || { ok=0; echo BAD; grep -E "FAIL|^e:|BUILD|Error|waited|bad:" "$R/out/last.txt" | head -12 | cut -c1-400; }; grep -E "all good|^PASS" "$R/out/last.txt" | tail -1; }
mkdir -p "$R/out"
t python3 "$R/dev/app-version.py"; t python3 "$R/tests/kinds.py"; t python3 "$R/tests/install.py"; t python3 "$R/dev/steps.py" --check; t "$R/dev/run.sh" cargo test --manifest-path "$R/pc/Cargo.toml"; t "$R/dev/run.sh" cargo build --manifest-path "$R/pc/Cargo.toml"; t "$R/dev/gradle.sh" :core:test :tool:installDist
t "$R/dev/run.sh" python3 "$R/tests/renew_pc.py"; t "$R/dev/hard.sh"; t "$R/dev/hard.sh" --phone; t "$R/dev/run.sh" python3 "$R/tests/program.py"; t "$R/dev/hard.sh" --program; t "$R/dev/window.sh"; t "$R/dev/run.sh" python3 "$R/tests/deck.py"; t "$R/dev/run.sh" python3 "$R/tests/colors.py"; t "$R/dev/run.sh" python3 "$R/tests/tray.py"; command -v gnome-shell > /dev/null && t "$R/dev/run.sh" python3 "$R/tests/panel.py"; command -v mutter > /dev/null && t "$R/dev/drag.sh"; t "$R/dev/app-test.sh" --rerun
[ $ok = 1 ] && t "$R/dev/apk.sh" && [ $ok = 1 ] && t "$R/dev/apk.sh" --swap && t "$R/dev/menu.sh"
echo finished $ok
