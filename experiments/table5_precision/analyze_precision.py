#!/usr/bin/env python3
"""Summary of the coupling-precision experiment (Table V) from the output of run_precision.py (summary.json, tune/, holdout/).
Reference: the best cut on the original couplings over every run (tuning and holdout). For each instance: held-out mean cut /
reference, the fraction of held-out runs within EPS of the reference, and TTS(0.99) to that target with
t_a = (7000 + 435.68) / 250 MHz (Clopper-Pearson 95% interval). Writes DIR/precision_summary.json (or -o FILE).
usage: analyze_precision.py [EPS] [DIR] [-o FILE]   (EPS default 0.01, as in the paper; DIR default data/table5)"""
import argparse
import csv
import glob
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_ap = argparse.ArgumentParser(description='Summary of the coupling-precision experiment (Table V)')
_ap.add_argument('eps', nargs='?', type=float, default=0.01)
_ap.add_argument('dir', nargs='?', default=os.path.join(HERE, '..', '..', 'data', 'table5'))
_ap.add_argument('-o', '--out')
_a = _ap.parse_args()
here = os.path.abspath(_a.dir)
# Clopper-Pearson interval: the functions of ../table4_ablation/run_ablation.py
def binom_cdf(k, n, p):   # P(X <= k)
    if p <= 0: return 1.0
    if p >= 1: return 0.0 if k < n else 1.0
    lp, lq = math.log(p), math.log1p(-p)
    return min(1.0, sum(math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq) for i in range(k + 1)))


def cp_interval(k, n, a=0.05):
    def bis(f):
        lo, hi = 0.0, 1.0
        for _ in range(100):
            m = (lo + hi) / 2
            if f(m): hi = m
            else: lo = m
        return (lo + hi) / 2
    lo = 0.0 if k == 0 else bis(lambda p: 1 - binom_cdf(k - 1, n, p) >= a / 2)     # smallest p with P(X >= k) >= a/2
    hi = 1.0 if k == n else bis(lambda p: binom_cdf(k, n, p) <= a / 2)              # smallest p with P(X <= k) <= a/2
    return lo, hi



EPS = _a.eps
S = json.load(open(os.path.join(here, 'summary.json')))
ta = (S['K'] + 435.68) / 250e6 * 1e3
allc = []
for f in glob.glob(os.path.join(here, 'tune', '*', '*.csv')) + glob.glob(os.path.join(here, 'holdout', '*.csv')):
    allc += [int(r[4]) for r in csv.reader(open(f)) if r]
ref = max(allc)
tgt = math.ceil((1 - EPS) * ref)
out = dict(ref=ref, eps=EPS, target=tgt, ta_ms=ta, runs_total=len(allc), inst={})
for inst in ['sign', 'B1', 'B2', 'B3', 'B4', 'orig']:
    co = [int(r[4]) for r in csv.reader(open(os.path.join(here, 'holdout', inst + '.csv'))) if r]
    n, k = len(co), sum(c >= tgt for c in co)
    p = k / n
    tts = math.inf if k == 0 else (ta if p >= 1 else ta * max(1.0, math.log(0.01) / math.log(1 - p)))
    lo, hi = cp_interval(k, n)
    t_hi = ta * max(1.0, math.log(0.01) / math.log(1 - lo)) if lo > 0 else math.inf
    t_lo = ta * max(1.0, math.log(0.01) / math.log(1 - hi)) if hi < 1 else ta
    m = S['meta'][inst]
    out['inst'][inst] = dict(n=n, success=k, p=p, mean_ratio=sum(co) / n / ref, best_ratio=max(co) / ref, min_ratio=min(co) / ref,
                             tts_ms=tts, tts_ci_ms=[t_lo, t_hi], rms=m['rms'], max_abs=m['max_abs'], zero_frac=m['zero_frac'],
                             selected=S['inst'][inst]['selected']['tag'])
    print(f"{inst:5s} mean {100 * sum(co) / n / ref:7.3f}%  best {100 * max(co) / ref:7.3f}%  within {100 * EPS:.2f}%: {k:4d}/{n}  "
          f"TTS {tts:.4g} ms [{t_lo:.4g}, {t_hi:.4g}]  ({S['inst'][inst]['selected']['tag']})")
print('reference', ref, 'target', tgt, 'over', len(allc), 'runs')
json.dump(out, open(_a.out or os.path.join(here, 'precision_summary.json'), 'w'), indent=1, default=str)
