"""Exact maximum independent set with HiGHS 1.16.1 on one thread: maximize sum x_i with x_i + x_j <= 1 on every edge.

usage: python3 -m stocks.highs GRAPH.graph ... [--time-limit 3600] [--jobs N] [--out results/stocks_highs.json]
On a graph of 1,500 stocks a proof takes from seconds to more than the hour of the paper's limit, within which 29 of the 30 were proven."""
import argparse
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from common.card import write_json
from common.settings import settings
from stocks.graph import is_independent, read_metis


def exact_mis(adj: np.ndarray, time_limit: float) -> tuple[int, np.ndarray, float, str]:
    """(size, set, seconds of HiGHS's run(), status); the size is the maximum if the status is 'optimal'."""
    import highspy
    n = adj.shape[0]
    iu, ju = np.nonzero(np.triu(adj, 1))
    m = len(iu)
    h = highspy.Highs()
    h.setOptionValue("output_flag", False)
    h.setOptionValue("time_limit", float(time_limit))
    h.setOptionValue("threads", 1)
    h.addVars(n, np.zeros(n), np.ones(n))
    h.changeColsIntegrality(n, np.arange(n, dtype=np.int32), np.array([highspy.HighsVarType.kInteger] * n))
    h.changeColsCost(n, np.arange(n, dtype=np.int32), -np.ones(n))
    if m:
        h.addRows(m, np.full(m, -highspy.kHighsInf), np.ones(m), 2 * m, np.arange(0, 2 * m, 2, dtype=np.int32),
                  np.column_stack([iu, ju]).astype(np.int32).ravel(), np.ones(2 * m))
    t0 = time.perf_counter()
    h.run()
    seconds = time.perf_counter() - t0
    status = h.modelStatusToString(h.getModelStatus()).lower()
    x = h.getSolution().col_value
    if not len(x):
        raise RuntimeError(f"HiGHS returned no solution (status {status})")
    b = np.rint(np.asarray(x[:n])) > 0
    if not is_independent(adj, b):
        raise RuntimeError(f"the set of HiGHS is not independent (status {status})")
    return int(b.sum()), b, seconds, status


def _cell(t):
    path, limit = t
    size, _, sec, status = exact_mis(read_metis(path), limit)
    print(f"{Path(path).stem}: {size} nodes, {sec:.3f} s, {status}", flush=True)
    return Path(path).stem, {"size": size, "status": status, "seconds": sec}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("graphs", nargs="+")
    p.add_argument("--time-limit", type=float, default=settings("stocks")["highs"]["time_limit_s"])
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--out", default="results/stocks_highs.json")
    a = p.parse_args(argv)
    with ProcessPoolExecutor(a.jobs) as ex:
        write_json(a.out, dict(ex.map(_cell, [(g, a.time_limit) for g in a.graphs])))


if __name__ == "__main__":
    main()
