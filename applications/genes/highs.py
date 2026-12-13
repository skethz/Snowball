"""Exact frustration index with HiGHS 1.16.1 on one thread (the optimality proofs of Table 5: ten random seeds per network).

Binary program of Aref, Mason and Wilson: x_i in {0, 1} with x_0 = 0 (global flip symmetry), f_e in [0, 1], minimize sum f_e.
Positive edge: f_e >= x_i - x_j and f_e >= x_j - x_i. Negative edge: f_e >= x_i + x_j - 1 and f_e >= 1 - x_i - x_j. s_i = 1 - 2 x_i.

usage: python3 -m genes.highs [--nets yeast,ecoli,egfr,macrophage] [--seeds 0-9] [--jobs N] [--out results/genes_highs.json]
The time is the one of HiGHS's run() alone. --jobs runs that many seeds at the same time, each in its own process (the paper: 40 of
the 144 cores of two NVIDIA Grace CPUs); a run can take up to an hour."""
import argparse
import statistics
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common.card import write_json
from common.settings import settings
from genes.networks import DATA, NETS, SignedGraph, load_signed, violated


def exact_frustration(g: SignedGraph, time_limit: float, random_seed: int | None = None) -> tuple[int, np.ndarray, float, str]:
    """(L, spins, seconds, status); L is the optimum if the status is 'optimal'."""
    import highspy
    n, m = g.n, len(g.edges)
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("threads", 1)
    if random_seed is not None:
        h.setOptionValue("random_seed", int(random_seed))
    inf = highspy.kHighsInf
    # columns 0..n-1: x_i (x_0 fixed to 0); n..n+m-1: f_e
    h.addVars(n + m, np.zeros(n + m), np.concatenate([np.r_[0.0, np.ones(n - 1)], np.ones(m)]))
    h.changeColsIntegrality(n, np.arange(n, dtype=np.int32), np.array([highspy.HighsVarType.kInteger] * n))
    h.changeColsCost(m, np.arange(n, n + m, dtype=np.int32), np.ones(m))
    for e in range(m):
        i, j = int(g.edges[e, 0]), int(g.edges[e, 1])
        f = n + e
        if g.sign[e] > 0:   # f - x_i + x_j >= 0 ; f + x_i - x_j >= 0
            h.addRow(0.0, inf, 3, np.array([f, i, j], dtype=np.int32), np.array([1.0, -1.0, 1.0]))
            h.addRow(0.0, inf, 3, np.array([f, i, j], dtype=np.int32), np.array([1.0, 1.0, -1.0]))
        else:               # f - x_i - x_j >= -1 ; f + x_i + x_j >= 1
            h.addRow(-1.0, inf, 3, np.array([f, i, j], dtype=np.int32), np.array([1.0, -1.0, -1.0]))
            h.addRow(1.0, inf, 3, np.array([f, i, j], dtype=np.int32), np.array([1.0, 1.0, 1.0]))
    t0 = time.perf_counter()
    h.run()
    seconds = time.perf_counter() - t0
    status = h.modelStatusToString(h.getModelStatus()).lower()
    sol = h.getSolution()
    if not len(sol.col_value):
        raise RuntimeError(f"HiGHS returned no solution (status {status})")
    s = (1 - 2 * np.rint(np.asarray(sol.col_value[:n]))).astype(np.int8)
    L = violated(g, s)
    if status == "optimal" and abs(h.getInfo().objective_function_value - L) > 1e-6:
        raise RuntimeError(f"{g.name}: the spins violate {L} edges, the optimal objective is {h.getInfo().objective_function_value}")
    return L, s, seconds, status


def _cell(t):
    net, seed, limit, directory = t
    L, _, sec, status = exact_frustration(load_signed(net, directory), limit, seed)
    print(f"{net} seed {seed}: L = {L}, {sec:.2f} s, {status}", flush=True)
    return net, seed, L, sec, status


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = settings("genes")["highs"]
    p.add_argument("--nets", default=",".join(NETS))
    p.add_argument("--seeds", default="0-9")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--networks", default=str(DATA), help="directory of the network files")
    p.add_argument("--out", default="results/genes_highs.json")
    a = p.parse_args(argv)
    lo, _, hi = a.seeds.partition("-")
    cells = [(n, s, cfg["time_limit_s"], a.networks) for n in a.nets.split(",") for s in range(int(lo), int(hi or lo) + 1)]
    with ProcessPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(_cell, cells))
    out = {}
    for net in a.nets.split(","):
        r = [x for x in rows if x[0] == net]
        out[net] = {"L": sorted({x[2] for x in r}), "optimal": sum(x[4] == "optimal" for x in r), "seconds": [x[3] for x in r],
                    "median_s": statistics.median(x[3] for x in r)}
    write_json(a.out, out)


if __name__ == "__main__":
    main()
