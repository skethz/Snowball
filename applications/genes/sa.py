"""Simulated annealing (dwave-samplers 1.9.0, default schedule) on the four gene networks: the SA column of Table 5.

usage: python3 -m genes.sa success [--jobs N] [--out results/genes_sa_success.json]    1,024 runs per network and number of sweeps K
       python3 -m genes.sa timing  [--processes 144] [--out results/genes_sa_time.json]   time per run while P pinned processes run (Linux)
       python3 -m genes.sa tts SUCCESS.json TIME.json                                  TTS(0.99) on P cores, the best K per network

The same Ising problems as Snowball's. On P cores that anneal independently, reaching L with probability 0.99 takes
t_run max(1, R99 / P) with R99 = ln 0.01 / ln(1 - p) runs. The seeds (below) are those of the paper, so the success counts repeat."""
import argparse
import json
import math
import multiprocessing as mp
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from common.card import write_json
from common.sa import run_sa
from common.settings import settings
from genes.networks import DATA, NETS, load_signed, to_instance

RUNS, CHUNK = 1024, 64
CALL_SECONDS, REPEATS = 2.0, 3
SEED_BASE = {2048: (1_000_000_000, 0), 8192: (1_000_000_000, 1), 32768: (1_000_000_000, 2),          # K: (base, index of K)
             128: (1_500_000_000, 0), 256: (1_500_000_000, 1), 512: (1_500_000_000, 2), 1024: (1_500_000_000, 3)}


def seed_of(index: int, K: int, chunk: int) -> int:
    base, k = SEED_BASE[K]
    return base + 1_000_000 * index + 10_000 * k + 1_000 + chunk


def r99(p: float) -> float:
    return math.inf if p <= 0 else 1.0 if p >= 0.99 else math.log(0.01) / math.log1p(-p)


def tts(p: float, t_run: float, processes: int) -> float:
    """Time to reach the target with probability 0.99 on `processes` cores, each of which runs one anneal after the other."""
    return t_run * max(1.0, r99(p) / processes)


def _chunk(t):
    net, K, chunk, directory = t
    inst = to_instance(load_signed(net, directory))
    rs = run_sa(inst, sweeps=K, runs=min(CHUNK, RUNS - chunk * CHUNK), seed=seed_of(NETS.index(net), K, chunk))
    return net, K, (inst.meta["m"] + rs.energy) // 2


def success(directory, jobs: int) -> dict:
    Ks = settings("genes")["sa_sweeps"]
    known = {"yeast": 41, "ecoli": 371, "egfr": 193, "macrophage": 332}
    tasks = [(net, K, c, directory) for net in NETS for K in Ks for c in range(math.ceil(RUNS / CHUNK))]
    with ProcessPoolExecutor(jobs) as ex:
        res = list(ex.map(_chunk, tasks))
    return {net: {str(K): {"runs": RUNS, "successes": int(sum((L <= known[net]).sum() for n, k, L in res if (n, k) == (net, K)))}
                  for K in Ks} for net in NETS}


def _problem(net, directory):
    inst = to_instance(load_signed(net, directory))
    iu, ju = np.nonzero(np.triu(inst.w, 1))
    return {i: 0.0 for i in range(inst.n)}, {(int(i), int(j)): float(inst.w[i, j]) for i, j in zip(iu, ju)}


def _timed_call(sampler, problem, K, R):
    t0 = time.perf_counter()
    sampler.sample_ising(*problem, num_sweeps=K, num_reads=R, seed=1)
    return time.perf_counter() - t0


def _worker(core, problems, reads, barrier, q):
    from dwave.samplers import SimulatedAnnealingSampler
    os.sched_setaffinity(0, {core})
    s = SimulatedAnnealingSampler()
    _timed_call(s, next(iter(problems.values())), 128, 1)                          # warm-up
    for (net, K), R in reads.items():
        barrier.wait()
        q.put((net, K, statistics.median(_timed_call(s, problems[net], K, R) for _ in range(REPEATS)) / R))


def timing(directory, processes: int) -> dict:
    """Seconds per run: median over the processes of each one's median of three calls of about two seconds, all at the same time."""
    from dwave.samplers import SimulatedAnnealingSampler
    Ks = settings("genes")["sa_sweeps"]
    problems = {net: _problem(net, directory) for net in NETS}
    s, reads = SimulatedAnnealingSampler(), {}
    for net in NETS:
        for K in Ks:
            R, t = 1, _timed_call(s, problems[net], K, 1)
            while t < 0.5:
                R *= 4
                t = _timed_call(s, problems[net], K, R)
            reads[net, K] = max(1, math.ceil(CALL_SECONDS * R / t))
    ctx = mp.get_context("fork")
    barrier, q = ctx.Barrier(processes), ctx.Queue()
    ps = [ctx.Process(target=_worker, args=(c, problems, reads, barrier, q)) for c in range(processes)]
    for p in ps:
        p.start()
    rec = [q.get() for _ in range(processes * len(reads))]
    for p in ps:
        p.join()
    return {"processes": processes, "seconds_per_run": {net: {str(K): statistics.median(t for n, k, t in rec if (n, k) == (net, K)) for K in Ks}
                                                        for net in NETS}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["success", "timing", "tts"])
    p.add_argument("files", nargs="*")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--processes", type=int, default=144)
    p.add_argument("--networks", default=str(DATA), help="directory of the network files")
    p.add_argument("--out")
    a = p.parse_args(argv)
    if a.cmd == "success":
        write_json(a.out or "results/genes_sa_success.json", success(a.networks, a.jobs))
    elif a.cmd == "timing":
        write_json(a.out or "results/genes_sa_time.json", timing(a.networks, a.processes))
    else:
        ok, tm = (json.load(open(f)) for f in a.files)
        for net in NETS:
            best = min((tts(c["successes"] / c["runs"], tm["seconds_per_run"][net][K], tm["processes"]), int(K)) for K, c in ok[net].items())
            print(f"{net}: TTS(0.99) {1e3 * best[0]:.3g} ms at K = {best[1]} on {tm['processes']} cores")


if __name__ == "__main__":
    main()
