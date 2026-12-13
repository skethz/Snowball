"""KaMIS (ReduMIS and OnlineMIS) on market graphs, and its TTS(0.99).

    git clone https://github.com/KarlsruheMIS/KaMIS && cd KaMIS
    git checkout 2e4b3861b8063f05e8520434b97ce59e21ca49e7
    cmake -S . -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j --target redumis online_mis
    export KAMIS_BIN=$PWD/build                  the directory that holds redumis and online_mis

usage: python3 -m stocks.kamis GRAPH.graph ... [--sizes results/stocks_highs.json] [--jobs N] [--out results/stocks_kamis.json]
Ten seeds per graph and program, one thread and 60 s per run. Both programs log every better set with its time; a run has the wanted
size at its first log line with a set at least as large. The wanted size of a graph is the largest of all sets found here and in --sizes.

TTS(0.99): a run that is stopped after the time t succeeds with the probability P(t), the share of the seeds that have the wanted size
by t. The time to repeat such runs until one has it with probability 0.99 is t ln(0.01) / ln(1 - P(t)), or t where P(t) >= 0.99. The
value of the paper is the smallest one over the ten measured times, for the faster of the two programs. Two clocks: `process`, the wall
time since just before the program starts (its start and the reading of the graph included), and `own`, the clock in KaMIS's log,
which starts after the graph is read. OnlineMIS looks at its best size only every 10,000 steps, so its times are upper bounds."""
import argparse
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from common.card import write_json
from common.settings import settings
from common.stats import tts99
from stocks.graph import is_independent, read_metis

PROGRAMS = {"redumis": "redumis", "onlinemis": "online_mis"}
CLOCKS = ("process", "own")
_REDUMIS = re.compile(r"^\d+\t\t([A-Z][A-Za-z -]*?)\t+(\d+)\t(\d+)\t([0-9.eE+-]+)$")      # repetition, operator, its size, best size, time
_ONLINE = re.compile(r"^Size:\t+(\d+)\t\[([0-9.eE+-]+)\]$")                               # size, time


def parse_line(line: str) -> tuple[int, float] | None:
    """(best size, seconds on KaMIS's clock) of a log line that reports a better set, else None."""
    line = line.rstrip("\r\n")
    m = _REDUMIS.match(line)
    if m:
        return int(m[3]), float(m[4])
    m = _ONLINE.match(line)
    return (int(m[1]), float(m[2])) if m else None


def run_kamis(graph, adj: np.ndarray, program: str, time_limit: float, seed: int) -> dict:
    """One run on the METIS file `graph` of adj: {size, better: [[size, process seconds, own seconds], ...]}."""
    exe = Path(os.environ["KAMIS_BIN"]).resolve() / PROGRAMS[program]
    with tempfile.TemporaryDirectory() as d:                                          # KaMIS writes ./logs
        out, better, tail = Path(d) / "set.txt", [], []
        t0 = time.perf_counter()
        with subprocess.Popen([str(exe), str(Path(graph).resolve()), f"--time_limit={float(time_limit)}", f"--seed={seed}", f"--output={out}"],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=d, env={**os.environ, "OMP_NUM_THREADS": "1"}) as p:
            guard = threading.Timer(time_limit + 120, p.kill)
            guard.start()
            for line in p.stdout:
                t, hit = time.perf_counter() - t0, parse_line(line)
                tail = (tail + [line])[-10:]
                if hit:
                    better.append([hit[0], t, hit[1]])
            p.wait()
            guard.cancel()
        wall = time.perf_counter() - t0
        if p.returncode or not out.exists():
            raise RuntimeError(f"{program} ended with exit code {p.returncode}: {''.join(tail)}")
        b = np.array(out.read_text().split(), dtype=np.int64) > 0
    if len(b) != len(adj) or not is_independent(adj, b):
        raise RuntimeError(f"{program}: the output is not an independent set of the graph")
    if int(b.sum()) > max((x[0] for x in better), default=0):                         # a last set that no log line has
        better.append([int(b.sum()), wall, wall])
    return {"size": int(b.sum()), "better": better}


def first_reach(better: list, target: int) -> list | None:
    """[process seconds, own seconds] of the first log line with at least `target` nodes."""
    return next((x[1:] for x in better if x[0] >= target), None)


def tts(times: list) -> float | None:
    """TTS(0.99) with the best stop time; times: seconds to the wanted size, one per seed, None where a seed does not reach it."""
    done = sorted(t for t in times if t is not None)
    return min((tts99(sum(x <= t for x in done) / len(times), t) for t in done), default=None)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = settings("stocks")["kamis"]
    p.add_argument("graphs", nargs="+")
    p.add_argument("--sizes", help="JSON of stocks.highs with the proven sizes")
    p.add_argument("--time-limit", type=float, default=cfg["time_limit_s"])
    p.add_argument("--jobs", type=int, default=1, help="runs at the same time (the paper: at most 64 on 144 cores)")
    p.add_argument("--out", default="results/stocks_kamis.json")
    a = p.parse_args(argv)
    if "KAMIS_BIN" not in os.environ:
        p.error("KAMIS_BIN is not set")
    known = json.loads(Path(a.sizes).read_text()) if a.sizes else {}
    adj = {g: read_metis(g) for g in a.graphs}
    tasks = [(g, prog, s) for g in a.graphs for prog in PROGRAMS for s in cfg["seeds"]]
    with ThreadPoolExecutor(a.jobs) as ex:
        runs = dict(zip(tasks, ex.map(lambda t: run_kamis(t[0], adj[t[0]], t[1], a.time_limit, t[2]), tasks)))
    out = {}
    for g in a.graphs:
        name = Path(g).stem
        target = max([known.get(name, {"size": 0})["size"]] + [r["size"] for t, r in runs.items() if t[0] == g])
        e = out[name] = {"n": len(adj[g]), "size": target, "seeds": len(cfg["seeds"])}
        for prog in PROGRAMS:
            hits = [first_reach(runs[g, prog, s]["better"], target) for s in cfg["seeds"]]
            e[prog] = {c: sorted((h[i] for h in hits if h), key=float) for i, c in enumerate(CLOCKS)}
            e[prog]["tts99_s"] = {c: tts([h and h[i] for h in hits]) for i, c in enumerate(CLOCKS)}
            print(f"{name} {prog}: {len(e[prog]['process'])} of {e['seeds']} seeds reach {target}, TTS(0.99) {e[prog]['tts99_s']['process']} s", flush=True)
    write_json(a.out, out)


if __name__ == "__main__":
    main()
