#!/usr/bin/env python3
"""Gset Max-Cut (Table III and Fig. 13) under one condition for every algorithm.

Budget: 4,096 steps per run, where one step evaluates every spin once.
  ReAIM family (SFG MFG SFA MFA ASF AMF ASA): 4,096 iterations (C++ port baselines/reaim_mcp.cpp; each iteration scans the
      N flip gains and flips k = 1 or 16 spins; T 1.0 -> 0.1). ASA keeps its trial phases as defined.
  Neal (dwave-neal 0.6.0): 1 read, 4,096 sweeps, default geometric schedule and beta range.
  Tabu (dwave-samplers 1.5.0): 1 read, one simple tabu search (num_restarts = 0) of 4,096 N move evaluations (lower_bound_z,
      the library's own counter; about 4,096 iterations that each evaluate every non-tabu spin), default tenure.
  Snowball (cycle-level model model/snowball_model): 4,096 cycles; one setting per mode (RWA = roulette-wheel, RSA = random
      scan) chosen on G7, G12, G19 (select_snowball.py -> snowball_selected.json), the schedule calibrated once per instance
      (16 runs).
Runs: 20 per instance and algorithm, 1 start each. Value: signed cut of the returned state (ReAIM family: best of the
  run, checked every 16 iterations, as in the original code; the final cut is also recorded; Neal, Snowball: final state;
  Tabu: best state). Timing: wall time of the solve only (graph loading and model construction excluded), single thread
  (the paper's run was pinned to one core with taskset); the algorithms run interleaved (order rotated per trial) so that
  load changes hit all of them alike.
Seeds: Neal and Tabu md5("algo|trial|#42") cut to 31 bits; ReAIM family seeded from (algo, trial, 42) inside reaim_mcp;
  Snowball run IDs 930000 + trial, calibration IDs from 1920000.
usage: run_equal.py [--out DIR] [--selected FILE] [--trials N]
Output in DIR (default ./out): trials.csv, calib.csv, tabu_setup.csv, run.log, sched/.
"""
import argparse, csv, hashlib, json, os, platform, re, subprocess, sys, time

import dimod
import neal
import numpy as np
from dwave.samplers import TabuSampler

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..', '..'))
GSET = os.path.join(ROOT, 'instances', 'gset')
SBW = os.path.join(ROOT, 'model', 'snowball_model')
REAIM = os.path.join(ROOT, 'baselines', 'reaim_mcp')
INSTANCES = ['G6', 'G61', 'G18', 'G64', 'G11', 'G62']
REAIM_ALGOS = ['SFG', 'MFG', 'SFA', 'MFA', 'ASF', 'AMF', 'ASA']
METHODS = REAIM_ALGOS + ['Neal', 'Tabu', 'RWA', 'RSA']
STEPS = 4096
BASE = 42
SB_COMMON = ['-K', str(STEPS), '-ed', '12', '-L', '4', '-Lf', '5']
SB_MODE = {'RWA': [], 'RSA': ['-rs', '-m', '8', '-pv', '1']}
SB_PAT = re.compile(r'best=(-?\d+) mean=\S+ min=(-?\d+) sum=(-?\d+) flips=(\S+) \| tcal=(\S+)s trun=(\S+)s threads=(\d+)')

ap = argparse.ArgumentParser(description='Gset Max-Cut at an equal budget (Table III, Fig. 13)')
ap.add_argument('--out', default=os.path.join(HERE, 'out'), help='output folder (default ./out)')
ap.add_argument('--selected', default=os.path.join(ROOT, 'data', 'table3', 'snowball_selected.json'),
                help='Snowball setting from select_snowball.py (default: the paper\'s, data/table3/snowball_selected.json)')
ap.add_argument('--trials', type=int, default=int(os.environ.get('TRIALS', 20)), help='runs per instance and algorithm (20)')
ARGS = ap.parse_args()
OUT = os.path.abspath(ARGS.out)
TRIALS = ARGS.trials


def subseed(algo, trial):   # md5 of "algo|trial|#base", cut to 31 bits (dwave-samplers rejects seeds >= 2^31)
    return int.from_bytes(hashlib.md5(f'{algo}|{trial}|#{BASE}'.encode()).digest()[:4], 'big') & 0x7FFFFFFF


def load(path):
    with open(path) as f:
        n, m = map(int, f.readline().split())
        E = [tuple(map(int, l.split())) for l in f if l.strip()]
    assert len(E) == m
    return n, [(u - 1, v - 1, w) for u, v, w in E]


