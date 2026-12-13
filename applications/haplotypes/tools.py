"""The other tools of Table 7 on the same SNPs and reads, with their times and errors. Needs QHap's clone (haplotypes/qhap.py).

usage: python3 -m haplotypes.tools qhap     [--device cuda|cpu]      QHap's solver, from the finished graph, with the transfer to the GPU
       python3 -m haplotypes.tools hapcut2  --bin DIR                on the fragments of QHap's extraction
       python3 -m haplotypes.tools hapcut2  --bin DIR --bam BAM --reference FASTA       HapCUT2's own extraction first
       python3 -m haplotypes.tools whatshap --bam BAM [--reference FASTA]
       python3 -m haplotypes.tools stages   --bam BAM                QHap's steps around the solver, once per region
       options: [--regions MHC,chr22] [--repeats 5] [--out results/haplotypes_<tool>.json]

--bam and --reference take one file per region, separated by commas (one reference for all). The table takes, of the two settings of
HapCUT2 and of WhatsHap, the one with fewer errors: HapCUT2 on QHap's fragments, WhatsHap without a reference.

    HapCUT2    github.com/vibansal/HapCUT2, commit 9a10aba2a6782cd46327faf6a2271d41002c81b3; --bin is the directory of HAPCUT2 and extractHAIRS
    WhatsHap   pip install whatshap==2.8
    reads      MHC: chr6.bam by QHap's demo/download_chr6.py; chr22: chr22.bam by QHap's data/download.py HiFi chr22
    reference  chm13v2.0.fa (T2T-CHM13v2.0 analysis set, 3,156,259,703 bytes unpacked), with its .fai index

Times of the table: `solve` of QHap, `process` of HapCUT2 (one process, with its file access), `phasing` of WhatsHap, its own clock for
the phasing step. Every median is over five repeats; QHap gets the repeat number as the seed of PyTorch, after one solve that is not timed."""
import argparse
import os
import re
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from common.card import write_json
from haplotypes.qhap import MHC, clone, post_process, region_files, score, snp_graph, solver_modules


