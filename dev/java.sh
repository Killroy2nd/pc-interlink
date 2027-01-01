# SPDX-License-Identifier: GPL-3.0-or-later
# read by the other scripts
# Java 21: JAVA_HOME if set, else the one of the Flatpak SDK, else the system's
if [ -z "$JAVA_HOME" ]; then
  for j in "$HOME"/.local/share/flatpak/runtime/org.freedesktop.Sdk.Extension.openjdk21/*/*/active/files/jvm/openjdk-21; do [ -x "$j/bin/javac" ] && export JAVA_HOME=$j; done
  [ -z "$JAVA_HOME" ] && command -v javac > /dev/null && export JAVA_HOME=$(dirname "$(dirname "$(readlink -f "$(command -v javac)")")")
fi
export JAVA=${JAVA_HOME:+$JAVA_HOME/bin/}java
