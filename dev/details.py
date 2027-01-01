# SPDX-License-Identifier: GPL-3.0-or-later
"""Where the long description stands: docs/DETAILS.md once the front page (README.md) is a short one, until then README.md.

  python3 dev/details.py --move [FOLDER]  copies README.md whole to docs/DETAILS.md, with its links made right for there.
                                          README.md stays as it is, ready to be replaced. Never overwrites."""
import os, re, sys
R = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def where(r=R): return 'docs/DETAILS.md' if os.path.exists(r + '/docs/DETAILS.md') else 'README.md'


def moved(t):
    """Links as seen from docs/: our own files one up, those in docs/ beside it; web addresses and headings stay."""
    return re.sub(r'(\]\(|(?:src|href)=")(?![a-z]+:|#)([^)"]+)', lambda m: m[1] + (m[2][5:] if m[2].startswith('docs/') else '../' + m[2]), t)


if __name__ == '__main__':
    if sys.argv[1:2] != ['--move'] or len(sys.argv) > 3: sys.exit(__doc__)
    r = sys.argv[2] if len(sys.argv) > 2 else R; d = r + '/docs/DETAILS.md'
    if os.path.exists(d): sys.exit('docs/DETAILS.md is there already: left alone')
    open(d, 'w').write(moved(open(r + '/README.md').read())); print('written: docs/DETAILS.md. Now: python3 dev/steps.py, then replace README.md')
