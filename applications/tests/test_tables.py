"""Tables 4, 5 and 7 and the numbers in the text of Section 6, regenerated from applications/data/, equal the published ones; so do the numbers
of the abstract and of the applications section in the top-level README. Standard library only."""
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP / 'tools'))
import tables as T  # noqa: E402


class Tables(unittest.TestCase):
    maxDiff = None

    def test_table4_configurations(self):
        self.assertEqual([r[1:] for r in T.table4()[1]], [
            ['genes and stocks', 'DNA'],
            ['96 / 13', '43 / 18'],
            ['random-scan', 'roulette-wheel'],
            ['225 / K + 401', '200 / K + 342'],
            ['1,007,551 (39.1%)', '1,100,172 (42.7%)'],
            ['348,318 / 458,953 / 1,734', '466,590 / 309,095 / 886'],
            ['41.6 / 54.7', '41.2 / 47.3']])

    def test_table4_cycles(self):
        for c in T._json('hardware')['configurations'].values():
            for K, cycles in c['run_length_and_median_cycles']:
                self.assertEqual(cycles, K + c['fixed_cycles'])

    def test_table5_genes(self):
        self.assertEqual(T.table5()[1], [
            ['Yeast (690 nodes, L = 41)', '3,660', '4.00', '2.63', '1.5×'],
            ['E. coli (1,461 nodes, L = 371)', '45,700', '13.8', '5.26', '2.6×'],
            ['EGFR (329 nodes, L = 193)', '11,400', '1.25', '1.58', '0.79×'],
            ['Macrophage (678 nodes, L = 332)', '66,200', '6.86', '4.39', '1.5×']])

    def test_table7_haplotypes(self):
        self.assertEqual(T.table7()[1], [
            ['MHC: time [s]', '16.0', '29.8', '4.59', '1.19', '3.8×'],
            ['MHC: Hamming errors', '1', '0', '0', '0', ''],
            ['MHC: switch errors', '1', '0', '0', '0', ''],
            ['chr22: time [s]', '45.4', '25.2', '24.8', '3.79', '6.5×'],
            ['chr22: Hamming errors', '155', '151', '115', '160', ''],
            ['chr22: switch errors', '10', '8', '11', '15.2', '']])

    def test_table7_takes_the_setting_with_fewer_errors(self):
        for e in T._json('haplotypes')['regions'].values():
            for used, other in (('hapcut2', 'hapcut2_own_extraction'), ('whatshap', 'whatshap_with_reference')):
                for k in ('hamming_errors', 'switch_errors'):
                    self.assertLessEqual(e[used][k]['mean'], e[other][k]['mean'])

    def test_notes_and_text(self):
        self.assertEqual({k: list(v.values()) for k, v in T.text().items()}, {
            'genes': ['4', '1.98, 3.94, 0.691, 3.31', '2, 1, 4, 2', '32,768, 32,768, 8,192, 32,768', '2.97', '3.66–66.2', '3,408', '0.11–1.97'],
            'haplotypes': ['10,883, 29,394', '23, 73', '0.975, 3.09', '79, 79, 79, 127, 436', '14–17', '160 of 29,369 (0.545%)', '0', '115',
                           '26.4, 66.6']})

    def test_settings_of_the_paper(self):
        s = {a: json.loads((APP / 'settings' / f'{a}.json').read_text()) for a in ('genes', 'stocks', 'haplotypes')}
        for net, e in T.genes().items():
            self.assertEqual({k: e['cell'][k] for k in ('copies', 'K')}, s['genes']['table5'][net])
            self.assertEqual(sorted(c['K'] for c in e['sa_144_cores']), s['genes']['sa_sweeps'])
        self.assertEqual({v['K'] for v in s['stocks']['schedules'].values()}, {131072})
        for e in T._json('haplotypes')['regions'].values():
            self.assertEqual((len(e['snowball']), e['windows']), (s['haplotypes']['repeats'], -(-e['snps'] // s['haplotypes']['window'])))
            for r in e['snowball']:
                c = T._json('hardware')['configurations']['688']
                runs = (e['windows'] + e['orientation_problems']) * s['haplotypes']['runs']
                self.assertAlmostEqual(r['device_s'], runs * (s['haplotypes']['schedule']['K'] + c['fixed_cycles']) / c['clock_mhz'] / 1e6, places=9)


class Formats(unittest.TestCase):
    def test_rounding(self):
        self.assertEqual([T.sig(x) for x in (9.996, 0.6909, 45.65, 1224.6, 0)], ['10.0', '0.691', '45.7', '1,225', '0'])
        self.assertEqual([T.down(x) for x in (1.599, 0.799, 10.99, 438.9)], ['1.5', '0.79', '10', '438'])


class Readme(unittest.TestCase):
    """The abstract and the applications section of the top-level README state numbers of data/ and applications/data/."""
    @classmethod
    def setUpClass(cls):
        text = (APP.parent / 'README.md').read_text()
        cls.abstract = re.search(r'^> \*\*Abstract:\*\* .*$', text, re.M)[0]
        cls.section = re.search(r'<a name="applications"></a>.*?(?=^## )', text, re.M | re.S)[0]

    def test_abstract_k2000(self):
        """The numbers of the K2000 benchmark come from the tables of the rest of the repository (tools/tables.py, data/)."""
        sys.path.insert(0, str(APP.parent / 'tools'))
        spec = importlib.util.spec_from_file_location('paper_tables', APP.parent / 'tools' / 'tables.py')
        paper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(paper)
        self.assertIn('(0.0384,', next(r for r in paper.comparison_table()[1] if 'RW' in r[0])[-1])
        self.assertIn('**0.0384 ms**', self.abstract)
        self.assertIn(f"**{paper.speedups()['RW vs ReAIM']}×**", self.abstract)

    def test_abstract_applications(self):
        self.assertEqual(T.text()['genes']['networks on which Snowball reaches the frustration index'], '4')
        self.assertIn('four gene regulatory networks', self.abstract)
        self.assertIn('29 of 30 market graphs', self.abstract)                     # Table 6 of the paper, not in data/
        self.assertEqual(T.haplotypes()['MHC']['mean']['hamming_errors'], 0)
        self.assertIn('without error in the MHC region', self.abstract)
        m = T.haplotypes()['chr22']['mean']
        self.assertIn(f"{T.sig(100 * m['hamming_errors'] / m['phased_snps'])}% misphased SNPs on chromosome 22", self.abstract)

    def test_applications_section(self):
        g, h, errors = T.table5()[1], T.table7()[1], T.text()['haplotypes']['chr22, Hamming errors of the repeats'].split(', ')
        for number in (f'up to {max(r[4] for r in g)} faster',
                       f'{h[0][5]} (MHC) and {h[3][5]} (chr22)', f'{h[4][4]} instead of {h[4][3]} misphased', f'({errors[0]}–{errors[-1]})',
                       # Table 6 of the paper, not in data/
                       '3.50–185 ms against 1,225–3,345 ms', '29 of 30 graphs', 'nine of the ten largest', '1,415–1,452'):
            self.assertIn(number, self.section)


if __name__ == '__main__':
    unittest.main()
