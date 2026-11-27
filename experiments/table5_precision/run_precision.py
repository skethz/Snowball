#!/usr/bin/env python3
"""Coupling-precision experiment (Table V) on the cycle-level model (model/snowball_model, the Snowball rule: one flip per group
and cycle, history-dependent inertia, field latencies 4/5, K = 7,000 cycles as the V80 image). Instances from
instances/gen_precision.py (instances/precision/): the 8-bit Gaussian complete graph (orig = B7) and its reductions to b bit
planes per sign (B1..B4) and to one bit per coupler (sign, the V80 format).
Every reduction is solved as it is and its final states are scored on the original couplings (-evalg orig.rud).
Schedule per instance: the grid T0 in {28, 40}, T1 in {3, 5}, q in {6, 8} (lambda 3.2) of the +-1 instance, in units of the RMS
coupling r of the instance (T0, T1, q times r; lambda times r^2, so that the calibrated inertia scales like q); the threshold
registers are widened by xb = ceil(log2 r) + 1 bits. Selection on 256 tuning starts (IDs 900000-900255) by the mean cut on the
original couplings; the selected schedule is measured on 1,024 held-out starts (IDs 940000-941023).
usage: run_precision.py [--out DIR] [jobs] [threads per job]; writes DIR/tune/<inst>/<tag>.csv, DIR/holdout/<inst>.csv,
DIR/summary.json (default DIR ./out). Paper: 5 jobs x 8 threads (the results do not depend on them)."""
import argparse
import concurrent.futures as cf
import json
import math
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
BIN = os.path.join(ROOT, 'model', 'snowball_model')
INSTDIR = os.path.join(ROOT, 'instances', 'precision')
_ap = argparse.ArgumentParser(description='Coupling precision (Table V)')
_ap.add_argument('--out', default=os.path.join(HERE, 'out'))
_ap.add_argument('jobs', nargs='?', type=int, default=5)
_ap.add_argument('threads', nargs='?', type=int, default=8)
_a = _ap.parse_args()
OUT = os.path.abspath(_a.out)
JOBS = _a.jobs
NTH = _a.threads
K, TUNE_ID, NTUNE, HOLD_ID, NHOLD, CAL_ID = 7000, 900000, 256, 940000, 1024, 1920000
INST = ['sign', 'B1', 'B2', 'B3', 'B4', 'orig']
GRID = [dict(T0=a, T1=b, q=c, lam=3.2) for a in (28, 40) for b in (3, 5) for c in (6, 8)]
META = json.load(open(os.path.join(INSTDIR, 'meta.json')))


def args_of(inst, c, n, id0, csvf, tag):
    r = META[inst]['rms']; xb = max(0, int(math.ceil(math.log2(max(r, 1.0))))) + 1
    return [BIN, '-g', os.path.join(INSTDIR, inst + '.rud'), '-evalg', os.path.join(INSTDIR, 'orig.rud'), '-xb', str(xb),
            '-T0', '%.6g' % (c['T0'] * r), '-T1', '%.6g' % (c['T1'] * r), '-q', '%.6g' % (c['q'] * r), '-lam', '%.6g' % (c['lam'] * r * r),
            '-K', str(K), '-ed', '12', '-L', '4', '-Lf', '5', '-ol', '16', '-calid', str(CAL_ID), '-n', str(n), '-id', str(id0),
            '-j', str(NTH), '-csv', csvf, '-tag', tag]


def tag_of(c):
    return 'T%g_%g_q%g_l%g' % (c['T0'], c['T1'], c['q'], c['lam'])


def tally(f):
    rows = [l.strip().split(',') for l in open(f) if l.strip()]
    return [int(r[2]) for r in rows], [int(r[4]) for r in rows], [int(r[3]) for r in rows]


def run_cfg(inst, c, n, id0, f, tag):
    if not (os.path.exists(f) and sum(1 for _ in open(f)) == n):
        tmp = f + '.part'
        if os.path.exists(tmp): os.remove(tmp)
        subprocess.run(args_of(inst, c, n, id0, tmp, tag), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=True)
        os.replace(tmp, f)
    return tally(f)


def main():
    log = lambda s: print(time.strftime('%H:%M:%S'), s, flush=True)
    summ = {'K': K, 'grid': GRID, 'meta': META, 'inst': {}}
    with cf.ThreadPoolExecutor(JOBS) as ex:
        futs = {}
        for inst in INST:
            d = os.path.join(OUT, 'tune', inst); os.makedirs(d, exist_ok=True)
            for c in GRID:
                futs[(inst, tag_of(c))] = ex.submit(run_cfg, inst, c, NTUNE, TUNE_ID, os.path.join(d, tag_of(c) + '.csv'), tag_of(c))
        for inst in INST:
            rows = []
            for c in GRID:
                cq, co, fl = futs[(inst, tag_of(c))].result()
                rows.append(dict(c, tag=tag_of(c), mean_orig=sum(co) / len(co), best_orig=max(co), mean_q=sum(cq) / len(cq)))
            best = max(rows, key=lambda r: (r['mean_orig'], r['best_orig']))
            summ['inst'][inst] = dict(tune=rows, selected=best)
            log('%s: selected %s mean orig cut %.1f' % (inst, best['tag'], best['mean_orig']))
        os.makedirs(os.path.join(OUT, 'holdout'), exist_ok=True)
        hf = {inst: ex.submit(run_cfg, inst, summ['inst'][inst]['selected'], NHOLD, HOLD_ID, os.path.join(OUT, 'holdout', inst + '.csv'), inst)
              for inst in INST}
        for inst in INST:
            cq, co, fl = hf[inst].result()
            summ['inst'][inst]['holdout'] = dict(n=len(co), mean_orig=sum(co) / len(co), best_orig=max(co), min_orig=min(co),
                                                 mean_q=sum(cq) / len(cq), flips=sum(fl) / len(fl))
            log('HOLDOUT %s: mean orig %.1f best %d' % (inst, sum(co) / len(co), max(co)))
    json.dump(summ, open(os.path.join(OUT, 'summary.json'), 'w'), indent=1)
    log('DONE')


if __name__ == '__main__':
    main()
