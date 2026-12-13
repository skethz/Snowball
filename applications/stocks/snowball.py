"""Snowball on market graphs (Table 6), on the card or on the cycle-level model.

usage: python3 -m stocks.snowball GRAPH.graph ... [--sizes results/stocks_kamis.json] [--runs N]
                                  [--host BUILD_DIR/build/host_app [--compare]] [--out results/stocks.json]
--sizes: JSON with the wanted size per graph (of stocks.kamis or stocks.highs); without it the largest set of the runs is the wanted one.
The schedule follows the size class of the graph (settings/stocks.json). The run IDs are those of the paper for graphs named
top<size>_<year>; other graphs get IDs of their own. On the model, a run takes 0.2 to 0.3 s of one core."""
import argparse
import json
import zlib
from pathlib import Path

import numpy as np

from common.card import Job, add_arguments, options, run, write_json
from common.ids import RunIds
from common.settings import settings
from common.stats import p_success, tts99
from stocks.graph import kind, read_metis, repair, to_instance

SIZES = (100, 500, 1500)


def run_ids(path) -> RunIds:
    """Paper: instance 1000 + i, i = the index over the year-ends 2016 to 2025, each with its graphs of 100, 500 and 1,500 stocks."""
    size, year = kind(path)
    if year is not None and 2016 <= year <= 2025:
        return RunIds(2, 1, 1000 + 3 * (year - 2016) + SIZES.index(size))
    return RunIds(2, 1, 2_000_000 + zlib.crc32(Path(path).stem.encode()) % 1_000_000)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = settings("stocks")
    p.add_argument("graphs", nargs="+")
    p.add_argument("--sizes")
    p.add_argument("--runs", type=int, default=cfg["runs"])
    p.add_argument("--out", default="results/stocks.json")
    add_arguments(p)
    a = p.parse_args(argv)
    known = json.loads(Path(a.sizes).read_text()) if a.sizes else {}
    adj = {Path(g).stem: read_metis(g) for g in a.graphs}
    jobs = [Job(Path(g).stem, to_instance(adj[Path(g).stem], Path(g).stem), cfg["schedules"][str(kind(g)[0])], run_ids(g), a.runs) for g in a.graphs]
    out = {}
    for name, r in run(jobs, cfg["configuration"], **options(a)).items():
        fixed = [repair(adj[name], s > 0) for s in r.spins]
        size = np.array([int(b.sum()) for b, _ in fixed])
        changed = sum(not np.array_equal(b, s > 0) for (b, _), s in zip(fixed, r.spins))
        target = known.get(name, {"size": int(size.max())})["size"]
        prob, lo, hi = p_success(size, target, "max")
        t = r.host_s or r.device_s
        out[name] = {"n": len(adj[name]), "size": target, "best": int(size.max()), "runs": a.runs, "successes": int((size >= target).sum()), "p": prob,
                     "p_lo": lo, "p_hi": hi, "repaired_runs": changed, "calibration_runs": r.n_cal, "device_s": r.device_s, "host_s": r.host_s,
                     "tts99_s": None if prob == 0 else tts99(prob, t)}
        print(f"{name}: {out[name]['successes']}/{a.runs} runs reach {target} (best {size.max()}), TTS(0.99) "
              f"{'-' if prob == 0 else format(1e3 * tts99(prob, t), '.3g')} ms ({'host-inclusive' if r.host_s else 'device'})")
    write_json(a.out, out)


if __name__ == "__main__":
    main()
