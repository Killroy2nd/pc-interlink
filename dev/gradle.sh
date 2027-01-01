#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# the phone's build: with the tools in tools/ if there are any, else with the Gradle wrapper and the Android SDK in ANDROID_HOME
R=$(dirname "$(dirname "$(readlink -f "$0")")"); G=$R/phone/gradlew
. "$R/dev/java.sh"
[ -d "$R/tools/android-sdk" ] && export GRADLE_USER_HOME=$R/tools/gradle-home ANDROID_HOME=$R/tools/android-sdk ANDROID_USER_HOME=$R/tools/android-home
[ -x "$R/tools/gradle-9.9.4/bin/gradle" ] && G=$R/tools/gradle-9.9.4/bin/gradle
cd "$R/phone" && exec "$R/dev/run.sh" "$G" --no-daemon -q "$@"
