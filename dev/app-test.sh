#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# the phone app without a phone: screens, pairing, files; pictures go to phone/pictures
exec "$(dirname "$(readlink -f "$0")")/gradle.sh" :app:testDebugUnitTest "$@"
