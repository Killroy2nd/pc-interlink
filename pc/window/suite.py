# SPDX-License-Identifier: GPL-3.0-or-later
"""One plain sentence about the state, in a small file, for a launcher or panel that wants to show it. Never a name, address or number of a person, device or file."""
import json, os, time

LEAST, BUSY, KEYS = 5, 110, ('line', 'state', 'progress', 'open')


def words(state, moving):
    """(line, state, progress, page) from what the window knows."""
    if state is None: return 'Starting', 'busy', None, ''
    peers, outs = state['peers'], state['outs']
    n = len(moving)
    if not peers: return 'No phone added yet', 'look', None, 'home'
    if n:
        size = sum(m['size'] for m in moving.values()); at = sum(m.get('at', 0) for m in moving.values())
        return f'{n} file{"s" * (n != 1)} on the way', 'busy', round(at / size, 2) if size else None, 'files'
    stuck = sum(bool(o['problem']) for o in outs)
    if stuck: return f'{stuck} file{"s" * (stuck != 1)} could not be sent', 'look', None, 'files'
    on = sum(p['state'] == 'on' for p in peers); wait = len(outs)
    if any(p['why'] == 'not_paired' for p in peers): return 'A device must be added again', 'look', None, 'connection'
    if wait: return f'{wait} file{"s" * (wait != 1)} waiting for a device', 'ok', None, 'files'
    if on: return f'{on} device{"s" * (on != 1)} connected', 'ok', None, 'home'
    return 'No device connected', 'ok', None, 'connection'


class Status:
    def __init__(self):
        d = os.environ.get('PCSUITE_STATUS') or os.path.join(os.environ.get('XDG_DATA_HOME') or os.path.expanduser('~/.local/share'), 'pc-suite/status')
        self.file = os.path.join(d, 'connect.json'); self.last, self.at = None, 0

    def tick(self, state, moving, t=None):
        """Called about once a second. Trouble with the folder must never disturb the app."""
        t = time.time() if t is None else t
        new = words(state, moving); age = t - self.at
        if age < LEAST or new == self.last and not (new[1] == 'busy' and age >= BUSY): return False
        self.at = t
        if self._write(dict(zip(KEYS, new)), t): self.last = new; return True
        return False

    def _write(self, v, t):
        tmp = self.file + '.tmp'
        try:
            os.makedirs(os.path.dirname(self.file), exist_ok=True)
            with open(tmp, 'w') as f: json.dump({'app': 'connect', 'at': int(t), **v}, f)
            os.replace(tmp, self.file); return True
        except OSError: return False

    def end(self):
        for f in (self.file, self.file + '.tmp'):
            try: os.remove(f)
            except OSError: pass
