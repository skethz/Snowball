#!/usr/bin/env python3
"""One Snowball setting per mode for all Gset test instances of Table III, chosen on three other Gset instances.

The other algorithms use one setting for all instances; so does Snowball. A 36-point grid (T0, T1, q in units of
sigma = sqrt(2|E|/N), lambda) is scored on G7 (random, +-1), G12 (toroidal, +-1) and G19 (planar, +-1): the same three graph
families as the test instances (G6/G61, G11/G62, G18/G64) but disjoint from them. Each grid point runs 64 starts (IDs
900000..900063) per instance, schedule calibrated on 16 runs from ID 1920000. Score of a grid point = mean over the three
instances of (mean cut / largest mean cut of the grid on that instance). The highest score wins (ties: smaller grid index).
Modes: RWA = roulette-wheel, RSA = random scan.
usage: select_snowball.py [--out DIR]; writes DIR/snowball_selected.json and DIR/select_summary.csv (default ./out).
"""
import argparse, csv, json, os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
BIN = os.path.join(ROOT, 'model', 'snowball_model')
SEL = os.path.join(ROOT, 'instances', 'gset')
INSTANCES = ['G7', 'G12', 'G19']
MODES = {'RWA': [], 'RSA': ['-rs', '-m', '8', '-pv', '1']}
COMMON = ['-K', '4096', '-ed', '12', '-L', '4', '-Lf', '5']
CAL = ['-ol', '16', '-calid', '1920000']
GRID = [(t0, t1, q, lam) for t0 in (0.4, 0.63, 1.0) for t1 in (0.05, 0.11, 0.2) for q in (0, 0.13) for lam in (0, 3.2)]
PAT = re.compile(r'\| n=(\d+) id0=(\d+) best=(-?\d+) mean=(\S+) min=(-?\d+) sum=(-?\d+) flips=(\S+) \|')


def main():
    ap = argparse.ArgumentParser(description='Snowball setting for Table III')
    ap.add_argument('--out', default=os.path.join(HERE, 'out'))
    out_dir = os.path.abspath(ap.parse_args().out); os.makedirs(out_dir, exist_ok=True)
    rows, sel = [], {}
    for mode, margs in MODES.items():
        mean = {}
        for inst in INSTANCES:
            g = os.path.join(SEL, inst + '.txt')
            for idx, (t0, t1, q, lam) in enumerate(GRID):
                out = subprocess.run([BIN, '-g', g, '-sigma', '-T0', repr(t0), '-T1', repr(t1), '-q', repr(q), '-lam', repr(lam)] + COMMON + margs +
                                     CAL + ['-n', '64', '-id', '900000'], capture_output=True, text=True, check=True).stdout
                m = PAT.search(out)
                mean[inst, idx] = int(m[6]) / 64
                rows.append(dict(mode=mode, instance=inst, grid_idx=idx, T0_sigma=t0, T1_sigma=t1, q_sigma=q, lam=lam, best=int(m[3]), mean=mean[inst, idx]))
            print(mode, inst, 'max mean', max(mean[inst, i] for i in range(len(GRID))), flush=True)
        top = {inst: max(mean[inst, i] for i in range(len(GRID))) for inst in INSTANCES}
        score = [sum(mean[inst, i] / top[inst] for inst in INSTANCES) / len(INSTANCES) for i in range(len(GRID))]
        for r in rows:
            if r['mode'] == mode:
                r['score'] = score[r['grid_idx']]
        b = max(range(len(GRID)), key=lambda i: (score[i], -i))
        t0, t1, q, lam = GRID[b]
        sel[mode] = dict(grid_idx=b, T0_sigma=t0, T1_sigma=t1, q_sigma=q, lam=lam, score=score[b],
                         per_instance={inst: mean[inst, b] / top[inst] for inst in INSTANCES})
        print('SELECTED', mode, sel[mode], flush=True)
    with open(os.path.join(out_dir, 'select_summary.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    with open(os.path.join(out_dir, 'snowball_selected.json'), 'w') as f:
        json.dump(sel, f, indent=1)


if __name__ == '__main__':
    main()
