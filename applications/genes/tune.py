"""Choice of Snowball's schedule for the gene networks, on networks that are not evaluated: the same edges with the signs shuffled
(four per network, genes.networks.reshuffle with seeds 1 to 4).

usage: python3 -m genes.tune [--jobs N] [--runs 256] [--K 2048,8192,32768] [--out results/genes_tune.json]
Grid: T0 {0.25, 0.5, 1, 2} x T1 {0.01, 0.03, 0.1} x q {0, 0.03, 0.1} x lam {0, 3.2} x mode {0 roulette-wheel, 1 random scan}, 144
configurations. Per K the configuration with the smallest mean number of violated edges over the 16 networks and all runs wins (ties:
the first in this order). About 20 core-hours for the three K. The winners are the schedules in settings/genes.json."""
import argparse
import itertools
from concurrent.futures import ProcessPoolExecutor

from common.card import write_json
from common.engine import CONFIGS
from common.ids import RunIds
from common.runner import run_snowball
from genes.networks import DATA, NETS, load_signed, reshuffle, to_instance

GRID = {"T0": [0.25, 0.5, 1, 2], "T1": [0.01, 0.03, 0.1], "q": [0, 0.03, 0.1], "lam": [0, 3.2], "mode": [0, 1]}


def grid() -> list[dict]:
    return [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]


def _cell(t):
    """Mean number of violated edges of one configuration on one shuffled network (model at 4/5 cycles field latency)."""
    cfg, K, i, seed, runs, directory = t
    inst = to_instance(reshuffle(load_signed(NETS[i], directory), seed))
    rs = run_snowball(inst, K=K, **cfg, B=CONFIGS["1536"].B, lat=4, ids=RunIds(1, 0, 4 * i + seed - 1), runs=runs, threads=1)
    return float((inst.meta["m"] + rs.energy).mean() / 2)


def choose(rows: list[dict]) -> dict:
    """The row with the smallest mean, the first one on a tie."""
    return min(rows, key=lambda r: r["mean"])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--runs", type=int, default=256)
    p.add_argument("--K", default="2048,8192,32768")
    p.add_argument("--networks", default=str(DATA), help="directory of the network files")
    p.add_argument("--out", default="results/genes_tune.json")
    a = p.parse_args(argv)
    out = {}
    with ProcessPoolExecutor(a.jobs) as ex:
        for K in map(int, a.K.split(",")):
            tasks = [(cfg, K, i, s, a.runs, a.networks) for cfg in grid() for i in range(len(NETS)) for s in (1, 2, 3, 4)]
            v = list(ex.map(_cell, tasks, chunksize=4))
            rows = [{**cfg, "mean": sum(v[16 * k:16 * k + 16]) / 16} for k, cfg in enumerate(grid())]
            out[str(K)] = choose(rows)
            print(f"K {K}: {out[str(K)]}", flush=True)
    write_json(a.out, out)


if __name__ == "__main__":
    main()
