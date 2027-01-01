#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The version stands in app.conf; Rust's own files must say the same.
dev/app-version.py        checks that
dev/app-version.py next   counts up by one: after every app that was handed out"""
import re, sys, os
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); F = {'app.conf': r'(?m)^version=(.+)$', 'pc/Cargo.toml': r'(?m)^version = "(.+)"$', 'pc/Cargo.lock': r'name = "pcinterlink"\nversion = "(.+)"'}
read = lambda f: open(f'{R}/{f}').read(); said = {f: re.search(x, read(f))[1] for f, x in F.items()}
new = v = said['app.conf']
assert re.fullmatch(r'\d+\.\d{1,2}\.\d{1,2}', v), v
if sys.argv[1:] == ['next']: a, b, c = map(int, v.split('.')); new = f'{a}.{b}.{c + 1}'; assert c < 99
if sys.argv[1:] in (['next'], ['same']):
    for f, x in F.items(): t = read(f); m = re.search(x, t); open(f'{R}/{f}', 'w').write(t[:m.start(1)] + new + t[m.end(1):])
    print('version', new)
elif len(set(said.values())) > 1: sys.exit(f'bad: different versions: {said}. dev/app-version.py same takes the one of app.conf')
else: print('all good: version', v)
