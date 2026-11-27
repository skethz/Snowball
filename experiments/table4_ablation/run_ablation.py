#!/usr/bin/env python3
"""K2000 ablation (Table IV) under one condition (roulette-wheel mode, target signed cut >= 33,000 on WK2000_1, final state).

Every variant runs on the same engine model (model/snowball_model, bit-exact with the V80 board for upd 0), the same clock
(250 MHz, t_a = (K + 435.68) / 250 MHz, 435.68 cycles = mean run overhead of the 1,024 held-out board runs in roulette-wheel
mode), the same field latencies (4 / 5 cycles), the same tuning starts (IDs 900000..900255), the same selection rule and the same
1,024 held-out starts (IDs 940000..941023, those of the board).

Variants: update rule x inertia
  update: step  = one flip per cycle for the whole system (upd 1),
          group = one flip per group of 16 and cycle (upd 0, Snowball),
          all   = every accepting spin flips (upd 2);
  inertia: none (q = 0), constant (q, lambda = 0), history (q, lambda, D = 12; schedule calibrated on 16 runs from ID 1920000).

Tuning: full grid T0 x T1 x K (x q) (x lambda), 256 starts per configuration; estimated TTS(0.99) =
t_a * max(1, ln 0.01 / ln(1 - p)), p = successes / 256; the configuration with the smallest estimate is selected (ties: larger
mean cut, then smaller K; if no start succeeds anywhere: the largest mean cut). If the selected value of a parameter lies on
the edge of its list, the list is extended by one value in that direction and the grid completed, until the selection is
inside every list or a list reaches its bound.
Holdout: the selected configuration once on the 1,024 held-out starts; Clopper-Pearson 95% interval of p carried through TTS.

Check first (keys of summary.json): image_d: the V80 schedule data/v80/sched/p_K7000_l3.2_T28.txt on the held-out starts
gives the board's 995/1,024; image_a: the constant-inertia configuration of the first V80 image (K 12,000, T 40 -> 6, q 8,
IDs 910000..) gives that board's 933/1,024; grid_point_is_image_d_schedule: the grid point T 28->5, q 6, lambda 3.2, K 7,000
calibrates to that schedule file.

usage: run_ablation.py [--out DIR] [jobs] [threads per job] [variants, comma-separated]; writes DIR/tune/<variant>/<tag>.csv,
DIR/holdout/<variant>.csv, DIR/summary.json (default DIR ./out), log on stdout. Resumable: finished configurations are not run
again. Paper (run.sh): jobs x threads 8 x 16 for the group and all variants, 4 x 16 for step_history, 5 x 8 for step_none and
step_constant, each in its own DIR, merged by merge_ablation.py. The results do not depend on jobs and threads.
"""
import concurrent.futures as cf
import argparse, csv, json, math, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
BIN = os.path.join(ROOT, 'model', 'snowball_model')
G = os.path.join(ROOT, 'instances', 'WK2000_1.rud')
SCHED_D = os.path.join(ROOT, 'data', 'v80', 'sched', 'p_K7000_l3.2_T28.txt')   # the V80 schedule (K 7000, T 28 -> 5, q 6, lambda 3.2)
TARGET, OVH, CLK = 33000, 435.68, 250e6
_ap = argparse.ArgumentParser(description='K2000 ablation (Table IV)')
_ap.add_argument('--out', default=os.path.join(HERE, 'out'))
_ap.add_argument('jobs', nargs='?', type=int, default=8)
_ap.add_argument('threads', nargs='?', type=int, default=16)
_ap.add_argument('variants', nargs='?')
_a = _ap.parse_args()
OUT = os.path.abspath(_a.out)
JOBS = _a.jobs
NTH = _a.threads
ONLY = set(_a.variants.split(',')) if _a.variants else None   # run only these variants (e.g. step_none,step_constant)
TUNE_ID, NTUNE, HOLD_ID, NHOLD, CAL_ID = 900000, 256, 940000, 1024, 1920000
UPD = {'step': 1, 'group': 0, 'all': 2}
KS = {'step': [280000, 400000, 560000], 'group': [5000, 7000, 10000, 14000], 'all': [1000, 1400, 2000, 2800]}
BASE = {'T0': [12, 20, 28, 40], 'T1': [2, 3, 5, 7]}
QC, QH, LH = [4, 6, 8, 12], [4, 6, 8], [1.6, 3.2, 6.4]
MAXR = {'step': 2}   # grid rounds (first grid + extensions) of the single-flip variants, whose runs are 40-110x longer
BOUNDS = {'K': (500, 2000000), 'T0': (6, 96), 'T1': (0.5, 14), 'q': (1, 24), 'lam': (0.4, 25.6)}


def fmt(v):
    return ('%g' % v)


