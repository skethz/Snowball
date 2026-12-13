"""Simulated annealing (dwave-samplers 1.9.0) on market graphs: success probability per run. Its time was not measured for the paper.

usage: python3 -m stocks.sa GRAPH.graph ... [--sizes results/stocks_kamis.json] [--runs 1024] [--jobs N] [--out results/stocks_sa.json]
The Ising problem is Snowball's, with 32,768 sweeps per run and the package's default schedule; a run's set is repaired as Snowball's."""
import argparse
import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from common.card import write_json
from common.sa import run_sa
from common.settings import settings
from stocks.graph import kind, read_metis, repair, to_instance
from stocks.snowball import SIZES

CHUNK = 64


def seed_of(path, chunk: int) -> int:
    """The seeds of the paper for graphs named top<size>_<year>."""
    size, year = kind(path)
    index = 3 * (year - 2016) + SIZES.index(size) if year is not None and 2016 <= year <= 2025 else 40
    return 1_000_000_000 + 1_000_000 * index + 20_000 + 1_000 + chunk


def _cell(t):
    g, chunk, runs, sweeps = t
    adj = read_metis(g)
    rs = run_sa(to_instance(adj), sweeps=sweeps, runs=runs, seed=seed_of(g, chunk))
    return Path(g).stem, [int(repair(adj, s > 0)[0].sum()) for s in rs.spins]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = settings("stocks")["sa"]
    p.add_argument("graphs", nargs="+")
    p.add_argument("--sizes")
    p.add_argument("--runs", type=int, default=cfg["runs"])
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--out", default="results/stocks_sa.json")
    a = p.parse_args(argv)
    known = json.loads(Path(a.sizes).read_text()) if a.sizes else {}
    tasks = [(g, c, min(CHUNK, a.runs - c * CHUNK), cfg["sweeps"]) for g in a.graphs for c in range(-(-a.runs // CHUNK))]
    got: dict = {}
    with ProcessPoolExecutor(a.jobs) as ex:
        for name, sizes in ex.map(_cell, tasks):
            got.setdefault(name, []).extend(sizes)
    out = {}
    for name, sizes in got.items():
        target = known.get(name, {"size": max(sizes)})["size"]
        hits = int((np.array(sizes) >= target).sum())
        out[name] = {"size": target, "sweeps": cfg["sweeps"], "runs": a.runs, "successes": hits, "p": hits / a.runs}
        print(f"{name}: {hits}/{a.runs} runs reach {target}")
    write_json(a.out, out)


if __name__ == "__main__":
    main()
