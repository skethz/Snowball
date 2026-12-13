#!/usr/bin/env python3
"""Coupling-precision instances: one 2,000-spin complete graph with Gaussian couplings at 8-bit precision and its reductions.
  orig  w = clamp(round(32 g), -127, 127), g ~ N(0, 1) i.i.d. per pair i < j (random.Random(20261127).gauss)
  B<b>  b bit planes per sign (the bit-plane representation of Section 4.2.4): w_b = clamp(round(s_b w), -(2^b - 1), 2^b - 1) with the
        scale s_b that minimizes sum (w - w_b / s_b)^2 (scan over s); B7 = orig (s = 1)
  sign  one bit per coupler, as the V80 image: w = +1 / -1 by the sign of g (no zero weight)
All files list the pairs in the same order ("n m", then "i j w", 1-based), so the cut of any final state can be scored on orig.
Writes <name>.rud and meta.json (scale, RMS coupling, zero fraction, max |w|) for Fig. 16 (generate.sh; SHA-256 in SHA256SUMS).
Python 3.6 compatible. usage: gen_precision.py [outdir]"""
import json
import math
import os
import random
import sys

N = 2000
out = sys.argv[1] if len(sys.argv) > 1 else '.'
rng = random.Random(20261127)
g = [rng.gauss(0.0, 1.0) for _ in range(N * (N - 1) // 2)]
w = [max(-127, min(127, int(round(32.0 * x)))) for x in g]


def quant(b):
    L = (1 << b) - 1
    if b >= 7:
        return 1.0, list(w)
    best = None
    for k in range(1, 400):
        s = k / 400.0 * (L / 32.0) * 2.0           # scan s over (0, 2 L / 32]
        e = 0.0
        for v in w[::97]:                           # subsample for the scan
            q = max(-L, min(L, int(round(s * v))))
            e += (v - q / s) ** 2
        if best is None or e < best[0]:
            best = (e, s)
    s = best[1]
    return s, [max(-L, min(L, int(round(s * v)))) for v in w]


sets = {'orig': (1.0, w), 'sign': (None, [1 if x >= 0 else -1 for x in g])}
for b in (1, 2, 3, 4):
    sets['B%d' % b] = quant(b)
meta = {}
for name, (s, ww) in sets.items():
    with open(os.path.join(out, name + '.rud'), 'w') as f:
        f.write('%d %d\n' % (N, len(ww)))
        k = 0
        for i in range(1, N + 1):
            for j in range(i + 1, N + 1):
                f.write('%d %d %d\n' % (i, j, ww[k])); k += 1
    rms = math.sqrt(sum(v * v for v in ww) / len(ww))
    meta[name] = dict(scale=s, rms=rms, zero_frac=sum(1 for v in ww if v == 0) / len(ww), max_abs=max(abs(v) for v in ww))
    print(name, meta[name], flush=True)
json.dump(meta, open(os.path.join(out, 'meta.json'), 'w'), indent=1)
