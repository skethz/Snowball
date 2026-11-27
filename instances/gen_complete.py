#!/usr/bin/env python3
"""Complete graph K_N with i.i.d. uniform +-1 weights (as WK2000_1), written as .rud ("n m", then "i j w", 1-based).
Table VIII uses K1000, K4000, K8000 with seed 20261127 + N (generate.sh; SHA-256 in SHA256SUMS).
usage: gen_complete.py N seed out.rud"""
import random, sys
N, seed, out = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
r = random.Random(seed)
with open(out, 'w') as f:
    f.write('%d %d\n' % (N, N * (N - 1) // 2))
    for i in range(1, N + 1):
        f.write(''.join('%d %d %d\n' % (i, j, 1 if r.getrandbits(1) else -1) for j in range(i + 1, N + 1)))
