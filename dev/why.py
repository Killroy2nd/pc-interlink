# SPDX-License-Identifier: GPL-3.0-or-later
"""Says shortly what failed in the last dev/app-test.sh."""
import glob, os, re
for f in glob.glob(os.path.dirname(os.path.abspath(__file__)) + '/../phone/app/build/test-results/testDebugUnitTest/*.xml'):
    t = open(f).read()
    print(re.findall(r'<testsuite [^>]*>', t)[0][:200])
    for m in re.findall(r'<failure message="(.*?)" type.*?>(.*?)</failure>', t, re.S): print(m[0][:900], *[l for l in m[1].splitlines() if 'pcinterlink' in l or 'Caused' in l][:12], sep='\n')
m = re.search(r"<system-out><!\[CDATA\[(.*?)\]\]>", t, re.S); print(m and m[1][:4000])
