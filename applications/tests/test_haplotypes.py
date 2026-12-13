"""Phasing with windows on made-up reads. Needs numpy and scipy. QHap is not needed: the last test puts a small stand-in with the same
function names in its place, so it checks how this code calls QHap and scores its files, not QHap itself."""
import itertools
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

try:
    import numpy as np
    import scipy.sparse as sp
except ImportError:
    raise unittest.SkipTest('needs numpy and scipy')

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
if not shutil.which('make'):
    raise unittest.SkipTest('needs make and a C++17 compiler')
subprocess.run(['make', '-s', '-C', str(APP / 'model')], check=True)

from common.ids import RunIds  # noqa: E402
from common.settings import settings  # noqa: E402
from haplotypes import phasing, snowball  # noqa: E402

CFG = settings('haplotypes')


def reads_graph(n, reads, length, seed, gap=()):
    """(graph, true spins): every read covers `length` neighboring SNPs of one copy without an error; no read crosses a place in `gap`."""
    rng = np.random.default_rng(seed)
    truth = np.where(rng.random(n) < 0.5, 1, -1)
    w = np.zeros((n, n))
    for _ in range(reads):
        a = rng.integers(0, n - length + 1)
        if any(a < g <= a + length - 1 for g in gap):
            continue
        for i, j in itertools.combinations(range(a, a + length), 2):
            w[i, j] -= truth[i] * truth[j] * rng.uniform(1, 3)
    return SimpleNamespace(n=n, w=sp.csr_matrix(w + w.T)), truth


def solve(problems, K=2048):
    return snowball.solver({**CFG['schedule'], 'K': K}, 16, lambda name: snowball.run_ids('MHC', 0, name), '688', [])(problems)


class Phasing(unittest.TestCase):
    def test_example_of_five_snps(self):
        """Two reads join SNPs 1 and 2 with equal letters (J = +2), one joins 2 and 3 with different ones (J = -1)."""
        J = np.zeros((5, 5))
        J[0, 1], J[1, 2], J[2, 3], J[3, 4] = 2, -1, 1, -2
        g = SimpleNamespace(n=5, w=sp.csr_matrix(-(J + J.T)))
        self.assertEqual((s := phasing.phase(g, 5, solve, 6, 100.0)).tolist(), (s[0] * np.array([1, 1, -1, -1, 1])).tolist())

    def test_windows_give_the_true_copies(self):
        g, truth = reads_graph(60, 400, 6, 1, gap=(37,))                            # two blocks, windows of 16 SNPs
        s = phasing.phase(g, 16, solve, CFG['bits'], CFG['clip'])
        for block in (slice(0, 37), slice(37, 60)):
            self.assertEqual(abs(int((s[block] * truth[block]).sum())), block.stop - block.start)

    def test_unit_couplings(self):
        g, _ = reads_graph(40, 200, 5, 2)
        s = np.where(np.random.default_rng(3).random(40) < 0.5, 1, -1)
        units = phasing.units_of(g, phasing.split_windows(40, 10))
        J, block = phasing.unit_couplings(g, units, s)
        w = g.w.toarray()
        for a, b in itertools.combinations(range(len(units)), 2):
            self.assertAlmostEqual(J[a, b], sum(w[u, v] * s[u] * s[v] for u in units[a] for v in units[b]))
        self.assertEqual(set(block), {0})

    def test_quantize(self):
        w = np.array([[0, 10.0, -1], [10.0, 0, 0.04], [-1, 0.04, 0]])
        self.assertEqual(phasing.quantize(w, 6, 100.0).tolist(), [[0, 63, -6], [63, 0, 0], [-6, 0, 0]])
        self.assertTrue((phasing.quantize(sp.csr_matrix(w), 6, 100.0).toarray() == phasing.quantize(w, 6, 100.0)).all())

    def test_run_ids_of_the_paper_differ(self):
        ids = [snowball.run_ids(r, rep, f'{k}{i}').take(1)[0] for r, n in (('MHC', 16), ('chr22', 43)) for rep in range(5) for k in ('win', 'orient')
               for i in range(n)]
        self.assertEqual(len(set(ids)), len(ids))
        self.assertGreaterEqual(int(np.diff(np.sort(ids)).min()), 1 << 31)
        self.assertEqual(ids[0], RunIds(3, 1, 8_000_000).take(1)[0])


