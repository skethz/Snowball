"""The cycle-level model reproduces held-out runs of the V80 card (Table VI) bit for bit: same signed cut and flip count per run
ID. Needs a C++17 compiler and instances/WK2000_1.rud (python3 instances/fetch.py WK2000_1); skipped otherwise."""
import csv
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GRAPH = ROOT / 'instances' / 'WK2000_1.rud'
SCHED = ROOT / 'data' / 'v80' / 'sched'
RUNS = 16
MODES = {   # options of the two held-out configurations (data/v80/holdout/selection.json)
    'rw': ['-sched', SCHED / 'p_K7000_l3.2_T28.txt', '-K', '7000'],
    'rs': ['-sched', SCHED / 'r_m8s1_K10000_T35_q5_l2.4_ed12.txt', '-K', '10000', '-rs', '-m', '8', '-pv', '1'],
}


@unittest.skipUnless(GRAPH.exists() and shutil.which('make'), 'needs instances/WK2000_1.rud and make')
class ModelVersusCard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        subprocess.run(['make', '-s', '-C', str(ROOT / 'model'), 'snowball_model'], check=True)

    def check(self, mode):
        card = {r['id']: r for r in map(json.loads, (ROOT / 'data' / 'v80' / 'holdout' / mode / 'trials.jsonl').open())}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / 'runs.csv'
            subprocess.run([str(ROOT / 'model' / 'snowball_model'), '-g', str(GRAPH), *map(str, MODES[mode]), '-ed', '12',
                            '-L', '4', '-Lf', '5', '-n', str(RUNS), '-id', '940000', '-csv', str(out), '-tag', mode],
                           check=True, stdout=subprocess.DEVNULL)
            rows = list(csv.reader(out.open()))
        self.assertEqual(len(rows), RUNS)
        for _, rid, cut, flips in rows:
            self.assertEqual((int(cut), int(flips)), (card[int(rid)]['cut'], card[int(rid)]['flips']), f'{mode} run {rid}')

    def test_roulette_wheel(self):
        self.check('rw')

    def test_random_scan(self):
        self.check('rs')


if __name__ == '__main__':
    unittest.main()
