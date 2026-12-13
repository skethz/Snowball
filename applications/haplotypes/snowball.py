"""Phasing with Snowball (Table 7), on the card or on the cycle-level model. Needs QHap's clone (haplotypes/qhap.py).

usage: python3 -m haplotypes.snowball [--regions MHC,chr22] [--repeats 5] [--host BUILD_DIR/build/host_app [--compare]]
                                      [--out results/haplotypes.json]
The lowest energy of 256 runs solves a problem. The times are those of the optimization step: the sum over all problems and runs. A region
and repeat prints its time, the Hamming and the switch errors after QHap's post-processing. On the model one repeat takes about 3 minutes of
one core for the MHC (23 problems) and 8 for chr22 (73 problems); --threads uses more."""
import argparse
import re
import statistics

import numpy as np

from common.card import Job, add_arguments, options, run, write_json
from common.ids import RunIds
from common.settings import settings
from haplotypes.phasing import phase
from haplotypes.qhap import errors, snp_graph


def run_ids(region: str, repeat: int, name: str) -> RunIds:
    """The run IDs of the paper, a block of its own for every region, repeat and problem."""
    kind, k = re.fullmatch(r"(win|orient)(\d+)", name).groups()
    base, step = {"MHC": (8_000_000, 1 << 20), "chr22": (13_000_000, 600_000)}[region]
    return RunIds(3, 1, base + repeat * step + int(k) + (500_000 if kind == "orient" else 0))


def solver(schedule: dict, runs: int, ids_of, configuration: str, log: list, **how):
    """solve([instances]) of haplotypes.phasing.phase: the spins of the lowest energy of `runs` runs per problem (the first on a tie)."""
    def solve(problems):
        if not problems:
            return {}
        res = run([Job(p.name, p, schedule, ids_of(p.name), runs) for p in problems], configuration, **how)
        log.extend((name, runs, r.device_s, r.host_s) for name, r in res.items())
        return {name: r.spins[int(np.argmin(r.energy))] for name, r in res.items()}
    return solve


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cfg = settings("haplotypes")
    p.add_argument("--regions", default="MHC,chr22")
    p.add_argument("--repeats", type=int, default=cfg["repeats"])
    p.add_argument("--runs", type=int, default=cfg["runs"])
    p.add_argument("--out", default="results/haplotypes.json")
    add_arguments(p)
    a = p.parse_args(argv)
    out = {}
    for region in a.regions.split(","):
        g, rows = snp_graph(region), []
        for rep in range(a.repeats):
            log: list = []
            how = options(a)
            if a.workdir:
                how["workdir"] = f"{a.workdir}/{region}_{rep}"
            s = phase(g, cfg["window"], solver(cfg["schedule"], a.runs, lambda name: run_ids(region, rep, name), cfg["configuration"], log, **how),
                      cfg["bits"], cfg["clip"])
            e = errors(g, s)
            rows.append({"problems": len(log), "device_s": sum(r * d for _, r, d, _ in log),
                         "host_s": sum(r * h for _, r, _, h in log) if a.host else None, **{f"{k}_{x}": v for x, y in e.items() for k, v in y.items()}})
            t = rows[-1]["host_s"] or rows[-1]["device_s"]
            print(f"{region} repeat {rep}: {len(log)} problems, {t:.3g} s, Hamming errors {e['after']['hamming_errors']}, "
                  f"switch errors {e['after']['switch_errors']}", flush=True)
        out[region] = {"snps": g.n, "repeats": rows, "hamming_errors_mean": statistics.mean(r["hamming_errors_after"] for r in rows),
                       "switch_errors_mean": statistics.mean(r["switch_errors_after"] for r in rows)}
    write_json(a.out, out)


if __name__ == "__main__":
    main()
