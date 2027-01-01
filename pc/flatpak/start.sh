#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# A Flatpak ends with its first process. "cat" waits until the window and the background program,
# which holds the same pipe, are both gone. So the line can outlive the window.
python3 /app/share/pcinterlink/pc/window/app.py "$@" 2>&1 | cat
