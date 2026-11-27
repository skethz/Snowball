#!/usr/bin/env python3
"""TTS(0.99) of every measured V80 cohort of this study, from the per-trial records.
TTS = mean device time x max(1, ln 0.01 / ln(1 - p)); whole-run TTS uses ceil of the restart count.
The interval is the Clopper-Pearson 95% interval of p transformed to TTS (conditional on the mean device time).
usage: tts_table.py FILE.jsonl [LABEL] ...   (pairs) ; prints one JSON line per cohort"""
import json, math, sys

def beta_cdf(x, a, b):
    # regularised incomplete beta by continued fraction (Numerical Recipes)
    if x <= 0: return 0.0
    if x >= 1: return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    def cf(x, a, b):
        tiny = 1e-300; c = 1.0; d = 1 - (a + b) * x / (a + 1); d = tiny if abs(d) < tiny else d; d = 1 / d; h = d
        for m in range(1, 400):
            m2 = 2 * m
            aa = m * (b - m) * x / ((a + m2 - 1) * (a + m2)); d = 1 + aa * d; d = tiny if abs(d) < tiny else d
            c = 1 + aa / c; c = tiny if abs(c) < tiny else c; d = 1 / d; h *= d * c
            aa = -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1)); d = 1 + aa * d; d = tiny if abs(d) < tiny else d
            c = 1 + aa / c; c = tiny if abs(c) < tiny else c; d = 1 / d; de = d * c; h *= de
            if abs(de - 1) < 1e-14: break
        return h
    if x < (a + 1) / (a + b + 2): return math.exp(lb) * cf(x, a, b) / a
    return 1 - math.exp(lb) * cf(1 - x, b, a) / b

def beta_ppf(q, a, b):
    lo, hi = 0.0, 1.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if beta_cdf(mid, a, b) < q: lo = mid
        else: hi = mid
    return (lo + hi) / 2

def clopper_pearson(k, n, alpha=0.05):
    lo = 0.0 if k == 0 else beta_ppf(alpha / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta_ppf(1 - alpha / 2, k + 1, n - k)
    return lo, hi

def restarts(p):
    if p <= 0: return math.inf
    if p >= 1: return 1.0
    return max(1.0, math.log(0.01) / math.log(1 - p))

def cohort(path, label):
    if path.endswith('.csv'):      # engine sessions: trials.csv with final_success (primary rule) and device_ms
        import csv
        rec = [{'success': r['final_success'] == '1', 'device_ms': float(r['device_ms']), 'best': r.get('best_success') == '1'} for r in csv.DictReader(open(path))]
    else:
        rec = [json.loads(l) for l in open(path) if l.strip().startswith('{')]
        rec = [r for r in rec if 'success' in r]
    tkey = next((k for k in ('device_ms', 'launch_device_ms') if k in rec[0] and rec[0][k] is not None), None)
    n = len(rec); k = sum(1 for r in rec if r['success']); p = k / n
    t = sum(r[tkey] for r in rec) / n if tkey else float('nan')
    lo, hi = clopper_pearson(k, n)
    R = restarts(p)
    out = {'cohort': label, 'file': path, 'trials': n, 'successes': k, 'p': round(p, 4), 'p_ci95': [round(lo, 4), round(hi, 4)],
           'mean_device_ms': round(t, 6), 'tts99_ms': None if math.isinf(R) else round(t * R, 6),
           'tts99_whole_runs_ms': None if math.isinf(R) else round(t * math.ceil(R - 1e-12), 6),
           'tts99_ci95_ms': [None if hi <= 0 else round(t * restarts(hi), 6), None if lo <= 0 else round(t * restarts(lo), 6)]}
    if 'best' in rec[0]: out['best_state_successes'] = sum(1 for r in rec if r['best'])
    for key in ('exact', 'scores_agree'):
        if key in rec[0]: out[key + '_all'] = all(r.get(key) in (True, 'PASS') for r in rec)
    return out

if __name__ == '__main__':
    assert abs(clopper_pearson(5, 32)[0] - 0.0528) < 5e-4 and abs(clopper_pearson(5, 32)[1] - 0.3279) < 5e-4
    a = sys.argv[1:]
    for i in range(0, len(a), 2):
        print(json.dumps(cohort(a[i], a[i + 1] if i + 1 < len(a) else a[i])))
