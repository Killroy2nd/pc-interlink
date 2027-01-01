#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# the phone app for trying, signed with the debug key of whoever builds it. Builds into out/new;
# --swap puts it in place of the one in use (dev/all.sh does that when every test was good)
R=$(dirname "$(dirname "$(readlink -f "$0")")"); N=$R/out/new; B=$R/phone/app/build/outputs/apk
if [ "$1" = --swap ]; then
  [ -e "$R/out/HOLD" ] && { echo "out/HOLD: the app in use stays as it is"; exit 0; }
  for f in PC-Interlink-debug.apk PC-Interlink-small.apk; do unzip -tq "$N/$f" && sync "$N/$f" && mv "$N/$f" "$R/out/$f" || exit 1; done; exit
fi
"$R/dev/gradle.sh" :app:assembleTrial :app:assembleSmall "$@" || exit 1
mkdir -p "$N" && cp "$B/trial/app-trial.apk" "$N/PC-Interlink-debug.apk" && cp "$B/small/app-small.apk" "$N/PC-Interlink-small.apk" && ls -l "$N"
