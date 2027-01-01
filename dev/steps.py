# SPDX-License-Identifier: GPL-3.0-or-later
"""docs/first-ten-minutes.md from shared/first-steps.json, which the PC app shows too ("First steps" in its settings).

  python3 dev/steps.py          writes the page
  python3 dev/steps.py --check  is it up to date, and does every “name” in it stand on a button, switch or page of the app?"""
import ast, json, os, re, sys
sys.dont_write_bytecode = True
from details import where
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); D = R + '/docs/first-ten-minutes.md'
WHO = {'pc': 'PC', 'phone': 'Phone', 'android': 'Phone, Android itself', 'both': 'Both'}
steps = json.load(open(R + '/shared/first-steps.json'))


def page():
    w = where(R); link = f'[{os.path.basename(w)}]({os.path.relpath(w, "docs")}#build-and-install)'
    o = ['# The first ten minutes', '', 'From nothing to files, notifications and the remote. Names in “quotes” are on buttons, switches and pages of PC Interlink; *slanted* ones belong to Android or to your desktop and may read a little differently there.', '',
         f'Before this: the PC app is built and open ({link}). The same list is in it, under “Settings”, “First steps”. **The times come from tests with pretend devices, not yet from a real phone.**', '']
    for i, s in enumerate(steps, 1):
        o += [f'## {i}. {s["title"]}', ''] + [f'- **{WHO[w]}:** {d}' for w, d in s['do']] + ['', f'**What happens:** {s["then"]}', '', f'**If not:** {s["ifnot"]}', '']
    return '\n'.join(o)


def words():
    """Whole texts that stand in the source of each app."""
    pc = {n.value for f in ('app.py',) for n in ast.walk(ast.parse(open(f'{R}/pc/window/{f}').read())) if isinstance(n, ast.Constant) and isinstance(n.value, str)}
    k = R + '/phone/app/src/main/kotlin/'; src = ''.join(open(k + f).read() for f in os.listdir(k))
    ph = {x for x in re.findall('“([^”]+)”', json.dumps(steps, ensure_ascii=False)) if f'"{x}"' in src}
    return {'pc': pc, 'phone': ph, 'android': ph, 'both': pc & ph, 'any': pc | ph}


def check():
    w = words(); bad = []; n = 0
    for s in steps:
        for who, t in [*s['do'], ('any', s['then']), ('any', s['ifnot'])]:
            for x in re.findall('“([^”]+)”', t): n += 1; x in w[who] or bad.append(f'“{x}” is not in the app ({who}), step “{s["title"]}”')
    if not os.path.exists(D) or open(D).read() != page(): bad.append('docs/first-ten-minutes.md is not up to date: python3 dev/steps.py')
    return n, bad


if __name__ == '__main__':
    if '--check' not in sys.argv: open(D, 'w').write(page())
    n, bad = check(); print('\n'.join(bad) or f'all good: {len(steps)} steps, {n} names, all on the real buttons'); sys.exit(bool(bad))