def tag_of(c):
    return 'K%d_T%s_%s_q%s_l%s' % (c['K'], fmt(c['T0']), fmt(c['T1']), fmt(c['q']), fmt(c['lam']))


def args_of(upd, c, n, id0, csvf, tag, nth):
    return [BIN, '-g', G, '-upd', str(UPD[upd]), '-T0', fmt(c['T0']), '-T1', fmt(c['T1']), '-q', fmt(c['q']), '-lam', fmt(c['lam']),
            '-K', str(c['K']), '-ed', '12', '-L', '4', '-Lf', '5', '-ol', '16', '-calid', str(CAL_ID), '-n', str(n), '-id', str(id0),
            '-j', str(nth), '-csv', csvf, '-tag', tag]


def tally(csvf):
    cuts = [int(r[2]) for r in csv.reader(open(csvf)) if r]
    return len(cuts), sum(c >= TARGET for c in cuts), sum(cuts) / max(1, len(cuts))


def tts(K, n, k):
    ta = (K + OVH) / CLK * 1e3
    if k == 0:
        return ta, math.inf
    p = k / n
    return ta, ta * max(1.0, math.log(0.01) / math.log(1 - p)) if p < 1 else ta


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


def grid_lists(upd, inertia):
    L = {'K': list(KS[upd]), 'T0': list(BASE['T0']), 'T1': list(BASE['T1'])}
    if upd == 'step':   # one run is 30-80x longer than in the other variants: two values per list to start, same edge extension
        L['T0'], L['T1'] = [28, 40], [3, 5]
        if inertia == 'none': L['q'], L['lam'] = [0], [0]
        elif inertia == 'constant': L['q'], L['lam'] = [6, 12], [0]
        else: L['q'], L['lam'] = [6, 12], [1.6, 6.4]
        return L
    if inertia == 'none': L['q'], L['lam'] = [0], [0]
    elif inertia == 'constant': L['q'], L['lam'] = list(QC), [0]
    else: L['q'], L['lam'] = list(QH), list(LH)
    return L


def configs(L):
    out = []
    for K in L['K']:
        for T0 in L['T0']:
            for T1 in L['T1']:
                if T1 >= T0: continue
                for q in L['q']:
                    for lam in L['lam']:
                        out.append(dict(K=K, T0=T0, T1=T1, q=q, lam=lam))
    return out


def run_tune(upd, inertia, c):
    d = os.path.join(OUT, 'tune', f'{upd}_{inertia}'); os.makedirs(d, exist_ok=True)
    tag = tag_of(c); f = os.path.join(d, tag + '.csv')
    if os.path.exists(f) and sum(1 for _ in open(f)) == NTUNE:
        n, k, m = tally(f)
    else:
        tmp = f + '.part'
        if os.path.exists(tmp): os.remove(tmp)
        subprocess.run(args_of(upd, c, NTUNE, TUNE_ID, tmp, tag, NTH), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=True)
        os.replace(tmp, f)
        n, k, m = tally(f)
    ta, e = tts(c['K'], n, k)
    return dict(c, tag=tag, n=n, success=k, mean_cut=m, ta_ms=ta, tts_est_ms=e)


def select(rows):
    ok = [r for r in rows if not math.isinf(r['tts_est_ms'])]
    if ok:
        return min(ok, key=lambda r: (r['tts_est_ms'], -r['mean_cut'], r['K']))
    return max(rows, key=lambda r: (r['mean_cut'], -r['K']))


def extend(L, best):
    """Extend every list whose selected value is on its edge; returns True if a list was extended."""
    changed = False
    for d in ('K', 'T0', 'T1', 'q', 'lam'):
        v = L[d]
        if len(v) < 2: continue                     # fixed (q = lambda = 0 without inertia)
        lo, hi = BOUNDS[d]
        if best[d] == v[-1]:
            nv = v[-1] * v[-1] / v[-2]
            nv = int(round(nv / 100.0) * 100) if d == 'K' else round(nv, 2)
            if nv <= hi and nv not in v: v.append(nv); changed = True
        if best[d] == v[0]:
            nv = v[0] * v[0] / v[1]
            nv = int(round(nv / 100.0) * 100) if d == 'K' else round(nv, 2)
            if nv >= lo and nv not in v: v.insert(0, nv); changed = True
    return changed


