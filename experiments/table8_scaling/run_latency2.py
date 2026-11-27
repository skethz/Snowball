#!/usr/bin/env python3
"""Field latency (Table VIII) on the cycle-level model: K_2000 (WK2000_1), Snowball's update (one flip per group and cycle,
history-dependent inertia), target cut 33,000, under the selection of the ablation (../table4_ablation/run_ablation.py, variant
group_history): full grid K x T0 x T1 x q x lambda on 256 tuning starts (IDs 900000..), smallest estimated TTS(0.99) with
t_a = (K + 435.68) / 250 MHz, lists extended while the selection is on an edge, then 1,024 held-out starts (IDs 940000..).
Only the field latency changes: flips reach the spins of the same half of the groups after L cycles and the other half after
L + 1 (the V80: 4 / 5), and the history window grows with it, D = 3 L (the V80: 12). Every latency, the V80's L = 4 included,
goes through the same grid (around the V80 point) and the same starts.
Search (second version of run_latency.py): round 0 is the full grid; while the best config lies on an edge of a list, the list
is extended by one value, and the next round evaluates only the neighbourhood of the best (its value and the adjacent values of
every list, including the new one) instead of the full product. The best is taken over every config evaluated so far
(complete csv files in lat/L<L>, from this or an earlier run). The search ends when the best lies inside every list (or at a
bound) and its whole neighbourhood has been evaluated.
usage: run_latency2.py [--out DIR] [jobs] [threads per job] [latencies, e.g. 4,8,16]; writes DIR/lat/L<L>/...,
DIR/latency_summary.json (default DIR ./out). Resumable."""
import concurrent.futures as cf
import argparse, csv, json, math, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
BIN = os.path.join(ROOT, 'model', 'snowball_model'); G = os.path.join(ROOT, 'instances', 'WK2000_1.rud')
JOBS, NTH, OUT = 8, 16, os.path.join(HERE, 'out')   # set from the command line in main()
TARGET, OVH, CLK = 33000, 435.68, 250e6
TUNE_ID, NTUNE, HOLD_ID, NHOLD, CAL_ID = 900000, 256, 940000, 1024, 1920000
LATS = [4, 8, 16]
BASE = dict(K=[5000, 7000, 10000, 14000], T0=[20, 28, 40], T1=[3, 5, 7], q=[6, 8, 12], lam=[1.6, 3.2, 6.4])   # around the V80 point
BOUNDS = {'K': (500, 2000000), 'T0': (6, 96), 'T1': (0.5, 14), 'q': (1, 24), 'lam': (0.4, 25.6)}
fmt = lambda v: '%g' % v
tag_of = lambda c: 'K%d_T%s_%s_q%s_l%s' % (c['K'], fmt(c['T0']), fmt(c['T1']), fmt(c['q']), fmt(c['lam']))


def log(s):
    print(time.strftime('%H:%M:%S'), s, flush=True)


def args_of(L, c, n, id0, csvf, tag, nth):
    return [BIN, '-g', G, '-upd', '0', '-T0', fmt(c['T0']), '-T1', fmt(c['T1']), '-q', fmt(c['q']), '-lam', fmt(c['lam']),
            '-K', str(c['K']), '-ed', str(3 * L), '-L', str(L), '-Lf', str(L + 1), '-ol', '16', '-calid', str(CAL_ID),
            '-n', str(n), '-id', str(id0), '-j', str(nth), '-csv', csvf, '-tag', tag]


def tally(f):
    rows = [r for r in csv.reader(open(f)) if r]
    cuts = [int(r[2]) for r in rows]
    return len(cuts), sum(c >= TARGET for c in cuts), sum(cuts) / len(cuts), sum(int(r[3]) for r in rows) / len(rows)


def tts(K, n, k):
    ta = (K + OVH) / CLK * 1e3; p = k / n
    if k == 0: return ta, math.inf
    return ta, ta * (1.0 if p >= 1 else max(1.0, math.log(0.01) / math.log(1 - p)))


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


def run_cfg(L, c, n, id0, f, tag, nth):
    if not (os.path.exists(f) and sum(1 for _ in open(f)) == n):
        tmp = f + '.part'
        if os.path.exists(tmp): os.remove(tmp)
        subprocess.run(args_of(L, c, n, id0, tmp, tag, nth), stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, check=True)
        os.replace(tmp, f)
    return tally(f)


def configs(Ls):
    return [dict(K=K, T0=a, T1=b, q=q, lam=l) for K in Ls['K'] for a in Ls['T0'] for b in Ls['T1'] if b < a for q in Ls['q'] for l in Ls['lam']]


def extend(Ls, best):
    changed = False
    for d in ('K', 'T0', 'T1', 'q', 'lam'):
        v = Ls[d]; lo, hi = BOUNDS[d]
        if best[d] == v[-1]:
            nv = v[-1] * v[-1] / v[-2]; nv = int(round(nv / 100.0) * 100) if d == 'K' else round(nv, 2)
            if nv <= hi and nv not in v: v.append(nv); changed = True
        if best[d] == v[0]:
            nv = v[0] * v[0] / v[1]; nv = int(round(nv / 100.0) * 100) if d == 'K' else round(nv, 2)
            if nv >= lo and nv not in v: v.insert(0, nv); changed = True
    return changed


