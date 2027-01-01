# SPDX-License-Identifier: GPL-3.0-or-later
"""Writes THIRD-PARTY.md: every part that ends up in the PC program or the phone app, with version and licence,
as cargo and Gradle know them. Ends with an error if one has no licence or one that is not in the list below."""
import glob, json, os, re, subprocess, sys
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# all of these may go into a program under GPL-3.0-or-later
FINE = {'MIT', 'Apache-2.0', 'ISC', 'BSD-3-Clause', 'BSD-2-Clause', 'Unicode-3.0', 'Zlib', 'Unlicense', '0BSD', 'CC0-1.0', 'MIT-0', 'BSL-1.0', 'Apache-2.0 WITH LLVM-exception'}


def run(*c):
    r = subprocess.run([R + '/dev/' + c[0], *c[1:]], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr[-3000:])
    return r.stdout


def fine(s):
    """Every part of an "and", one part of an "or"."""
    s = s.replace('/', ' OR ').strip()
    def split(s, w):
        d, o, a = 0, [], ''
        for t in re.split(r'(\(|\)|\s+' + w + r'\s+)', s):
            d += (t == '(') - (t == ')')
            if t.strip() == w and not d: o.append(a); a = ''
            else: a += t
        return o + [a]
    for w, f in ('OR', any), ('AND', all):
        p = split(s, w)
        if len(p) > 1: return f(fine(x) for x in p)
    s = s.strip()
    return fine(s[1:-1]) if s.startswith('(') and s.endswith(')') else s in FINE


m = json.loads(run('run.sh', 'cargo', 'metadata', '--format-version', '1', '--locked', '--filter-platform', 'x86_64-unknown-linux-gnu', '--manifest-path', R + '/pc/Cargo.toml'))
nodes = {n['id']: n for n in m['resolve']['nodes']}; seen = set(); todo = [m['resolve']['root']]
while todo:  # without what only the tests need
    i = todo.pop()
    if i in seen: continue
    seen.add(i); todo += [d['pkg'] for d in nodes[i]['deps'] if any(k['kind'] != 'dev' for k in d['dep_kinds'])]
rust = sorted((p['name'], p['version'], p['license'] or '') for p in m['packages'] if p['id'] in seen and p['source'])

tree = run('gradle.sh', ':app:dependencies', '--configuration', 'releaseRuntimeClasspath'); phone = set()
for g, a, v, w in re.findall(r'--- ([\w.\-]+):([\w.\-]+)(?::([\w.\-]+))?(?: -> ([\w.\-]+))?', tree):
    if v or w: phone.add((g, a, w or v))
homes = [R + '/tools/gradle-home', os.environ.get('GRADLE_USER_HOME') or os.path.expanduser('~/.gradle')]; rows = []
SHORT = {'The Apache Software License, Version 2.0': 'Apache-2.0', 'The Apache License, Version 2.0': 'Apache-2.0', 'Apache License, Version 2.0': 'Apache-2.0', 'Apache License 2.0': 'Apache-2.0'}


def pom(g, a, v):
    f = [x for h in homes for x in glob.glob(f'{h}/caches/modules-2/files-2.1/{g}/{a}/{v}/*/*.pom')]
    return open(f[0]).read() if f else ''
def licence(g, a, v, deep=0):
    t = pom(g, a, v); l = re.search(r'<licenses>.*?<name>(.*?)</name>', t, re.S)
    if l: return SHORT.get(l[1].strip(), l[1].strip())
    p = re.search(r'<parent>(.*?)</parent>', t, re.S)
    if p and deep < 4: return licence(*(re.search(f'<{k}>(.*?)</{k}>', p[1])[1].strip() for k in ('groupId', 'artifactId', 'version')), deep + 1)
    return ''


for g, a, v in sorted(phone): rows.append((g + ':' + a, v, licence(g, a, v)))
bad = [x for x in rust + rows if not fine(x[2])]
table = lambda l: '| Part | Version | Licence |\n|---|---|---|\n' + ''.join(f'| {a} | {b} | {c} |\n' for a, b, c in l)
open(R + '/THIRD-PARTY.md', 'w').write(f'''# Parts made by others

Written by `dev/licences.py` from what the builds really use. All of it may go into a program under GPL-3.0-or-later.

## In this repository

| Part | Version | Licence |
|---|---|---|
| Barlow and Barlow Semi Condensed, typeface by The Barlow Project Authors (`shared/fonts`, and inside `design/index.html`) | 1.4 | OFL-1.1, text in `shared/fonts/OFL.txt` |
| Gradle wrapper (`phone/gradlew`, `phone/gradlew.bat`, `phone/gradle/wrapper`) | 9.9.4 | Apache-2.0 |

## Used from the system by the PC window

GTK 4, libadwaita, PyGObject, Pango (LGPL-2.1-or-later), Graphene (MIT) and Python (PSF-2.0). Not delivered with this project.

## In the PC program (Rust, {len(rust)} crates)

{table(rust)}
## In the phone app ({len(rows)} libraries)

{table(rows)}
## Only for building and testing, not in the apps

Gradle, Kotlin and the Android Gradle plugin (Apache-2.0), JUnit 4 (EPL-1.0), Robolectric (MIT), tempfile (MIT or Apache-2.0), Weston (MIT).
''')
print(len(rust), 'crates,', len(rows), 'libraries;', 'not clear: ' + repr(bad) if bad else 'all fit GPL-3.0-or-later'); sys.exit(bool(bad))