def check(log):
    d = os.path.join(OUT, 'check'); os.makedirs(d, exist_ok=True)
    out = {}
    f = os.path.join(d, 'imaged.csv')
    if not os.path.exists(f):
        subprocess.run([BIN, '-g', G, '-sched', SCHED_D, '-K', '7000', '-ed', '12', '-L', '4', '-Lf', '5',
                        '-n', '1024', '-id', '940000', '-j', str(JOBS * NTH), '-csv', f, '-tag', 'imaged'], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    n, k, m = tally(f); out['image_d'] = dict(n=n, success=k, board=995, match=k == 995)
    f = os.path.join(d, 'imagea.csv')
    if not os.path.exists(f):
        subprocess.run(args_of('group', dict(K=12000, T0=40, T1=6, q=8, lam=0), 1024, 910000, f, 'imagea', JOBS * NTH), check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    n, k, m = tally(f); out['image_a'] = dict(n=n, success=k, board=933, match=k == 933)
    dump = os.path.join(d, 'grid_T28_5_q6_l3.2_K7000.txt')
    subprocess.run([BIN, '-g', G, '-T0', '28', '-T1', '5', '-q', '6', '-lam', '3.2', '-K', '7000', '-ed', '12', '-L', '4', '-Lf', '5',
                    '-ol', '16', '-calid', str(CAL_ID), '-n', '0', '-dump', dump, '-j', str(NTH)], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    strip = lambda p: [l for l in open(p) if not l.startswith('#')]
    out['grid_point_is_image_d_schedule'] = strip(dump) == strip(SCHED_D)
    log('CHECK ' + json.dumps(out))
    return out


def main():
    t0 = time.time()
    log = lambda s: print(time.strftime('%H:%M:%S'), s, flush=True)
    summ = {'check': check(log), 'variants': {}}
    with cf.ThreadPoolExecutor(JOBS) as ex:
        for upd in ('group', 'all', 'step'):
            for inertia in ('none', 'constant', 'history'):
                v = f'{upd}_{inertia}'; L = grid_lists(upd, inertia); done = {}
                if ONLY is not None and v not in ONLY: continue
                for it in range(MAXR.get(upd, 8)):
                    todo = [c for c in configs(L) if tag_of(c) not in done]
                    for r in ex.map(lambda c: run_tune(upd, inertia, c), todo):
                        done[r['tag']] = r
                    rows = [done[tag_of(c)] for c in configs(L)]
                    best = select(rows)
                    log(f'{v} round {it}: {len(rows)} configs, {sum(r["success"] > 0 for r in rows)} with a success, best {best["tag"]} '
                        f'{best["success"]}/256 est {best["tts_est_ms"]:.4g} ms mean {best["mean_cut"]:.1f}')
                    if math.isinf(best['tts_est_ms']) or it == MAXR.get(upd, 8) - 1 or not extend(L, best):
                        break
                rows = [done[tag_of(c)] for c in configs(L)]
                with open(os.path.join(OUT, 'tune', f'{v}_summary.csv'), 'w', newline='') as f:
                    w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
                summ['variants'][v] = dict(lists=L, configs=len(rows), any_success=sum(r['success'] > 0 for r in rows), selected=best,
                                           top5=sorted(rows, key=lambda r: (r['tts_est_ms'], -r['mean_cut']))[:5])
                json.dump(summ, open(os.path.join(OUT, 'summary.json'), 'w'), indent=1, default=str)
    os.makedirs(os.path.join(OUT, 'holdout'), exist_ok=True)
    for v, s in summ['variants'].items():
        upd, inertia = v.split('_'); c = s['selected']; f = os.path.join(OUT, 'holdout', v + '.csv')
        if not os.path.exists(f):
            tmp = f + '.part'
            if os.path.exists(tmp): os.remove(tmp)
            r = subprocess.run(args_of(upd, c, NHOLD, HOLD_ID, tmp, v, JOBS * NTH), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=True)
            os.replace(tmp, f)
        rows = list(csv.reader(open(f)))
        n, k, m = tally(f); ta, e = tts(c['K'], n, k); lo, hi = cp_interval(k, n)
        t_hi = ta * max(1.0, math.log(0.01) / math.log(1 - lo)) if lo > 0 else math.inf
        t_lo = ta * max(1.0, math.log(0.01) / math.log(1 - hi)) if hi < 1 else ta
        s['holdout'] = dict(n=n, success=k, p=k / n, mean_cut=m, ta_ms=ta, tts_ms=e, tts_ci_ms=[t_lo, t_hi],
                            flips=sum(int(r[3]) for r in rows) / n, config=tag_of(c))
        log(f'HOLDOUT {v}: {k}/{n} t_a {ta:.5g} ms TTS {e:.4g} ms [{t_lo:.4g}, {t_hi:.4g}] {tag_of(c)}')
        json.dump(summ, open(os.path.join(OUT, 'summary.json'), 'w'), indent=1, default=str)
    summ['wall_s'] = time.time() - t0
    json.dump(summ, open(os.path.join(OUT, 'summary.json'), 'w'), indent=1, default=str)
    log('DONE')


if __name__ == '__main__':
    main()
