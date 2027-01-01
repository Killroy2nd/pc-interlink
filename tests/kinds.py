# SPDX-License-Identifier: GPL-3.0-or-later
"""The messages named in docs/protocol.md and in the code must be the same, and so must the fields that are sent.

  python3 tests/kinds.py"""
import glob, os, re, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LEFT_OUT = {('press', 'b')}  # understood, but this project's phone only holds the left button
INSIDE = {'ask', 'let_go'}  # from one part of the PC program to another, never on the line


def block(t, i, a='{', b='}'):
    """From the bracket at i to its partner; strings are stepped over."""
    d, j = 0, i
    while j < len(t):
        if t[j] == '"':
            j += 1
            while t[j] != '"': j += 1 + (t[j] == '\\')
        elif t[j] == a: d += 1
        elif t[j] == b:
            d -= 1
            if not d: return t[i:j + 1]
        j += 1
    raise ValueError('no end')


def arms(b, arrow):
    """The strings before the arrows of a match or when, without what is nested in it."""
    o = set(); d = 0; line = ''; j = 1
    while j < len(b) - 1:
        c = b[j]
        if c == '"':
            k = j + 1
            while b[k] != '"': k += 1 + (b[k] == '\\')
            if not d: line += b[j:k + 1]
            j = k + 1; continue
        if c in '{([': d += 1
        elif c in '})]':
            d -= 1
            if not d and c == '}': line = ''
        elif not d and b.startswith(arrow, j):
            o |= set(re.findall(r'"([a-z_]+)"', line.split(' if ')[0])); line = ''; j += 2; continue
        elif not d and c in ',\n;': line = line if line.rstrip().endswith(('"', '|', ',')) and c != ';' else ''
        if not d: line += c
        j += 1
    return o


def code():
    sent, heard = {}, set()
    def out(k, fields, where): sent.setdefault(k, {}).setdefault(where, set()).update(fields)
    for f in glob.glob(ROOT + '/pc/src/*.rs'):
        t = re.split(r'#\[cfg\(test\)\]', open(f).read())[0]; t = re.sub(r"'(\\?.)'", "' '", re.sub(r'(?m)^\s*//.*', '', t)); n = os.path.basename(f)
        for m in re.finditer(r'json!\((\{"t": )', t):
            b = block(t, m.start(1)); k = re.match(r'\{"t": "([a-z_]+)"', b)
            if k: out(k[1], set(re.findall(r'"([a-z_]+)":', b)) - {'t'}, n)
            else: out('', {b[:60]}, n)
        for k in re.findall(r'\["t"\] = "([a-z_]+)"', t) + re.findall(r'\["t"\], [^)]*\) = \("([a-z_]+)"', t): out(k, set(), n)
        heard |= set(re.findall(r'\["t"\] == "([a-z_]+)"', t)) | set(re.findall(r'expect\(&mut r, "([a-z_]+)"', t))
        for m in re.finditer(r'match \(?\w+\["t"\]\.as_str\(\)[^{]*(\{)', t): heard |= arms(block(t, m.start(1)), '=>')
    # heard_remote looks at it through a variable
        for m in re.finditer(r'let t = \w+\["t"\]\.as_str\(\)[^;]*;\s*match t (\{)', t): heard |= arms(block(t, m.start(1)), '=>')
    for f in glob.glob(ROOT + '/phone/core/src/main/kotlin/*.kt') + glob.glob(ROOT + '/phone/app/src/main/kotlin/*.kt'):
        t = re.sub(r"'(\\?.)'", "' '", re.sub(r'(?m)^\s*(//|\*|/\*).*', '', open(f).read())); n = os.path.basename(f)
        for m in re.finditer(r'\bmsg(\()"([a-z_]+)"', t): out(m[2], set(re.findall(r'"([a-z_]+)" to ', block(t, m.start(1), '(', ')'))), n)
        # the remote's own short way: Far.say(device, "kind", fields ...)
        for m in re.finditer(r'\bFar\.say(\()[\w.]+, "([a-z_]+)"', t): out(m[2], set(re.findall(r'"([a-z_]+)" to ', block(t, m.start(1), '(', ')'))), n)
        heard |= set(re.findall(r'(?:\.t|text\("t"\)) == "([a-z_]+)"', t)) | set(re.findall(r'\b(?:expect|wait)\("([a-z_]+)"\)', t))
        for m in re.finditer(r'when \((?:\w+\.t|\w+\.text\("t"\))\) (\{)', t): heard |= arms(block(t, m.start(1)), '->')
    for m in re.finditer(r"msg=(\{'t': '([a-z_]+)')", open(ROOT + '/pc/window/app.py').read()):
        t = open(ROOT + '/pc/window/app.py').read(); out(m[2], set(re.findall(r"'([a-z_]+)':", block(t, m.start(1)))) - {'t'}, 'app.py')
    return sent, heard


def paper():
    o = {}
    for l in open(ROOT + '/docs/protocol.md'):
        c = [x.strip() for x in l.split('|')]
        for a, x in enumerate(c[1:3], 1):
            if re.fullmatch(r'`[a-z_]+`(, `[a-z_]+`)*', x) and l.startswith('|') and not (a == 2 and re.match('`', c[1])):
                for k in re.findall(r'`([a-z_]+)`', x):
                    assert k not in o, k + ' stands there twice'
                    o[k] = set(re.findall(r'[a-z_]+', ' '.join(re.findall(r'`([^`]+)`', c[a + 1])))) , set(re.findall(r'[a-z_]+', ' '.join(re.findall(r'`([^`]+)`', l))))
                break
    return o


def main():
    (sent, heard), there = code(), paper(); bad = []
    used = (set(sent) | heard) - INSIDE - {''}
    assert len(used) > 40, 'the code is not being read any more'
    bad += [f'{k}: in the code, not in protocol.md' for k in sorted(used - set(there))]
    bad += [f'{k}: in protocol.md, not in the code' for k in sorted(set(there) - used)]
    bad += [f'{k}: sent, but nobody listens' for k in sorted(set(sent) - heard - INSIDE - {''})]
    bad += [f'{k}: somebody listens, but nobody sends it' for k in sorted(heard - set(sent) - INSIDE)]
    for k, by in sent.items():
        for where, fields in by.items():
            if k in there and (x := fields - there[k][1]): bad.append(f'{k}: {where} sends {", ".join(sorted(x))}, not in protocol.md')
    for k, (own, _) in there.items():
        all_ = set().union(*sent.get(k, {'': set()}).values())
        # put together in several places, or passed on whole
        if k not in ('hello', 'pair_start', 'power_is') and (x := {f for f in own - all_ if (k, f) not in LEFT_OUT}): bad.append(f'{k}: {", ".join(sorted(x))} in protocol.md, but nobody sends it')
    print('\n'.join(bad) or f'all good: {len(used)} kinds of messages, the same in protocol.md and in the code'); return bool(bad)


if __name__ == '__main__': sys.exit(main())
