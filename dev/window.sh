#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# the window test, with the phone's code as the phone
R=$(dirname "$(dirname "$(readlink -f "$0")")")
. "$R/dev/java.sh"
export PHONE_CP=$(ls "$R"/phone/tool/build/install/tool/lib/*.jar 2>/dev/null | paste -sd:)
exec "$R/dev/run.sh" python3 "$R/tests/window.py" "$@"
