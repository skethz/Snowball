"""Market graphs, and the maximum independent set as an Ising problem.

The returns behind the paper come from LSEG Workspace under an academic license. Neither they nor the graphs are part of this
repository, and no script here fetches them. With an export of your own, one CSV file per year-end (gzip allowed):

    id,date,ret,mktcap        one row per stock and trading day, only stocks that are index members at the year-end
    id      name or code of the stock, any string
    date    YYYY-MM-DD
    ret     total return of the day as a decimal (0.01 = 1 %)
    mktcap  market capitalization in USD, may be empty except near the year-end

    python3 -m stocks.graph returns.csv.gz --date YYYY-12-31 [--size 100|500|1500] [--out graphs]
    python3 -m stocks.graph --random 1500 --edges 0.3 [--seed 0]          a made-up graph to try the solvers on

Rule: the trading days are the dates of the file in the three years up to --date (the start excluded). A stock with a missing day, a
return of -100 % or less, a constant price or no market capitalization is left out. The `size` largest of the rest, by the last market
capitalization up to --date, are the nodes (1500: all of them). Two nodes are adjacent if the Pearson correlation of their log returns
is at least 0.25. A graph is stored as METIS text, the format of KaMIS, with the nodes numbered by decreasing market capitalization;
it holds no name, but it derives from the returns, so the license of the data covers it too.

Ising form: w_ij = +1 on every edge and hf_i = d_i - 1, i.e. J_ij = -1 and h_i = 1 - d_i. A spin is +1 if its stock is in the set."""
import argparse
from pathlib import Path

import numpy as np

from common.instance import SPINS, Instance
from common.settings import settings


def load_returns(path, size: int, date: str, years: int = 3) -> np.ndarray:
    """log returns, float64 (days, stocks), stocks by decreasing market capitalization (ties: by id)."""
    import pandas as pd
    df = pd.read_csv(path, usecols=["id", "date", "ret", "mktcap"], dtype={"id": str, "date": str, "ret": float, "mktcap": float})
    end = pd.Timestamp(date)
    df["day"] = pd.to_datetime(df["date"], format="ISO8601")
    df = df[df["day"] <= end]
    win = df[df["day"] > end - pd.DateOffset(years=years)]
    if win.duplicated(["id", "day"]).any():
        raise ValueError("a stock has two rows for one day")
    ret = win.pivot(index="day", columns="id", values="ret").sort_index()
    if len(ret) < 2:
        raise ValueError("fewer than two trading days in the window")
    x = np.log1p(ret.where(ret > -1))
    good = np.isfinite(x).all() & (x.max() > x.min())
    cap = df.dropna(subset=["mktcap"]).sort_values("day").groupby("id")["mktcap"].last()
    ids = sorted((i for i in x.columns[good] if i in cap.index), key=lambda i: (-cap[i], i))
    if len(ids) < size < 1500:
        raise ValueError(f"only {len(ids)} usable stocks")
    return x[ids if size >= 1500 else ids[:size]].to_numpy(np.float64)


def market_graph(logret: np.ndarray, threshold: float) -> np.ndarray:
    """bool (n, n): edge between i and j if the correlation of the two columns is at least the threshold."""
    x = np.asarray(logret, dtype=np.float64)
    x = x - x.mean(0)
    norm = np.sqrt((x * x).sum(0))
    ok = norm > 1e-10 * np.maximum(np.abs(logret).max(0), 1e-300)          # a constant column leaves only rounding noise
    x = np.where(ok, x / np.where(ok, norm, 1.0), 0.0)
    adj = (x.T @ x >= threshold) & ok[:, None] & ok[None, :]
    np.fill_diagonal(adj, False)
    return adj


def to_instance(adj: np.ndarray, name: str = "graph") -> Instance:
    a = np.asarray(adj, dtype=bool)
    if a.ndim != 2 or a.shape[0] != a.shape[1] or (a != a.T).any() or a.diagonal().any():
        raise ValueError("adj must be a symmetric bool matrix with an empty diagonal")
    return Instance(name, a.astype(np.int16), (a.sum(1) - 1).astype(np.int32))


