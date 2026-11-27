#!/usr/bin/env python3
"""Scaling of the Snowball engine with the number of spins N (Table VIII), on the cycle-level model (model/snowball_model,
upd 0: one flip per group of 16 and cycle, history-dependent inertia, field latencies 4 / 5 cycles as on the V80, G = N / 16
groups).

Instances: complete graphs with i.i.d. uniform +-1 weights: K1000, K4000, K8000 (instances/gen_complete.py, seed 20261127 + N,
instances/complete/) and WK2000_1 (the K_2000 instance of the paper). Schedule: the schedule of the V80 card (T 28 -> 5, q 6,
lambda 3.2, D 12) in units of sigma = sqrt(N - 1), the RMS row weight (option -sigma; at N = 2,000 it is the card's schedule);
only the run length K is selected per N. Target: the cut fraction of the paper's target, 33,000 / 33,337 (33,337: best known
cut of WK2000_1), times the reference cut of the instance: 33,337 for WK2000_1, otherwise the best cut of REF_N runs of REF_K
cycles with the same schedule.
Selection: K from KS on 256 tuning starts (IDs 900000..) by the smallest estimated TTS(0.99) in cycles, (K + OVH) * R,
R = max(1, ln 0.01 / ln(1 - p)); the list is extended by one value while the selection is on its upper or lower edge.
Holdout: the selected K on 1,024 starts (IDs 940000..), Clopper-Pearson 95% interval of p carried through TTS.
usage: run_nscale.py [--out DIR] [threads]; writes DIR/ns/<inst>/*.csv and DIR/nscale_summary.json (default DIR ./out).
Resumable. Paper: 128 threads (the results do not depend on it)."""
import argparse, json, math, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
BIN = os.path.join(ROOT, 'model', 'snowball_model')
_ap = argparse.ArgumentParser(description='TTS versus N (Table VIII)')
_ap.add_argument('--out', default=os.path.join(HERE, 'out'))
_ap.add_argument('threads', nargs='?', type=int, default=128)
_a = _ap.parse_args()
OUT = os.path.abspath(_a.out)
NTH = _a.threads


def inst_path(inst):
    return os.path.join(ROOT, 'instances', inst + '.rud') if inst == 'WK2000_1' else os.path.join(ROOT, 'instances', 'complete', inst + '.rud')
S2000 = math.sqrt(1999.0)
SCHED = dict(T0=28 / S2000, T1=5 / S2000, q=6 / S2000, lam=3.2)
FRAC, BEST2000 = 33000 / 33337, 33337
OVH = 435.68                       # cycles of a run beyond K on the card (image e, mean of the RW holdout)
KS = [2500, 3500, 5000, 7000, 10000, 14000, 20000]
REF_N, REF_K = 256, 200000
INST = [('K1000', 1000), ('WK2000_1', 2000), ('K4000', 4000), ('K8000', 8000)]
TUNE_ID, NTUNE, HOLD_ID, NHOLD, REF_ID, CAL_ID = 900000, 256, 940000, 1024, 980000, 1920000


def log(s):
    print(time.strftime('%H:%M:%S'), s, flush=True)


def run(inst, K, n, id0, tag):
    d = os.path.join(OUT, 'ns', inst); os.makedirs(d, exist_ok=True)
    f = os.path.join(d, tag + '.csv')
    if not (os.path.exists(f) and sum(1 for _ in open(f)) == n):
        tmp = f + '.part'
        if os.path.exists(tmp): os.remove(tmp)
        a = [BIN, '-g', inst_path(inst), '-sigma', '-T0', '%.9g' % SCHED['T0'], '-T1', '%.9g' % SCHED['T1'],
             '-q', '%.9g' % SCHED['q'], '-lam', '%g' % SCHED['lam'], '-K', str(K), '-ed', '12', '-L', '4', '-Lf', '5', '-ol', '16',
             '-calid', str(CAL_ID), '-n', str(n), '-id', str(id0), '-j', str(NTH), '-csv', tmp, '-tag', tag]
        out = subprocess.run(a, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=True).stdout.strip()
        os.replace(tmp, f)
        log(out[:300])
    rows = [l.strip().split(',') for l in open(f) if l.strip()]
    return [int(r[2]) for r in rows], [int(r[3]) for r in rows]


