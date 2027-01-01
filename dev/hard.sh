#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# the hard tests; --phone: with the phone's code as the other side; --program: the command for scripts with two such phones
R=$(dirname "$(dirname "$(readlink -f "$0")")")
. "$R/dev/java.sh"
export PHONE_CP=$(ls "$R"/phone/tool/build/install/tool/lib/*.jar 2>/dev/null | paste -sd:)
# Android's own TLS, if the app's tests have fetched it
C=$(find "$R/tools/gradle-home/caches/modules-2" "${GRADLE_USER_HOME:-$HOME/.gradle}/caches/modules-2" -name 'conscrypt-openjdk-uber*.jar' 2>/dev/null | head -1)
[ -n "$C" ] && export ANDROID_TLS=1 PHONE_CP=$PHONE_CP:$C
[ "$1" = --program ] && exec "$R/dev/run.sh" python3 "$R/tests/program.py" --phone
exec "$R/dev/run.sh" python3 "$R/tests/hard.py" "$@"
