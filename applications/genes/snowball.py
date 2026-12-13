"""Frustration index of the four gene networks with Snowball (Table 5), on the card or on the cycle-level model.

usage: python3 -m genes.snowball [--all] [--runs N] [--host BUILD_DIR/build/host_app [--compare]] [--out results/genes.json]
  default: the copies and run length of Table 5 per network; --all: every run length (2,048, 8,192, 32,768) with one copy and with as
  many copies as fit, the cells from which those of Table 5 were chosen.
Several copies of a network go into one run (common.instance.pack_instance), so a run succeeds if one of its copies reaches L.
A cell holds runs, successes, the device time (K + c) / f per run and, on the card, the mean host time per run.
On the model the whole of --all takes about 15 minutes of one core; the results equal the card's bit for bit."""
import argparse

from common.card import Job, add_arguments, options, run, write_json
from common.ids import RunIds
from common.instance import SPINS, copy_energies, pack_instance
from common.settings import settings
from common.stats import p_success, tts99
from genes.networks import DATA, NETS, load_signed, to_instance


def run_ids(index: int, copies: int) -> RunIds:
    """The run IDs of the paper: instance = network index for one copy, 16 + network index for packed problems."""
    return RunIds(1, 1, index if copies == 1 else 16 + index)


def cells(every: bool, n: dict) -> list[tuple[str, int, int]]:
    """(network, copies, K)."""
    s = settings("genes")
    if not every:
        return [(net, s["table5"][net]["copies"], s["table5"][net]["K"]) for net in NETS if net in n]
    return [(net, c, int(K)) for net in NETS if net in n for c in sorted({1, SPINS // n[net]}) for K in s["schedules"]]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = settings("genes")
    p.add_argument("--all", action="store_true")
    p.add_argument("--nets", default=",".join(NETS))
    p.add_argument("--runs", type=int, default=cfg["runs"])
    p.add_argument("--networks", default=str(DATA), help="directory of the network files")
    p.add_argument("--out", default="results/genes.json")
    add_arguments(p)
    a = p.parse_args(argv)
    inst = {net: to_instance(load_signed(net, a.networks)) for net in a.nets.split(",")}
    jobs = []
    todo = cells(a.all, {k: v.n for k, v in inst.items()})
    for net, c, K in todo:
        prob = inst[net] if c == 1 else pack_instance(inst[net], c)
        jobs.append(Job(f"{net}_x{c}_K{K}", prob, {**cfg["schedules"][str(K)], "K": K}, run_ids(NETS.index(net), c), a.runs))
    res = run(jobs, cfg["configuration"], **options(a))
    out: dict = {}
    for (net, c, K), j in zip(todo, jobs):
        r = res[j.name]
        violated = (inst[net].meta["m"] + copy_energies(inst[net], r.spins, c)) // 2      # (runs, copies)
        best = violated.min(1)
        out.setdefault(net, {"n": inst[net].n, "edges": inst[net].meta["m"], "best": int(best.min()), "cells": []})
        out[net]["best"] = min(out[net]["best"], int(best.min()))
        out[net]["cells"].append({"copies": c, "K": K, "runs": a.runs, "_best": best, "calibration_runs": r.n_cal, "device_s": r.device_s,
                                  "host_s": r.host_s})
    known = {"yeast": 41, "ecoli": 371, "egfr": 193, "macrophage": 332}          # proven by genes/highs.py
    for net, e in out.items():
        e["L"] = known[net]
        for x in e["cells"]:
            best = x.pop("_best")
            x["successes"] = int((best <= known[net]).sum())
            x["p"], x["p_lo"], x["p_hi"] = p_success(best, known[net], "min")
            t = x["host_s"] or x["device_s"]
            x["tts99_s"] = None if x["p"] == 0 else tts99(x["p"], t)
            print(f"{net}: {x['copies']} copies, K {x['K']}: {x['successes']}/{x['runs']} runs reach L = {known[net]}, TTS(0.99) "
                  f"{'-' if x['p'] == 0 else format(1e3 * x['tts99_s'], '.3g')} ms ({'host-inclusive' if x['host_s'] else 'device'})")
    write_json(a.out, out)


if __name__ == "__main__":
    main()