def est(K, cuts, tgt):
    n, k = len(cuts), sum(c >= tgt for c in cuts)
    p = k / n
    if k == 0: return math.inf, p
    return (K + OVH) * (1.0 if p >= 1 else max(1.0, math.log(0.01) / math.log(1 - p))), p


def binom_cdf(k, n, p):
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
    lo = 0.0 if k == 0 else bis(lambda p: 1 - binom_cdf(k - 1, n, p) >= a / 2)
    hi = 1.0 if k == n else bis(lambda p: binom_cdf(k, n, p) <= a / 2)
    return lo, hi


def main():
    os.makedirs(OUT, exist_ok=True)
    sf = os.path.join(OUT, 'nscale_summary.json')
    summ = json.load(open(sf)) if os.path.exists(sf) else {}
    summ.update(sched_sigma_units=SCHED, frac=FRAC, ovh=OVH, ref=dict(n=REF_N, K=REF_K), inst=summ.get('inst', {}))
    for inst, N in INST:
        s = summ['inst'].setdefault(inst, dict(N=N, G=(N + 15) // 16))
        rc, rf = run(inst, REF_K, REF_N, REF_ID, 'ref_K%d' % REF_K)
        ref = BEST2000 if inst == 'WK2000_1' else max(rc)
        tgt = math.ceil(FRAC * ref) if inst != 'WK2000_1' else 33000
        s.update(ref_best=max(rc), ref_mean=sum(rc) / len(rc), reference=ref, target=tgt)
        Ks, rows = list(KS), {}
        for _ in range(6):
            for K in Ks:
                if K in rows: continue
                c, fl = run(inst, K, NTUNE, TUNE_ID, 'tune_K%d' % K)
                e, p = est(K, c, tgt)
                rows[K] = dict(K=K, p=p, tts_cyc=e, mean=sum(c) / len(c), best=max(c), flips=sum(fl) / len(fl))
            ok = [r for r in rows.values() if not math.isinf(r['tts_cyc'])]
            best = min(ok, key=lambda r: (r['tts_cyc'], r['K'])) if ok else max(rows.values(), key=lambda r: r['mean'])
            if best['K'] == max(Ks): Ks.append(int(round(Ks[-1] * Ks[-1] / Ks[-2] / 100.0) * 100))
            elif best['K'] == min(Ks) and Ks[0] > 500: Ks.insert(0, int(round(Ks[0] * Ks[0] / Ks[1] / 100.0) * 100))
            else: break
        s['tune'] = sorted(rows.values(), key=lambda r: r['K']); s['selected_K'] = best['K']
        log('%s: ref %d target %d selected K %d (est %.4g cycles, p %.3f)' % (inst, ref, tgt, best['K'], best['tts_cyc'], best['p']))
        c, fl = run(inst, best['K'], NHOLD, HOLD_ID, 'hold_K%d' % best['K'])
        n, k = len(c), sum(x >= tgt for x in c)
        e, p = est(best['K'], c, tgt); lo, hi = cp_interval(k, n)
        R = lambda q: 1.0 if q >= 1 else max(1.0, math.log(0.01) / math.log(1 - q))
        s['holdout'] = dict(n=n, success=k, p=p, tts_cyc=e, tts_ms=e / 250e3, ci_cyc=[(best['K'] + OVH) * R(hi), (best['K'] + OVH) * R(lo) if lo > 0 else math.inf],
                            mean=sum(c) / n, best=max(c), flips=sum(fl) / n, flips_per_cycle=sum(fl) / n / best['K'])
        s['overall_best'] = max([max(rc)] + [r['best'] for r in rows.values()] + [max(c)])
        log('%s HOLDOUT: %d/%d TTS %.4g cycles = %.4g ms at 250 MHz; flips/cycle %.1f of G %d' % (inst, k, n, e, e / 250e3, s['holdout']['flips_per_cycle'], s['G']))
        json.dump(summ, open(sf, 'w'), indent=1, default=str)
    log('DONE')


if __name__ == '__main__':
    main()
