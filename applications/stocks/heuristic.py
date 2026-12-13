"""The heuristic of Table 6: reductions, a greedy set of what is left, and the (1,2)-swap local search of Andrade, Resende and Werneck.

    make -C stocks/native
    python3 -m stocks.heuristic GRAPH.graph ... [--out results/stocks_heuristic.json]

One pass on one core, deterministic:
  1. reduce the graph (a node with at most one neighbor is taken, a node whose neighborhood contains that of a neighbor is dropped);
  2. on the rest, take the node of the smallest degree and drop it and its neighbors until nothing is left;
  3. put the taken nodes and the greedy set together, add free nodes, and swap one node for two as long as that is possible.
The time is the sum of the steps without reading the graph: step 1 as the median of 11 calls, steps 2 and 3 as the mean of 1,024 calls
(a graph that step 1 already solves has no step 2)."""
import argparse
import ctypes
import statistics
import time
from pathlib import Path

import numpy as np

from common.card import write_json
from stocks.graph import is_independent, read_metis

LIB = Path(__file__).resolve().parent / "native" / "libreduce.so"
_lib = None


def lib():
    global _lib
    if _lib is None:
        if not LIB.exists():
            raise OSError(f"{LIB} not found: make -C stocks/native")
        _lib, p = ctypes.CDLL(str(LIB)), ctypes.c_void_p
        _lib.mis_reduce.argtypes = [ctypes.c_int, p, p, p]
        _lib.mis_descend.argtypes = _lib.mis_repair.argtypes = [ctypes.c_int, p, p]
    return _lib


def _bytes(adj: np.ndarray) -> np.ndarray:
    a = np.asarray(adj, dtype=bool)
    return a.view(np.uint8) if a.flags.c_contiguous else np.ascontiguousarray(a, dtype=np.uint8)


def reduce_graph(adj: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(nodes of the rest, taken nodes, adjacency of the rest)."""
    n = len(adj)
    au8 = np.ascontiguousarray(adj, dtype=np.uint8)
    alive, taken = np.ones(n, dtype=np.uint8), np.zeros(n, dtype=np.uint8)
    if n:
        lib().mis_reduce(n, au8.ctypes.data, alive.ctypes.data, taken.ctypes.data)
    rest = np.flatnonzero(alive)
    return rest, np.flatnonzero(taken), adj[np.ix_(rest, rest)]


def greedy(adj: np.ndarray) -> np.ndarray:
    """Minimum-degree greedy set (lowest index on ties), bool."""
    n = len(adj)
    b, deg = np.zeros(n, dtype=bool), adj.sum(1).astype(np.int64)             # degree among the nodes left; a removed node gets a large value
    for _ in range(n):
        v = int(deg.argmin())
        if deg[v] >= n:
            break
        b[v] = True
        gone = np.flatnonzero(adj[v] & (deg < n))
        deg -= adj[gone].sum(0)
        deg[gone] = deg[v] = 2 * n * n
    return b


def local_search(adj: np.ndarray, b: np.ndarray) -> np.ndarray:
    """mis_repair, then mis_descend (native/reduce.cpp) on the selection b."""
    a, out = _bytes(adj), np.asarray(b, dtype=bool).astype(np.uint8)
    if len(out):
        lib().mis_repair(len(out), a.ctypes.data, out.ctypes.data)
        lib().mis_descend(len(out), a.ctypes.data, out.ctypes.data)
    return out.astype(bool)


def heuristic(adj: np.ndarray, repeats: int = 1) -> tuple[np.ndarray, dict]:
    """(set, seconds of the three steps and their sum)."""
    clock, t = time.perf_counter, []
    for _ in range(min(repeats, 11)):
        t0 = clock()
        rest, taken, sub = reduce_graph(adj)
        t.append(clock() - t0)
    start = search = 0.0
    for _ in range(repeats):
        t0 = clock()
        part = greedy(sub) if len(rest) else np.zeros(0, dtype=bool)
        t1 = clock()
        b = np.zeros(len(adj), dtype=bool)
        b[taken] = True
        b[rest[part]] = True
        b = local_search(adj, b)
        start, search = start + t1 - t0, search + clock() - t1
    if not is_independent(adj, b):
        raise RuntimeError("the set is not independent")
    s = {"reduce_s": statistics.median(t), "greedy_s": start / repeats if len(rest) else 0.0, "search_s": search / repeats}
    return b, {**s, "time_s": sum(s.values())}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("graphs", nargs="+")
    p.add_argument("--repeats", type=int, default=1024)
    p.add_argument("--out", default="results/stocks_heuristic.json")
    a = p.parse_args(argv)
    heuristic(np.roll(np.eye(5, dtype=bool), 1, 1) | np.roll(np.eye(5, dtype=bool), -1, 1))            # warm-up
    out = {}
    for g in a.graphs:
        b, s = heuristic(read_metis(g), a.repeats)
        out[Path(g).stem] = {"size": int(b.sum()), **s}
        print(f"{Path(g).stem}: {int(b.sum())} nodes, {1e3 * s['time_s']:.3g} ms")
    write_json(a.out, out)


if __name__ == "__main__":
    main()
