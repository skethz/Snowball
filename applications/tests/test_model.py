"""The cycle-level model reproduces runs of the V80 card bit for bit (data/runs.json: 16 runs per problem, flips, energy and spins).
Random problems need no data; the four gene networks must be in applications/networks/ (genes/networks.py), else that test is skipped."""
import hashlib
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('needs numpy')

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(APP), str(APP / 'hw' / 'host')]
if not shutil.which('make'):
    raise unittest.SkipTest('needs make and a C++17 compiler')
subprocess.run(['make', '-s', '-C', str(APP / 'model')], check=True)

from common.card import Job, run  # noqa: E402
from common.ids import RunIds  # noqa: E402
from common.instance import pack_instance  # noqa: E402
from common.settings import settings  # noqa: E402

RUNS = json.loads((APP / 'data' / 'runs.json').read_text())


class ModelVersusCard(unittest.TestCase):
    def check(self, job, config, card):
        r = run([job], config)[job.name]
        self.assertEqual(r.ids.tolist(), list(range(card['first_id'], card['first_id'] + len(card['flips']))))
        self.assertEqual(r.flips.tolist(), card['flips'])
        self.assertEqual((2 * r.energy - r.spins.astype(np.int64) @ job.inst.hf).tolist(), card['H'])
        self.assertEqual([hashlib.sha256(np.packbits(s > 0).tobytes()).hexdigest()[:16] for s in r.spins], card['spins_sha256'])

    def test_random_problems(self):
        import measure
        for config, card in RUNS['random'].items():
            with self.subTest(config):
                j = measure.KS[config].index(1024)
                job = Job('random', measure.random_problem(config), {'K': 1024, **measure.SCHEDULE}, RunIds(1, 1, measure.ID0[config] + j), 16)
                self.check(job, config, card)

    def test_gene_networks(self):
        from genes.networks import DATA, NETS, load_signed, to_instance
        from genes.snowball import run_ids
        if not DATA.is_dir():
            self.skipTest('applications/networks/ is missing: see applications/README.md')
        s = settings('genes')
        for net, at in s['table5'].items():
            with self.subTest(net):
                inst = pack_instance(to_instance(load_signed(net)), at['copies'])
                job = Job(net, inst, {'K': at['K'], **s['schedules'][str(at['K'])]}, run_ids(NETS.index(net), at['copies']), 16)
                self.check(job, s['configuration'], RUNS['genes'][net])


if __name__ == '__main__':
    unittest.main()