import re as _re
DIMS = ('K', 'T0', 'T1', 'q', 'lam')


def parse_tag(tag):
    m = _re.fullmatch(r'K(\d+)_T([\d.]+)_([\d.]+)_q([\d.]+)_l([\d.]+)', tag)
    if not m: return None
    return dict(K=int(m.group(1)), T0=float(m.group(2)), T1=float(m.group(3)), q=float(m.group(4)), lam=float(m.group(5)))


def norm(c):
    return {d: (int(c[d]) if d == 'K' else (int(c[d]) if float(c[d]).is_integer() else c[d])) for d in DIMS}


def neighbourhood(Ls, best):
    out = {}
    for d in DIMS:
        v = Ls[d]; i = v.index(best[d])
        out[d] = v[max(0, i - 1): i + 2]
    return out


def parse_args():
    global JOBS, NTH, LATS, OUT
    ap = argparse.ArgumentParser(description='Field latency (Table VIII)')
    ap.add_argument('--out', default=OUT)
    ap.add_argument('jobs', nargs='?', type=int, default=JOBS)
    ap.add_argument('threads', nargs='?', type=int, default=NTH)
    ap.add_argument('latencies', nargs='?', help='comma-separated, e.g. 4,8,16')
    a = ap.parse_args()
    OUT, JOBS, NTH = os.path.abspath(a.out), a.jobs, a.threads
    if a.latencies: LATS = [int(x) for x in a.latencies.split(',')]


def main():
    parse_args()
    os.makedirs(OUT, exist_ok=True)
    sf = os.path.join(OUT, 'latency_summary.json')
    summ = json.load(open(sf)) if os.path.exists(sf) else {'lat': {}}
    with cf.ThreadPoolExecutor(JOBS) as ex:
        for L in LATS:
            d = os.path.join(OUT, 'lat', 'L%d' % L); os.makedirs(d, exist_ok=True)
            Ls = {k: list(v) for k, v in BASE.items()}; done = {}
            def one(c):
                n, k, m, fl = run_cfg(L, c, NTUNE, TUNE_ID, os.path.join(d, tag_of(c) + '.csv'), tag_of(c), NTH)
                ta, e = tts(c['K'], n, k)
                return dict(c, tag=tag_of(c), success=k, mean_cut=m, ta_ms=ta, tts_est_ms=e)
            # every complete tuning file of an earlier run is a candidate, and its values join the lists
            for fn in sorted(os.listdir(d)):
                c = parse_tag(fn[:-4]) if fn.endswith('.csv') else None
                if c and sum(1 for _ in open(os.path.join(d, fn))) == NTUNE:
                    c = norm(c); r = one(c); done[r['tag']] = r
                    for k2 in DIMS:
                        if c[k2] not in Ls[k2]: Ls[k2] = sorted(Ls[k2] + [c[k2]])
            grid = {k: list(v) for k, v in BASE.items()}
            for it in range(16):
                todo = [c for c in configs(grid) if tag_of(c) not in done]
                for r in ex.map(one, todo): done[r['tag']] = r
                rows = list(done.values())
                ok = [r for r in rows if not math.isinf(r['tts_est_ms'])]
                best = min(ok, key=lambda r: (r['tts_est_ms'], -r['mean_cut'], r['K'])) if ok else max(rows, key=lambda r: r['mean_cut'])
                log('L%d round %d: %d configs, best %s %d/256 est %.4g ms' % (L, it, len(rows), best['tag'], best['success'], best['tts_est_ms']))
                changed = extend(Ls, best)
                grid = neighbourhood(Ls, best)
                if not changed and all(tag_of(c) in done for c in configs(grid)): break
            f = os.path.join(d, 'holdout.csv')
            n, k, m, fl = run_cfg(L, best, NHOLD, HOLD_ID, f, 'hold', JOBS * NTH)
            ta, e = tts(best['K'], n, k); lo, hi = cp_interval(k, n)
            R = lambda q: 1.0 if q >= 1 else max(1.0, math.log(0.01) / math.log(1 - q))
            summ['lat'][str(L)] = dict(L=L, Lf=L + 1, D=3 * L, lists=Ls, configs=len(rows), search='v2 neighbourhood', selected=best,
                                       holdout=dict(n=n, success=k, p=k / n, mean_cut=m, flips=fl, ta_ms=ta, tts_ms=e,
                                                    tts_ci_ms=[ta * R(hi), ta * R(lo) if lo > 0 else math.inf]))
            log('L%d HOLDOUT: %d/%d TTS %.4g ms [%.4g, %.4g] %s' % (L, k, n, e, ta * R(hi), ta * R(lo) if lo > 0 else math.inf, best['tag']))
            json.dump(summ, open(sf, 'w'), indent=1, default=str)
    log('DONE')


if __name__ == '__main__':
    main()
