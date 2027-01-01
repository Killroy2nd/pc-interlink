# SPDX-License-Identifier: GPL-3.0-or-later
"""A QR code from text, after the published standard (ISO/IEC 18004): bytes, error correction level M."""

# (codewords for correction per block, [(blocks, data codewords), ...]) for versions 1 to 20, level M
_M = [(10, [(1, 16)]), (16, [(1, 28)]), (26, [(1, 44)]), (18, [(2, 32)]), (24, [(2, 43)]), (16, [(4, 27)]), (18, [(4, 31)]),
      (22, [(2, 38), (2, 39)]), (22, [(3, 36), (2, 37)]), (26, [(4, 43), (1, 44)]), (30, [(1, 50), (4, 51)]), (22, [(6, 36), (2, 37)]),
      (22, [(8, 37), (1, 38)]), (24, [(4, 40), (5, 41)]), (24, [(5, 41), (5, 42)]), (28, [(7, 45), (3, 46)]), (28, [(10, 46), (1, 47)]),
      (26, [(9, 43), (4, 44)]), (26, [(3, 44), (11, 45)]), (26, [(3, 41), (13, 42)])]
_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _EXP[_i + 255] = _x; _LOG[_x] = _i
    _x = _x << 1 ^ (0x11D if _x & 128 else 0)


def _correction(data, n):
    g = [1]
    for i in range(n):  # times (x + 2^i)
        g = [a ^ b for a, b in zip(g + [0], [0] + [_EXP[_LOG[c] + i] if c else 0 for c in g])]
    r = list(data) + [0] * n
    for i in range(len(data)):
        if f := r[i]:
            for j, c in enumerate(g):
                if c: r[i + j] ^= _EXP[_LOG[c] + _LOG[f]]
    return r[len(data):]


def _bch(v, poly, n):
    r = v << n
    while r.bit_length() > n: r ^= poly << r.bit_length() - n - 1
    return v << n | r


_MASKS = [lambda y, x: (y + x) % 2, lambda y, x: y % 2, lambda y, x: x % 3, lambda y, x: (y + x) % 3, lambda y, x: (y // 2 + x // 3) % 2,
          lambda y, x: y * x % 2 + y * x % 3, lambda y, x: (y * x % 2 + y * x % 3) % 2, lambda y, x: ((y + x) % 2 + y * x % 3) % 2]


def _ugly(m):
    n, p = len(m), 0
    for rows in (m, [list(c) for c in zip(*m)]):
        for r in rows:
            run = 1
            for a, b in zip(r, r[1:] + [None]):
                if a == b: run += 1
                else: p += run - 2 if run >= 5 else 0; run = 1
            s = ''.join('1' if c else '0' for c in r)
            for q in ('10111010000', '00001011101'):
                p += 40 * sum(s.startswith(q, i) for i in range(n - 10))
    p += 3 * sum(m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1] for y in range(n - 1) for x in range(n - 1))
    dark = sum(map(sum, m)) * 100 / n / n
    return p + int(abs(dark - 50) / 5) * 10


def make(text):
    """Rows of True (dark) and False."""
    b = text.encode()
    for v, (ec, blocks) in enumerate(_M, 1):
        room = sum(n * d for n, d in blocks)
        head = 4 + (8 if v < 10 else 16)
        if head + 8 * len(b) <= room * 8: break
    else: raise ValueError('too long for a code')
    bits = '0100' + format(len(b), f'0{head - 4}b') + ''.join(format(c, '08b') for c in b)
    bits += '0' * min(4, room * 8 - len(bits)); bits += '0' * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [0xEC, 0x11] * room; data = data[:room]
    parts, i = [], 0
    for n, d in blocks:
        for _ in range(n): parts.append(data[i:i + d]); i += d
    checks = [_correction(p, ec) for p in parts]
    out = [p[i] for i in range(max(map(len, parts))) for p in parts if i < len(p)] + [c[i] for i in range(ec) for c in checks]

    n = 17 + 4 * v
    m, fixed = [[False] * n for _ in range(n)], [[False] * n for _ in range(n)]
    def put(y, x, on):
        if 0 <= y < n and 0 <= x < n: m[y][x] = bool(on); fixed[y][x] = True
    for cy, cx in ((3, 3), (3, n - 4), (n - 4, 3)):
        for y in range(-4, 5):
            for x in range(-4, 5): put(cy + y, cx + x, max(abs(y), abs(x)) in (0, 1, 3))
    for i in range(8, n - 8): put(6, i, i % 2 == 0); put(i, 6, i % 2 == 0)
    if v > 1:
        k = v // 7 + 2
        step = 0 if k == 2 and v == 1 else (26 if v == 32 else (v * 4 + k * 2 + 1) // (k * 2 - 2) * 2)
        at = [6] + [n - 7 - i * step for i in range(k - 1)][::-1]
        for cy in at:
            for cx in at:
                if (cy, cx) in ((6, 6), (6, n - 7), (n - 7, 6)): continue
                for y in range(-2, 3):
                    for x in range(-2, 3): put(cy + y, cx + x, max(abs(y), abs(x)) != 1)
    def form(mask):
        f = _bch(0b00 << 3 | mask, 0x537, 10) ^ 0x5412
        g = lambda i: f >> i & 1
        for i in range(6): put(i, 8, g(i)); put(8, n - 1 - i, g(i))
        put(7, 8, g(6)); put(8, 8, g(7)); put(8, 7, g(8)); put(8, n - 7, g(6)); put(8, n - 8, g(7))
        for i in range(9, 15): put(8, 14 - i, g(i))
        for i in range(8, 15): put(n - 15 + i, 8, g(i))
        put(n - 8, 8, 1)
    form(0)
    if v >= 7:
        w = _bch(v, 0x1F25, 12)
        for i in range(18): put(i // 3, n - 11 + i % 3, w >> i & 1); put(n - 11 + i % 3, i // 3, w >> i & 1)
    stream = [c >> 7 - i & 1 for c in out for i in range(8)]
    k, up = 0, True
    for x in range(n - 1, 0, -2):
        if x <= 6: x -= 1
        for y in (range(n - 1, -1, -1) if up else range(n)):
            for c in (x, x - 1):
                if not fixed[y][c]: m[y][c] = bool(k < len(stream) and stream[k]); k += 1
        up = not up
    best = None
    for i, f in enumerate(_MASKS):
        form(i)
        t = [[c != (not fixed[y][x] and f(y, x) == 0) for x, c in enumerate(r)] for y, r in enumerate(m)]
        if best is None or _ugly(t) < best[0]: best = (_ugly(t), t)
    return best[1]
