"""Choice of Snowball's settings on chromosome 6 without the MHC. Needs QHap's clone, its tool to extract fragments and the reads of chr6.

    python3 "$QHAP_DIR/demo/download_chr6.py"                       QHap's own download of chr6.bam (3.2 GB) and chr6.bam.bai
    python3 -m haplotypes.tune files CHR6.bam                        SNPs, fragments and true phasing of the region -> data_hap/
    python3 -m haplotypes.tune first  [--jobs N]                     192 configurations, K = 8,192, 64 runs, one seed
    python3 -m haplotypes.tune second [--jobs N]                     the best 8 with K {8,192, 32,768}, {64, 256} runs, three seeds

Window size 688 and 6 bits are those of the configuration. Order of the first step: Hamming errors, then switch errors; of the second one:
their means over the seeds, then the time. The errors are those after QHap's post-processing. The winner is settings/haplotypes.json."""
import argparse
import gzip
import itertools
import json
import re
import statistics
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from common.card import write_json
from common.engine import CONFIGS
from common.ids import RunIds
from common.runner import run_snowball
from common.settings import settings
from haplotypes.phasing import phase
from haplotypes.qhap import CACHE, MHC, OUTSIDE, clone, errors, snp_graph

FIRST, SECOND = "results/haplotypes_tune_first.json", "results/haplotypes_tune_second.json"


def files(bam: str) -> None:
    """The called SNPs of chr6 that the truth holds too, outside the MHC; the rule gives QHap's own input files of the MHC and chr22."""
    d = clone() / "data"

    def read(path):
        with gzip.open(path, "rt") as fh:
            lines = fh.readlines()
        at = next(i for i, line in enumerate(lines) if not line.startswith("#"))
        return lines[:at], lines[at:]

    pos = lambda line: int(line.split("\t")[1])  # noqa: E731
    head, calls = read(d / "HiFi" / "chr6.vcf.gz")
    thead, truth = read(d / "HG002_CHM13v2" / "chr6.phased_snps.vcf.gz")
    known, out = {pos(x) for x in truth}, CACHE / OUTSIDE
    out.mkdir(parents=True, exist_ok=True)
    (out / "input.vcf").write_text("".join(head + [x for x in calls if pos(x) in known and not MHC[0] <= pos(x) <= MHC[1]]))
    (out / "truth.vcf").write_text("".join(thead + [x for x in truth if not MHC[0] <= pos(x) <= MHC[1]]))
    subprocess.run([sys.executable, str(clone() / "extractHAIRS.py"), "--bam", bam, "--VCF", str(out / "input.vcf"), "--out", str(out / "fragments.txt")],
                   check=True)


def run_ids(seed: int, name: str) -> RunIds:
    """seed 0: first step, 1 to 3: second step."""
    kind, k = re.fullmatch(r"(win|orient)(\d+)", name).groups()
    return RunIds(3, 0, 2_000_000 + 100_000 * seed + int(k) + (50_000 if kind == "orient" else 0))


_graph = None


def _cell(t):
    global _graph
    cfg, K, runs, seed = t
    _graph, c, solved = _graph or snp_graph(OUTSIDE), CONFIGS["688"], []
    sched = {k: cfg[k] for k in ("T0", "T1", "q", "lam", "mode")}

    def solve(problems):
        """On the model at 4/5 cycles field latency, with as many groups as the problem fills."""
        out = {}
        for p in problems:
            r = run_snowball(p, K=K, **sched, B=c.B, lat=4, ids=run_ids(seed, p.name), runs=runs, threads=1)
            out[p.name] = r.spins[int(np.argmin(r.energy))]
        solved.extend(out)
        return out
    e = errors(_graph, phase(_graph, settings("haplotypes")["window"], solve, c.B, cfg["clip"]))["after"]
    print(cfg, K, runs, seed, e["hamming_errors"], e["switch_errors"], flush=True)
    return {"hamming": e["hamming_error_pct"], "switch": e["switch_error_pct"], "time_s": len(solved) * runs * (K + c.c) / (c.mhz * 1e6)}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["files", "first", "second"])
    p.add_argument("bam", nargs="?")
    p.add_argument("--jobs", type=int, default=1)
    a = p.parse_args(argv)
    t = settings("haplotypes")["tuning"]
    if a.cmd == "files":
        files(a.bam)
        return
    with ProcessPoolExecutor(a.jobs) as ex:
        if a.cmd == "first":
            cfgs = [dict(zip(t["grid"], v)) for v in itertools.product(*t["grid"].values())]
            rows = list(ex.map(_cell, [(c, t["first"]["K"], t["first"]["runs"], 0) for c in cfgs]))
            ranked = sorted(zip(cfgs, rows), key=lambda x: (x[1]["hamming"], x[1]["switch"]))
            write_json(FIRST, [{**c, **r} for c, r in ranked])
            return
        best = [{k: c[k] for k in t["grid"]} for c in json.loads(Path(FIRST).read_text())[:t["first"]["keep"]]]
        cells = list(itertools.product(best, t["second"]["K"], t["second"]["runs"]))
        rows = list(ex.map(_cell, [(*c, seed) for c in cells for seed in range(1, t["second"]["seeds"] + 1)]))
    n, out = t["second"]["seeds"], []
    for i, (c, K, runs) in enumerate(cells):
        r = rows[n * i:n * i + n]
        out.append({**c, "K": K, "runs": runs, **{k: statistics.mean(x[k] for x in r) for k in ("hamming", "switch", "time_s")}})
    out.sort(key=lambda r: (r["hamming"], r["switch"], r["time_s"]))
    write_json(SECOND, out)
    print(f"chosen: {out[0]}")


if __name__ == "__main__":
    main()
