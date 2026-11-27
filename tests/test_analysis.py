"""The analysis scripts regenerate the stored summaries in data/ byte for byte from the raw data stored next to them."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
EXP = ROOT / 'experiments'


def run(*args, cwd=None):
    subprocess.run([sys.executable, *map(str, args)], cwd=cwd, check=True, stdout=subprocess.DEVNULL)


class Summaries(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def same(self, a, b):
        self.assertEqual(Path(a).read_bytes(), Path(b).read_bytes(), f'{a} differs from {b}')

    def test_table3_summary(self):
        for f in ('trials.csv', 'calib.csv', 'tabu_setup.csv'):
            shutil.copy(DATA / 'table3' / f, self.tmp)
        run(EXP / 'table3_gset' / 'summarize.py', self.tmp)
        self.same(self.tmp / 'summary.csv', DATA / 'table3' / 'summary.csv')

    def test_table4_merge(self):
        runs = ['runs/group_all/summary.json', 'runs/step_history/summary.json', 'runs/step_none_constant/summary.json']
        run(EXP / 'table4_ablation' / 'merge_ablation.py', '-o', self.tmp / 'summary.json', *runs, cwd=DATA / 'table4')
        self.same(self.tmp / 'summary.json', DATA / 'table4' / 'summary.json')

    def test_table5_precision(self):
        run(EXP / 'table5_precision' / 'analyze_precision.py', '0.01', DATA / 'table5', '-o', self.tmp / 'p.json')
        self.same(self.tmp / 'p.json', DATA / 'table5' / 'precision_summary.json')

    def test_table8_area_and_slack(self):
        shutil.copytree(DATA / 'table8' / 'ooc', self.tmp / 'ooc')
        run(EXP / 'table8_scaling' / 'parse_util.py', self.tmp / 'ooc')
        run(EXP / 'table8_scaling' / 'parse_timing.py', self.tmp / 'ooc')
        self.same(self.tmp / 'ooc' / 'group_area.json', DATA / 'table8' / 'group_area.json')
        self.same(self.tmp / 'ooc' / 'timing_slack.json', DATA / 'table8' / 'timing_slack.json')

    def test_table7_power(self):
        run(EXP / 'v80' / 'analyze_power.py', DATA / 'v80' / 'power', '--out', self.tmp / 'power.json')
        self.same(self.tmp / 'power.json', DATA / 'v80' / 'power' / 'power_summary.json')

    def test_table6_holdout_summaries(self):
        """Successes and mean device time of the held-out runs equal the summaries written by the host program."""
        import json
        import statistics as st
        for mode in ('rw', 'rs'):
            d = DATA / 'v80' / 'holdout' / mode
            s = json.loads((d / 'summary.json').read_text())
            t = [json.loads(line) for line in (d / 'trials.jsonl').read_text().splitlines() if line.strip()]
            self.assertEqual((len(t), sum(r['success'] for r in t)), (s['trials'], s['successes']))
            self.assertAlmostEqual(st.mean(r['device_ms'] for r in t), s['mean_device_ms'], places=6)
            self.assertEqual(s['mismatches'], 0)


if __name__ == '__main__':
    unittest.main()
