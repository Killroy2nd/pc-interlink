# SPDX-License-Identifier: GPL-3.0-or-later
"""Where this program runs, as far as it makes a difference: in a Flatpak, on a Steam Deck, in its game mode."""
import os
_told = os.environ.get('PCINTERLINK_PLACE')  # only for tests: "flatpak deck game"
def _read(f):
    try: return open(f).read().strip()
    except OSError: return ''
FLATPAK = 'flatpak' in _told if _told is not None else os.path.exists('/.flatpak-info')
DECK = 'deck' in _told if _told is not None else _read('/sys/devices/virtual/dmi/id/board_name') in ('Jupiter', 'Galileo')
# Steam's full-screen mode, on a Deck or elsewhere: no panel, no desktop, and no way to ask for remote control
GAME = 'game' in _told if _told is not None else os.environ.get('XDG_CURRENT_DESKTOP', '').lower() == 'gamescope' or os.environ.get('SteamGamepadUI') == '1'


def socket(id):
    """Of the background program. Every start of a Flatpak has a runtime folder of its own, but app/ID in it is the same for all."""
    d = os.environ.get('XDG_RUNTIME_DIR') or os.path.expanduser('~/.cache')
    return os.path.join(d, 'app', id, id + '.sock') if FLATPAK and os.path.isdir(os.path.join(d, 'app', id)) else os.path.join(d, id + '.sock')


def downloads(d):
    """In a Flatpak: the only folder of the user that is real in there. Anything written beside it would vanish with the program."""
    if d and os.path.isdir(d) and os.stat(d).st_dev != os.stat(os.path.expanduser('~')).st_dev: return d
    d = os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'Downloads'); os.makedirs(d, exist_ok=True); return d  # kept, though hard to find