def main():
    sel = json.load(open(ARGS.selected))
    os.makedirs(os.path.join(OUT, 'sched'), exist_ok=True)
    log = open(os.path.join(OUT, 'run.log'), 'a')
    def say(*a):
        s = ' '.join(str(x) for x in a); print(s, flush=True); log.write(s + '\n'); log.flush()
    say('#', time.strftime('%Y-%m-%d %H:%M:%S'), platform.platform(), platform.processor(), 'trials', TRIALS, 'load', os.getloadavg())
    tf = open(os.path.join(OUT, 'trials.csv'), 'w', newline='')
    tw = csv.writer(tf); tw.writerow(['instance', 'method', 'trial', 'cut', 'cut_final', 'time_s', 'order', 'loadavg1'])
    cf = open(os.path.join(OUT, 'calib.csv'), 'w', newline=''); cw = csv.writer(cf); cw.writerow(['instance', 'mode', 'rep', 'tcal_s'])
    sf = open(os.path.join(OUT, 'tabu_setup.csv'), 'w', newline=''); sw = csv.writer(sf); sw.writerow(['instance', 'rep', 'time_s'])
    for inst in INSTANCES:
        gpath = os.path.join(GSET, inst + '.txt')
        n, E = load(gpath)
        eneg = sum(1 for _, _, w in E if w < 0)
        epos = sum(1 for _, _, w in E if w > 0)
        bqm = dimod.BinaryQuadraticModel.from_ising({i: 0.0 for i in range(n)}, {(u, v): 0.5 * w for u, v, w in E})

        U = np.array([u for u, _, _ in E], dtype=np.int64); V = np.array([v for _, v, _ in E], dtype=np.int64)
        W = np.array([w for _, _, w in E], dtype=np.int64)

        def signed_cut(sample):   # int64: the samples are int8, and NumPy 2 keeps int8 when adding Python ints (overflow)
            s = np.array([sample[i] for i in range(n)], dtype=np.int64)
            return int((W * (1 - s[U] * s[V]) // 2).sum())

        # Snowball schedules: calibrated once per instance and mode, single thread (3 repetitions for the time)
        sched = {}
        for mode in SB_MODE:
            s = sel[mode]; sched[mode] = os.path.join(OUT, 'sched', f'{inst}_{mode}.txt')
            for rep in range(3):
                out = subprocess.run([SBW, '-g', gpath, '-sigma', '-T0', repr(s['T0_sigma']), '-T1', repr(s['T1_sigma']), '-q', repr(s['q_sigma']),
                                      '-lam', repr(s['lam'])] + SB_COMMON + SB_MODE[mode] + ['-ol', '16', '-calid', '1920000', '-n', '0', '-j', '1',
                                      '-dump', sched[mode]], capture_output=True, text=True, check=True).stdout
                tcal = float(re.search(r'tcal=(\S+)s', out)[1]); cw.writerow([inst, mode, rep, tcal]); cf.flush()
            say(inst, mode, 'calibration', f'{tcal:.4f} s')
        # Tabu setup alone (dense N x N matrix and initial gains): the same call with a budget of one move evaluation
        for rep in range(3):
            a = time.perf_counter(); TabuSampler().sample(bqm, num_reads=1, seed=rep, num_restarts=0, coefficient_z_first=0, lower_bound_z=1,
                                                          timeout=3_600_000); sw.writerow([inst, rep, time.perf_counter() - a]); sf.flush()

        for t in range(TRIALS):
            k = (t + INSTANCES.index(inst)) % len(METHODS)
            order = METHODS[k:] + METHODS[:k]
            for pos, meth in enumerate(order):
                fin = ''
                if meth in REAIM_ALGOS:
                    out = subprocess.run([REAIM, gpath, meth, '1', str(t), str(BASE), str(STEPS)], capture_output=True, text=True, check=True).stdout
                    _, _, best, final, el = out.strip().split(',')
                    cut, fin, dt = int(best) - eneg, int(final) - eneg, float(el)
                elif meth == 'Neal':
                    a = time.perf_counter()
                    ss = neal.SimulatedAnnealingSampler().sample(bqm, num_reads=1, num_sweeps=STEPS, seed=subseed('Neal', t))
                    dt = time.perf_counter() - a
                    cut = signed_cut(ss.first.sample)
                elif meth == 'Tabu':
                    a = time.perf_counter()
                    ss = TabuSampler().sample(bqm, num_reads=1, seed=subseed('Tabu', t), num_restarts=0, coefficient_z_first=0,
                                              lower_bound_z=STEPS * n, timeout=3_600_000)
                    dt = time.perf_counter() - a
                    cut = signed_cut(ss.first.sample)
                else:
                    out = subprocess.run([SBW, '-g', gpath, '-sched', sched[meth]] + SB_COMMON + SB_MODE[meth] + ['-n', '1', '-id', str(930000 + t), '-j', '1'],
                                         capture_output=True, text=True, check=True).stdout
                    m = SB_PAT.search(out)
                    cut, dt = int(m[1]), float(m[6])
                assert -eneg <= cut <= epos, (inst, meth, cut)
                tw.writerow([inst, meth, t, cut, fin, f'{dt:.6f}', pos, f'{os.getloadavg()[0]:.2f}']); tf.flush()
            if t % 5 == 4:
                say(inst, 'trial', t, 'done', time.strftime('%H:%M:%S'), 'load', f'{os.getloadavg()[0]:.2f}')
    say('# done', time.strftime('%Y-%m-%d %H:%M:%S'))


if __name__ == '__main__':
    main()
