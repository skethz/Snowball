"""QHap's SNP graph, post-processing and scorer, called from a clone of its repository (Apache-2.0, not part of this one).

    git clone https://github.com/Zr1311/QHap && git -C QHap checkout d6648df60e6ddce391b1a0f804ca15d3fca0c2bd
    export QHAP_DIR=$PWD/QHap
    pip install torch numba pandas networkx pysam      (pysam only to extract the fragments again)

The clone holds what Table 7 needs of HG002 (HiFi reads on CHM13v2) for the regions MHC (chr6:28,477,797-33,448,354) and chr22: the SNPs,
the fragments (per read the letters at its SNPs) and the true phasing. They are unpacked into data_hap/ beside this package on first use.

Ising form: QHap minimizes E(s) = sum_{i<j} w_ij s_i s_j over the edge weights w_ij, minus the summed evidence of all reads that cover both
SNPs. s_i = +1: the first copy has the letter `sequence1` of SNP i in QHap's start, -1: the other letter. No fields."""
import gzip
import importlib.util
import os
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data_hap"
REGIONS = ("MHC", "chr22")
MHC = (28_477_797, 33_448_354)
OUTSIDE = "chr6_without_MHC"                 # the region on which the settings were chosen (haplotypes/tune.py)


@dataclass(eq=False)
class SnpGraph:
    """pos int64 (n,): SNP positions in the order of the VCF; w: CSR float64 (n, n), symmetric, zero diagonal; ctx: QHap's objects."""
    pos: np.ndarray
    w: sp.csr_matrix
    ctx: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.w.shape != (len(self.pos),) * 2:
            raise ValueError(f"w is {self.w.shape} for {len(self.pos)} SNPs")

    @property
    def n(self) -> int:
        return len(self.pos)


def clone() -> Path:
    if "QHAP_DIR" not in os.environ:
        raise SystemExit("QHAP_DIR is not set: the directory of QHap's clone (see haplotypes/qhap.py)")
    d = Path(os.environ["QHAP_DIR"]).resolve()
    for sub in ("SNP-based", "data"):
        if not (d / sub).is_dir():
            raise SystemExit(f"{d / sub} not found (QHAP_DIR)")
        if str(d / sub) not in sys.path:
            sys.path.append(str(d / sub))
    return d


def solver_modules():
    """QHap's solver and post-processing, on one CPU thread."""
    import torch
    torch.set_num_threads(1)
    clone()
    import BSB_get_haplotype
    import phasing_post_processing
    return BSB_get_haplotype, phasing_post_processing


def region_files(region: str) -> dict:
    """{vcf, frags, truth: paths of the unpacked files, dir, chrom}."""
    out = CACHE / region
    out.mkdir(parents=True, exist_ok=True)
    files = {"vcf": out / "input.vcf", "frags": out / "fragments.txt", "truth": out / "truth.vcf", "dir": out}
    if region != OUTSIDE:                    # tune.py writes the files of that one
        d = clone() / "data"
        for key, src in (("vcf", d / "HiFi" / f"{region}.input.vcf.gz"), ("frags", d / "HiFi" / f"{region}.fragments.txt.gz"),
                         ("truth", d / "HG002_CHM13v2" / f"{region}.phased_snps.vcf.gz")):
            if not files[key].exists():
                with gzip.open(src, "rb") as fi, open(files[key], "wb") as fo:
                    shutil.copyfileobj(fi, fo)
    missing = [str(files[k]) for k in ("vcf", "frags", "truth") if not files[k].exists()]
    if missing:
        raise SystemExit(f"missing: {', '.join(missing)}")
    with open(files["vcf"]) as f:
        files["chrom"] = next(line for line in f if not line.startswith("#")).split("\t")[0]
    return files


def snp_graph(region: str) -> SnpGraph:
    """The graph of a region, built by QHap's own functions, in the SNP order of the VCF."""
    clone()
    import get_init_matrix
    import get_matrix
    import get_Snps_Map_n_block
    import init_haplotype
    f = region_files(region)
    res = get_init_matrix.build_snp_sparse_matrix(str(f["vcf"]), str(f["frags"]))
    matrix, pos_map = res["sparse_matrix"], res["position_to_column"]
    hap, _ = init_haplotype.generate_haplotype_data(str(f["vcf"]), matrix, pos_map)
    weighted = get_matrix.process_sparse_matrices(matrix, pos_map, hap, res["sparse_correct_rate"])
    comps = get_Snps_Map_n_block.main(weighted, pos_map, fragment_reads_1_line_count=0, a=1)
    pos = np.array(res["sorted_positions"], dtype=np.int64)
    at = {int(p): i for i, p in enumerate(pos)}
    edges = [(at[p1], at[p2], w) for _, es in comps for p1, p2, w in es]
    ii, jj, ww = zip(*edges)
    upper = sp.coo_matrix((ww, (ii, jj)), shape=(len(pos),) * 2)
    w = (upper + upper.T).tocsr()
    w.sort_indices()
    alleles = {int(p): (a, b) for p, a, b in zip(hap["positions"], hap["sequence1"], hap["sequence2"])}
    return SnpGraph(pos, w, dict(region=region, files=f, components=comps, init_haplotype=hap, matrix=matrix, pos_map=pos_map, alleles=alleles))


