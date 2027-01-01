#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# real drags over the window, in GNOME's compositor without a screen
R=$(dirname "$(dirname "$(readlink -f "$0")")"); command -v mutter > /dev/null || { echo "needs mutter"; exit 1; }
exec "$R/dev/run.sh" python3 "$R/tests/drag.py" "$@"