def timed(cmd, log: Path) -> float:
    with open(log, "w") as fh:
        t0 = time.perf_counter()
        code = subprocess.run([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=fh, stderr=subprocess.STDOUT).returncode
        seconds = time.perf_counter() - t0
    if code:
        raise RuntimeError(f"exit code {code}: {' '.join(map(str, cmd))}\n{log.read_text()[-2000:]}")
    return seconds


def solve_qhap(g, seed: int, out: Path) -> dict:
    """QHap's process_blocks without its post-processing; the writing of the VCF is timed apart from the solve. Writes out/phased.vcf."""
    import torch
    bsb, _ = solver_modules()

    def clock():
        if torch.cuda.is_available():
            torch.cuda.synchronize()
        return time.perf_counter()

    save, spent = bsb.save_phased_vcf, []

    def timed_save(*a):
        t = clock()
        save(*a)
        spent.append(time.perf_counter() - t)

    torch.manual_seed(seed)
    bsb.save_phased_vcf = timed_save
    try:
        t0 = clock()
        bsb.process_blocks(g.ctx["components"], g.ctx["init_haplotype"], str(out), str(g.ctx["files"]["vcf"]), enable_post_processing=False)
        total = clock() - t0
    finally:
        bsb.save_phased_vcf = save
    return {"solve": total - sum(spent), "vcf_writing": sum(spent)}


def qhap(region: str, repeats: int, a) -> list[dict]:
    import torch
    if (a.device == "cuda") != torch.cuda.is_available():
        raise SystemExit(f"PyTorch sees {'a' if torch.cuda.is_available() else 'no'} GPU, --device is {a.device}")
    g, rows = snp_graph(region), []
    for rep in range(-1, repeats):                                           # -1: the solve that is not timed
        with tempfile.TemporaryDirectory(dir=g.ctx["files"]["dir"]) as d:
            t = solve_qhap(g, 1000 if rep < 0 else rep, Path(d))
            if rep >= 0:
                t0 = time.perf_counter()
                improved = post_process(g, Path(d) / "phased.vcf", d)
                rows.append({"seconds": {**t, "post_processing": time.perf_counter() - t0}, **score(improved, region)})
    return rows


def hapcut2(region: str, repeats: int, a) -> list[dict]:
    f, rows = region_files(region), []
    for _ in range(repeats):
        with tempfile.TemporaryDirectory() as d:
            t, frags = {}, f["frags"]
            if a.reference:
                frags = Path(d) / "fragments.txt"
                where = ["--region", f"chr6:{MHC[0]}-{MHC[1]}"] if region == "MHC" else []
                t["extraction"] = timed([Path(a.bin) / "extractHAIRS", "--pacbio", "1", "--bam", a.bam[region], "--VCF", f["vcf"], "--out", frags,
                                         "--ref", a.reference, *where], Path(d) / "extract.log")
            t["process"] = timed([Path(a.bin) / "HAPCUT2", "--fragments", frags, "--VCF", f["vcf"], "--output", Path(d) / "out"], Path(d) / "log")
            rows.append({"seconds": t, **score(Path(d) / "out.phased.VCF", region)})
    return rows


def whatshap(region: str, repeats: int, a) -> list[dict]:
    f, rows = region_files(region), []
    ref = ["--reference", a.reference] if a.reference else ["--no-reference"]
    for _ in range(repeats):
        with tempfile.TemporaryDirectory() as d:
            log = Path(d) / "log"
            t = timed([sys.executable, "-m", "whatshap", "phase", *ref, "--ignore-read-groups", "-o", Path(d) / "out.vcf", f["vcf"], a.bam[region]], log)
            own = {k.lower(): float(v) for k, v in re.findall(r"^Time spent (?:on )?(.+?):\s+([\d.]+) s\s*$", log.read_text(), re.M)}
            rows.append({"seconds": {"process": t, "phasing": own["phasing"]}, **score(Path(d) / "out.vcf", region)})
    return rows


def stages(region: str, repeats: int, a) -> list[dict]:
    """The extraction of the fragments from the aligned reads (QHap's tool with its eight workers) and the building of the graph."""
    f = region_files(region)
    with tempfile.TemporaryDirectory() as d:
        t = {"extraction": timed([sys.executable, clone() / "extractHAIRS.py", "--bam", a.bam[region], "--VCF", f["vcf"], "--out", Path(d) / "fragments.txt"],
                                 Path(d) / "log")}
        if sorted(open(Path(d) / "fragments.txt")) != sorted(open(f["frags"])):
            raise RuntimeError("the extracted fragments differ from the ones in the clone")
    t0 = time.perf_counter()
    snp_graph(region)
    return [{"seconds": {**t, "graph": time.perf_counter() - t0}}]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    tools = {"qhap": qhap, "hapcut2": hapcut2, "whatshap": whatshap, "stages": stages}
    p.add_argument("tool", choices=tools)
    p.add_argument("--regions", default="MHC,chr22")
    p.add_argument("--repeats", type=int, default=5)
    p.add_argument("--device", choices=["cuda", "cpu"], default="cuda")
    p.add_argument("--bin")
    p.add_argument("--bam")
    p.add_argument("--reference")
    p.add_argument("--out")
    a = p.parse_args(argv)
    regions = a.regions.split(",")
    if a.device == "cpu" and a.tool == "qhap":
        os.environ["CUDA_VISIBLE_DEVICES"] = ""                              # before PyTorch is imported
    if a.tool == "hapcut2" and not a.bin or (a.tool in ("whatshap", "stages") or a.reference) and not a.bam:
        p.error("--bin or --bam is missing")
    a.bam = dict(zip(regions, a.bam.split(","))) if a.bam else {}
    out = {}
    for r in regions:
        rows = tools[a.tool](r, a.repeats, a)
        med = {k: statistics.median(x["seconds"][k] for x in rows) for k in rows[0]["seconds"]}
        out[r] = {"repeats": rows, "median_seconds": med}
        print(f"{r}: " + ", ".join(f"{k} {v:.3g} s" for k, v in med.items()) + ("" if a.tool == "stages" else
              f"; Hamming errors {statistics.mean(x['hamming_errors'] for x in rows):g}, switch errors {statistics.mean(x['switch_errors'] for x in rows):g}"))
    write_json(a.out or f"results/haplotypes_{a.tool}.json", out)


if __name__ == "__main__":
    main()