def is_independent(adj: np.ndarray, b: np.ndarray) -> bool:
    b = np.asarray(b, dtype=bool)
    return not bool(adj[np.ix_(b, b)].any())


def repair(adj: np.ndarray, b: np.ndarray) -> tuple[np.ndarray, int]:
    """Makes a maximal independent set of any selection: drops, while two selected nodes are adjacent, the selected node with the most
    selected neighbors (lowest index on ties), then adds free nodes in index order. Returns the set and the number of nodes dropped.
    No run of the paper needed it: every one of its 30,720 runs ended in a maximal independent set."""
    a = np.asarray(adj, dtype=bool).astype(np.int32)
    b = np.asarray(b, dtype=bool).copy()
    cnt, dropped = a @ b.astype(np.int32), 0                                  # selected neighbors of every node
    while b.any():
        c = np.where(b, cnt, -1)
        i = int(np.argmax(c))
        if c[i] <= 0:
            break
        b[i] = False
        cnt -= a[:, i]
        dropped += 1
    for i in range(len(b)):
        if not b[i] and cnt[i] == 0:
            b[i] = True
            cnt += a[:, i]
    return b, dropped


def write_metis(adj: np.ndarray, path) -> None:
    """Header "n m", then line i lists the neighbors of node i, numbered from 1."""
    n = adj.shape[0]
    lines = [f"{n} {int(np.triu(adj, 1).sum())}"] + [" ".join(map(str, np.flatnonzero(row) + 1)) for row in adj]
    Path(path).write_text("\n".join(lines) + "\n")


def read_metis(path) -> np.ndarray:
    lines = Path(path).read_text().split("\n")
    n, m = map(int, lines[0].split()[:2])
    adj = np.zeros((n, n), dtype=bool)
    for i, line in enumerate(lines[1:n + 1]):
        adj[i, np.array(line.split(), dtype=np.int64) - 1] = True
    if (adj != adj.T).any() or adj.diagonal().any() or int(adj.sum()) != 2 * m:
        raise ValueError(f"{path}: not a simple undirected graph of {m} edges")
    return adj


def kind(path) -> tuple[int, int | None]:
    """(size class 100, 500 or 1500, year or None) of a graph file, from its name top<size>_<year>.graph or its number of nodes."""
    p = Path(path).stem.split("_")
    with open(path) as f:
        n = int(f.readline().split()[0])
    size = int(p[0][3:]) if p[0] in ("top100", "top500", "top1500") else 100 if n <= 300 else 500 if n <= 1000 else 1500
    return size, int(p[1]) if len(p) > 1 and p[1].isdigit() else None


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("returns", nargs="?", help="CSV file")
    p.add_argument("--date", help="last day of the window, YYYY-MM-DD")
    p.add_argument("--size", type=int, choices=[100, 500, 1500], help="default: all three")
    p.add_argument("--threshold", type=float, default=settings("stocks")["graphs"]["correlation"])
    p.add_argument("--random", type=int, metavar="N", help="instead of returns: a random graph of N nodes")
    p.add_argument("--edges", type=float, default=0.3, help="edge density of the random graph")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="graphs", help="directory")
    a = p.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.random:
        u = np.triu(np.random.default_rng(a.seed).random((a.random, a.random)) < a.edges, 1)
        graphs = {f"random{a.random}": u | u.T}
    elif a.returns and a.date:
        graphs = {f"top{s}_{a.date[:4]}": market_graph(load_returns(a.returns, s, a.date), a.threshold)
                  for s in ([a.size] if a.size else [100, 500, 1500])}
    else:
        p.error("give a CSV file and --date, or --random N")
    for name, adj in graphs.items():
        if len(adj) > SPINS:
            raise SystemExit(f"{name}: {len(adj)} nodes, the configuration holds {SPINS}")
        write_metis(adj, out / f"{name}.graph")
        print(f"{out / name}.graph: {len(adj)} nodes")


if __name__ == "__main__":
    main()