STAND_IN = {
    'SNP-based/get_init_matrix.py': '''
def build_snp_sparse_matrix(vcf, frags):
    pos = [int(l.split("\\t")[1]) for l in open(vcf) if not l.startswith("#")]
    reads = [l.split() for l in open(frags)]
    return {"sparse_matrix": reads, "sparse_correct_rate": None, "position_to_column": {p: i for i, p in enumerate(pos)}, "sorted_positions": pos}
''',
    'SNP-based/init_haplotype.py': '''
def generate_haplotype_data(vcf, matrix, pos_map):
    rows = [l.split("\\t") for l in open(vcf) if not l.startswith("#")]
    return {"positions": [int(r[1]) for r in rows], "sequence1": [r[3] for r in rows], "sequence2": [r[4] for r in rows]}, None
''',
    'SNP-based/get_matrix.py': '''
def process_sparse_matrices(matrix, pos_map, hap, rates):
    return matrix
''',
    'SNP-based/get_Snps_Map_n_block.py': '''
import itertools
def main(reads, pos_map, fragment_reads_1_line_count, a):
    pos, w = list(pos_map), {}
    for start, letters in reads:                    # letters: 0 the reference letter, 1 the other one
        for i, j in itertools.combinations(range(len(letters)), 2):
            k = (pos[int(start) + i], pos[int(start) + j])
            w[k] = w.get(k, 0) - (1 if letters[i] == letters[j] else -1)
    return [(0, [(p, q, float(x)) for (p, q), x in w.items() if x])]
''',
    'SNP-based/BSB_get_haplotype.py': '''
def save_phased_vcf(vcf, results, out):
    letters = {p: (r["phase_set"], a) for r in results for p, a in r["phasing"].items()}
    with open(out, "w") as f:
        for l in open(vcf):
            c = l.rstrip("\\n").split("\\t")
            if not l.startswith("#") and int(c[1]) in letters:
                ps, (a, b) = letters[int(c[1])]
                l = "\\t".join(c[:8] + ["GT:PS", ("0|1" if a == c[3] else "1|0") + f":{ps}"]) + "\\n"
            f.write(l)
''',
    'SNP-based/phasing_post_processing.py': '''
import shutil
def apply_phasing_post_processing(vcf, frags, phased, matrix, pos_map, out):
    shutil.copy(phased, out + "/phased_improved.vcf")
''',
    'data/evaluate.py': '''
def evaluate(phased, truth, chrom):
    gt = lambda f: {l.split("\\t")[1]: l.rstrip("\\n").split("\\t")[9].split(":") for l in open(f) if not l.startswith("#")}
    a, b = gt(phased), gt(truth)
    k = [p for p in b if "|" in a[p][0]]
    x = [a[p][0] != b[p][0] for p in k]
    he, se = min(sum(x), len(x) - sum(x)), sum(u != v for u, v in zip(x, x[1:]))
    return {"switch_error_n_minus_one": {"errors": se, "percent": 100 * se / (len(k) - 1)}, "hamming_error": {"errors": he, "percent": 100 * he / len(k)},
            "other_metrics": {"phased_records": len(k), "n50_bp": {"value": int(k[-1]) - int(k[0])}}}
''',
}


class WholePipeline(unittest.TestCase):
    def test_phase_and_score_with_a_stand_in_for_qhap(self):
        try:
            import torch  # noqa: F401
        except ImportError:
            self.skipTest('needs torch')
        import gzip
        import warnings
        from haplotypes import qhap
        warnings.simplefilter('ignore', ResourceWarning)                      # the stand-in leaves its files open
        rng, n = np.random.default_rng(5), 200
        truth = np.where(rng.random(n) < 0.5, 1, 0)
        old = dict(os.environ), list(sys.path), qhap.CACHE
        with tempfile.TemporaryDirectory() as d:
            for name, text in STAND_IN.items():
                (Path(d) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(d) / name).write_text(text)
            head = '##fileformat=VCFv4.2\n#CHROM\tPOS\tID\tREF\tALT\tQUAL\tFILTER\tINFO\tFORMAT\tS\n'
            row = lambda i, gt: f'chr6\t{100 * (i + 1)}\t.\tA\tG\t.\t.\t.\tGT:PS\t{gt}\n'  # noqa: E731
            files = {'HiFi/MHC.input.vcf.gz': head + ''.join(row(i, '0/1:.') for i in range(n)),
                     'HG002_CHM13v2/MHC.phased_snps.vcf.gz': head + ''.join(row(i, '1|0:1' if truth[i] else '0|1:1') for i in range(n)), 'HiFi/MHC.fragments.txt.gz': ''}
            for _ in range(700):
                a, copy = int(rng.integers(0, n - 7)), int(rng.integers(0, 2))
                files['HiFi/MHC.fragments.txt.gz'] += f"{a} {''.join(str(int(x) ^ copy) for x in truth[a:a + 8])}\n"
            for name, text in files.items():
                (Path(d) / 'data' / name).parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(Path(d) / 'data' / name, 'wt') as f:
                    f.write(text)
            os.environ['QHAP_DIR'], qhap.CACHE = d, Path(d) / 'unpacked'
            try:
                g = qhap.snp_graph('MHC')
                self.assertEqual(g.n, n)
                s = phasing.phase(g, 80, lambda p: solve(p, CFG['schedule']['K']), CFG['bits'], CFG['clip'])
                e = qhap.errors(g, s)['after']
                self.assertEqual((e['hamming_errors'], e['switch_errors'], e['phased_snps']), (0, 0, n))
                s[120:] *= -1                                                                # one switch, 80 misphased SNPs
                e = qhap.errors(g, s)['after']
                self.assertEqual((e['hamming_errors'], e['switch_errors']), (80, 1))
            finally:
                os.environ.clear()
                os.environ.update(old[0])
                sys.path[:], qhap.CACHE = old[1], old[2]


if __name__ == '__main__':
    unittest.main()