def blocks_of(g: SnpGraph) -> list[np.ndarray]:
    """QHap's blocks: the connected components with at least two SNPs."""
    k, lab = connected_components(g.w, directed=False)
    return [b for b in (np.flatnonzero(lab == c) for c in range(k)) if len(b) >= 2]


# ---- phased VCF files and their errors -----------------------------------------------------------------------------------------------

def write_phased_vcf(g: SnpGraph, s: np.ndarray, path) -> None:
    """The spins as a phased VCF, written by QHap. The phase set of a block is its smallest position; SNPs outside every block stay unphased."""
    bsb, _ = solver_modules()
    out = []
    for i, b in enumerate(blocks_of(g)):
        pairs = {int(g.pos[u]): g.ctx["alleles"][int(g.pos[u])][::1 if s[u] > 0 else -1] for u in b if int(g.pos[u]) in g.ctx["alleles"]}
        out.append({"block_idx": i, "phase_set": int(g.pos[b].min()), "positions": [int(g.pos[u]) for u in b], "phasing": pairs})
    bsb.save_phased_vcf(str(g.ctx["files"]["vcf"]), out, str(path))


def post_process(g: SnpGraph, vcf, out) -> Path:
    """QHap's post-processing of a phased VCF (directory `out` gets the new file)."""
    _, post = solver_modules()
    f = g.ctx["files"]
    post.apply_phasing_post_processing(str(f["vcf"]), str(f["frags"]), str(vcf), g.ctx["matrix"], g.ctx["pos_map"], str(out))
    return Path(out) / "phased_improved.vcf"


_GT = re.compile(r"[01]\|[01]$|[01.]/[01.]$")


def _lines(path):
    with open(path, newline="\n") as fh:
        for line in fh:
            yield line.rstrip("\n").replace("\r", "")                       # the VCF files of the clone end in CR LF


def records(path):
    """Data lines of a one-sample VCF as (first eight fields, genotype, phase set or None); None: the record is not phased."""
    for line in _lines(path):
        if line.startswith("#"):
            continue
        f = line.split("\t")
        fmt, val = f[8].split(":"), f[9].split(":")
        gt = val[fmt.index("GT")]
        if len(f) != 10 or not _GT.match(gt):
            raise ValueError(f"{path}: cannot read the record {f[0]}:{f[1]}")
        j = fmt.index("PS") if "PS" in fmt else len(val)
        ps = val[j] if j < len(val) else "."
        yield f[:8], gt, (ps if "|" in gt and ps not in (".", "") else None)


def rewrite(src, dst) -> None:
    """Writes `src` with the sample fields GT:PS, since QHap's scorer takes the phase set from the last field. A record without a phase set
    becomes unphased."""
    head = [line for line in _lines(src) if line.startswith("#")]
    if not any(h.startswith("##FORMAT=<ID=PS,") for h in head):
        head.insert(len(head) - 1, '##FORMAT=<ID=PS,Number=1,Type=Integer,Description="Phase set identifier">')
    with open(dst, "w") as fh:
        fh.writelines(h + "\n" for h in head)
        for f, gt, ps in records(src):
            fh.write("\t".join(f + ["GT:PS", f"{gt}:{ps}" if ps else gt.replace("|", "/") + ":."]) + "\n")


def score(vcf, region: str) -> dict:
    """Switch and Hamming errors, phased SNPs and N50 of a phased VCF by QHap's data/evaluate.py."""
    f = region_files(region)
    spec = importlib.util.spec_from_file_location("qhap_evaluate", clone() / "data" / "evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if [(x[0], x[1]) for x, _, _ in records(f["vcf"])] != [(x[0], x[1]) for x, _, _ in records(vcf)]:
        raise ValueError(f"{vcf} does not hold the SNPs of the input")
    with tempfile.TemporaryDirectory() as d:
        rewrite(vcf, Path(d) / "gtps.vcf")
        r = mod.evaluate(Path(d) / "gtps.vcf", Path(f["truth"]), f["chrom"])
    return {"switch_errors": r["switch_error_n_minus_one"]["errors"], "hamming_errors": r["hamming_error"]["errors"],
            "switch_error_pct": r["switch_error_n_minus_one"]["percent"], "hamming_error_pct": r["hamming_error"]["percent"],
            "phased_snps": r["other_metrics"]["phased_records"], "n50_bp": r["other_metrics"]["n50_bp"]["value"]}


def errors(g: SnpGraph, s: np.ndarray) -> dict:
    """{before, after: score of the spins before and after QHap's post-processing}. Table 7 reports `after`."""
    region = g.ctx["region"]
    with tempfile.TemporaryDirectory(dir=g.ctx["files"]["dir"]) as d:
        raw = Path(d) / "phased.vcf"
        write_phased_vcf(g, s, raw)
        return {"before": score(raw, region), "after": score(post_process(g, raw, d), region)}
