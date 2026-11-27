#!/usr/bin/env python3
"""Summarize run_equal.py: DIR/summary.csv (per instance and method) and the tables of Table III and Fig. 13 on stdout.

time_s per method = mean wall time of one run (solve only). For Snowball (RWA = roulette-wheel, RSA = random scan), time_s adds
the one-off schedule calibration (16 runs, median of 3 repetitions) divided by the 20 runs of the instance, and run_s / calib_s
keep the two parts. For Tabu, setup_s is the median time of the same call with a budget of one move evaluation (dense matrix
and initial gains).
Optional (--port-check FILE): the C++ port of the ReAIM family against runs of a Python implementation (csv with columns
instance, algorithm, best_value (unsigned), elapsed_s; same settings, 20 trials, other random numbers): mean best cut and a
two-sided Mann-Whitney test per instance and algorithm.
usage: summarize.py [DIR] [--port-check FILE]   (DIR with trials.csv, calib.csv, tabu_setup.csv; default data/table3)
"""
import argparse, csv, math, os, statistics as st, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
ap = argparse.ArgumentParser(description='Summary of run_equal.py')
ap.add_argument('dir', nargs='?', default=os.path.join(ROOT, 'data', 'table3'))
ap.add_argument('--port-check', help='trials of the Python ReAIM implementation (optional)')
ARGS = ap.parse_args()
DATA = os.path.abspath(ARGS.dir)   # folder with trials.csv, calib.csv, tabu_setup.csv
INST = ['G6', 'G61', 'G18', 'G64', 'G11', 'G62']
METHODS = ['SFG', 'MFG', 'SFA', 'MFA', 'ASF', 'AMF', 'ASA', 'Neal', 'Tabu', 'RWA', 'RSA']

rows = list(csv.DictReader(open(os.path.join(DATA, 'trials.csv'))))
cal = defaultdict(list)
for r in csv.DictReader(open(os.path.join(DATA, 'calib.csv'))):
    cal[r['instance'], r['mode']].append(float(r['tcal_s']))
tsu = defaultdict(list)
for r in csv.DictReader(open(os.path.join(DATA, 'tabu_setup.csv'))):
    tsu[r['instance']].append(float(r['time_s']))
by = defaultdict(list)
for r in rows:
    by[r['instance'], r['method']].append(r)

out = []
for g in INST:
    for m in METHODS:
        rs = by[g, m]
        cuts = [int(r['cut']) for r in rs]
        ts = [float(r['time_s']) for r in rs]
        d = dict(instance=g, method=m, n=len(rs), best=max(cuts), mean=st.mean(cuts), min=min(cuts), run_s=st.mean(ts), run_p50_s=st.median(ts),
                 calib_s='', setup_s='', time_s=st.mean(ts), final_best='', final_mean='', load_max=max(float(r['loadavg1']) for r in rs))
        if m in ('RWA', 'RSA'):
            c = st.median(cal[g, m]); d['calib_s'] = c; d['time_s'] = st.mean(ts) + c / len(rs)
        if m == 'Tabu':
            d['setup_s'] = st.median(tsu[g])
        if rs[0]['cut_final'] != '':
            fc = [int(r['cut_final']) for r in rs]; d['final_best'] = max(fc); d['final_mean'] = st.mean(fc)
        out.append(d)
with open(os.path.join(DATA, 'summary.csv'), 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)

S = {(d['instance'], d['method']): d for d in out}
print('| Instance | ' + ' | '.join(METHODS) + ' |'); print('|---' * (len(METHODS) + 1) + '|')
for g in INST:
    top = max(S[g, m]['best'] for m in METHODS)
    print(f'| {g} | ' + ' | '.join((f"**{S[g, m]['best']}**" if S[g, m]['best'] == top else str(S[g, m]['best'])) for m in METHODS) + ' |')
print('\nmean cut of 20 runs')
print('| Instance | ' + ' | '.join(METHODS) + ' |'); print('|---' * (len(METHODS) + 1) + '|')
for g in INST:
    print(f'| {g} | ' + ' | '.join(f"{S[g, m]['mean']:.1f}" for m in METHODS) + ' |')
print('\nmean time per run [ms] (Snowball: run + calibration/20; Tabu: total, setup in parentheses)')
print('| Instance | ' + ' | '.join(METHODS) + ' |'); print('|---' * (len(METHODS) + 1) + '|')
for g in INST:
    cells = []
    for m in METHODS:
        d = S[g, m]
        if m in ('RWA', 'RSA'):
            cells.append(f"{d['time_s'] * 1e3:.1f} ({d['run_s'] * 1e3:.1f} + {d['calib_s'] / d['n'] * 1e3:.1f})")
        elif m == 'Tabu':
            cells.append(f"{d['time_s'] * 1e3:.1f} ({d['setup_s'] * 1e3:.1f})")
        else:
            cells.append(f"{d['time_s'] * 1e3:.1f}")
    print(f'| {g} | ' + ' | '.join(cells) + ' |')
print('\nmax 1-minute load during the runs:', max(d['load_max'] for d in out))

if not ARGS.port_check:
    sys.exit(0)
# port check against the Python runs (needs instances/gset for the number of negative edges)
ENEG = {}
for g in INST:
    with open(os.path.join(ROOT, 'instances', 'gset', g + '.txt')) as f:
        f.readline(); ENEG[g] = sum(1 for l in f if l.strip() and int(l.split()[2]) < 0)
py = defaultdict(list)
pyt = defaultdict(list)
for r in csv.DictReader(open(ARGS.port_check)):
    if r['instance'] in INST and r['algorithm'] in METHODS[:7]:
        py[r['instance'], r['algorithm']].append(int(r['best_value']) - ENEG[r['instance']])
        pyt[r['instance'], r['algorithm']].append(float(r['elapsed_s']))
def mannwhitneyu(x, y):
    """two-sided Mann-Whitney U test, normal approximation with tie correction (no scipy dependency)"""
    allv = sorted([(v, 0) for v in x] + [(v, 1) for v in y])
    ranks, i = {}, 0
    rx = 0.0; ties = 0.0; N = len(allv)
    while i < N:
        j = i
        while j < N and allv[j][0] == allv[i][0]:
            j += 1
        r = (i + 1 + j) / 2; t = j - i; ties += t ** 3 - t
        rx += r * sum(1 for k in range(i, j) if allv[k][1] == 0)
        i = j
    n1, n2 = len(x), len(y)
    U = rx - n1 * (n1 + 1) / 2
    sd = math.sqrt(n1 * n2 / 12 * ((N + 1) - ties / (N * (N - 1))))
    if sd == 0:
        return 1.0
    z = (abs(U - n1 * n2 / 2) - 0.5) / sd
    return max(0.0, min(1.0, math.erfc(max(z, 0) / math.sqrt(2))))
print('\nC++ port vs Python (mean best cut, Mann-Whitney p, Python/C++ time ratio)')
ps = []
for g in INST:
    line = []
    for m in METHODS[:7]:
        c = [int(r['cut']) for r in by[g, m]]; p = py[g, m]
        pv = mannwhitneyu(c, p)
        ps.append(pv)
        line.append(f'{m} {st.mean(c):.1f}/{st.mean(p):.1f} p={pv:.2f} x{st.mean(pyt[g, m]) / S[g, m]["run_s"]:.0f}')
    print(g, '; '.join(line))
print('smallest p', min(ps), 'of', len(ps), 'tests; p < 0.05:', sum(p < 0.05 for p in ps))
