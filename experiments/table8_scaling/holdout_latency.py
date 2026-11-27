#!/usr/bin/env python3
"""Re-run the held-out measurement (1,024 starts, IDs 940000..) of the selected configuration of every latency in a latency
summary (default data/table8/latency.json) with the commands of run_latency2.py, and compare successes, mean cut and flips.
This checks the latency rows of Table VIII without repeating the selection search (whose path for L = 8 and 16 depended on
interrupted earlier runs, see run.sh). Cost: ~1 core-h for the three latencies.
usage: holdout_latency.py [--json FILE] [--out DIR] [threads]   (writes DIR/lat/L<L>/holdout.csv, default DIR ./out_holdout)"""
import argparse
import json
import os
import sys

import run_latency2 as rl

ap = argparse.ArgumentParser(description='Held-out check of the latency selections (Table VIII)')
ap.add_argument('--json', default=os.path.join(rl.ROOT, 'data', 'table8', 'latency.json'))
ap.add_argument('--out', default=os.path.join(rl.HERE, 'out_holdout'))
ap.add_argument('threads', nargs='?', type=int, default=os.cpu_count())
a = ap.parse_args()
ok = True
for L, s in sorted(json.load(open(a.json))['lat'].items(), key=lambda x: int(x[0])):
    L = int(L); c = s['selected']; h = s['holdout']
    d = os.path.join(os.path.abspath(a.out), 'lat', 'L%d' % L); os.makedirs(d, exist_ok=True)
    n, k, m, fl = rl.run_cfg(L, c, rl.NHOLD, rl.HOLD_ID, os.path.join(d, 'holdout.csv'), 'hold', a.threads)
    same = (n, k, m, fl) == (h['n'], h['success'], h['mean_cut'], h['flips'])
    ok &= same
    print('L%d %s: %d/%d mean %.4f flips %.1f (stored %d/%d mean %.4f flips %.1f) %s'
          % (L, c['tag'], k, n, m, fl, h['success'], h['n'], h['mean_cut'], h['flips'], 'same' if same else 'DIFFERENT'), flush=True)
sys.exit(0 if ok else 1)
