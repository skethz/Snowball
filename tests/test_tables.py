"""The tables, figures and stated values regenerated from data/ equal the published ones (arXiv:2601.21058v3)."""
import statistics as st
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'tools'))
import tables as T  # noqa: E402
from stats import clopper_pearson  # noqa: E402


class Stats(unittest.TestCase):
    def test_clopper_pearson(self):
        lo, hi = clopper_pearson(5, 32)
        self.assertAlmostEqual(lo, 0.0528, delta=5e-4)
        self.assertAlmostEqual(hi, 0.3279, delta=5e-4)
        self.assertEqual(clopper_pearson(0, 10)[0], 0.0)
        self.assertEqual(clopper_pearson(10, 10)[1], 1.0)


class Tables(unittest.TestCase):
    def test_gset(self):
        rows = T.gset_table()[1]
        self.assertEqual(rows, [
            ['G6', '2142', '2162', '2116', '2176', '2130', '2175', '1906', '2178', '2172', '2175', '2176'],
            ['G61', '2512', '4397', '4773', '5554', '4741', '5535', '4311', '5768', '5220', '5698', '5715'],
            ['G18', '902', '941', '935', '972', '934', '975', '671', '988', '934', '984', '986'],
            ['G64', '4773', '7850', '4955', '6745', '4832', '6826', '3380', '8672', '8047', '8604', '8604'],
            ['G11', '160', '168', '556', '562', '552', '562', '550', '564', '556', '560', '558'],
            ['G62', '632', '832', '4220', '4712', '4234', '4712', '4636', '4832', '4474', '4784', '4786']])

    def test_gset_text(self):
        """Section 5.2.1: Neal's time relative to Snowball's model, calibration share of Snowball's bars, Tabu setup share."""
        s = T.gset_summary()
        t = lambda g, m: float(s[g, m]['time_s'])
        ratio = [t(g, 'Neal') / min(t(g, 'RWA'), t(g, 'RSA')) for g in T.INSTANCES]
        cal = [float(s[g, m]['calib_s']) / int(s[g, m]['n']) / t(g, m) for g in T.INSTANCES for m in ('RWA', 'RSA')]
        tabu = [float(s[g, 'Tabu']['setup_s']) / t(g, 'Tabu') for g in T.INSTANCES]
        self.assertEqual(f'{min(ratio):.1f}–{max(ratio):.1f}', '2.4–6.2')
        self.assertEqual(f'{100 * min(cal):.0f}–{100 * max(cal):.0f}', '49–51')
        self.assertEqual(f'{100 * min(tabu):.0f}–{100 * max(tabu):.0f}', '54–89')

    def test_ablation(self):
        rows = [r[2:] for r in T.ablation_table()[1]]
        self.assertEqual(rows, [
            ['560,000', '0.873', '2.24', '5.00', '4.62–5.42'],
            ['784,000', '0.974', '3.14', '3.97', '3.57–4.42'],
            ['400,000', '0.893', '1.60', '3.31', '3.05–3.59'],
            ['7,500', '0.698', '0.0317', '0.122', '0.113–0.132'],
            ['7,500', '0.925', '0.0317', '0.0565', '0.0519–0.0616'],
            ['5,400', '0.909', '0.0233', '0.0448', '0.0413–0.0487'],
            ['19,600', '0.806', '0.0801', '0.225', '0.209–0.244'],
            ['14,000', '0.941', '0.0577', '0.0937', '0.0858–0.103'],
            ['7,000', '0.980', '0.0297', '0.0348', '0.0310–0.0391']])

    def test_precision(self):
        rows = [r[1:] for r in T.precision_table()[1]]
        self.assertEqual(rows, [
            ['1', '78.09', '0.000', '∞', '38.0–∞'],
            ['2', '89.07', '0.000', '∞', '38.0–∞'],
            ['4', '96.95', '0.000', '∞', '38.0–∞'],
            ['6', '98.80', '0.271', '0.432', '0.384–0.489'],
            ['8', '99.37', '0.875', '0.0659', '0.0609–0.0714'],
            ['14', '99.44', '0.915', '0.0556', '0.0511–0.0605']])

    def test_comparison_table(self):
        rw, rs = T.v80_mode('RW'), T.v80_mode('RS')
        self.assertEqual((rw['K'], rw['n'], rw['ok']), (7000, 1024, 995))
        self.assertEqual((rs['K'], rs['M'], rs['n'], rs['ok']), (10000, 8, 1024, 1001))
        self.assertTrue(rw['exact'] and rs['exact'])   # every run agreed bit for bit with the software model
        self.assertEqual(T.comparison_table()[1][-2:], [
            ['Snowball RW (V80)', '0.03 (0.0297)', '0.97 (0.972)', '0.04 (0.0384, 95% CI 0.0346–0.0427)'],
            ['Snowball RS (V80)', '0.04 (0.0417)', '0.98 (0.978)', '0.05 (0.0506, 95% CI 0.0453–0.0566)']])
        self.assertEqual(T.speedups(), {'RW vs Neal': '460,000', 'RW vs ReAIM': '17.7', 'RW vs STATICA': '39',
                                        'RS vs Neal': '349,000', 'RS vs ReAIM': '13.4', 'RS vs STATICA': '29.6'})

    def test_hardware_table(self):
        self.assertEqual([r[1:] for r in T.hardware_table()[1]], [
            ['16', '8'], ['7,000', '10,000'], ['0.0297 / 0.0418', '0.0417 / 0.0545'], ['0.0384 / 0.0540', '0.0506 / 0.0661'],
            ['43.3 / 58.8', '43.3 / 58.4'], ['≤ 3.78', '≤ 4.75'], ['≤ 4.88', '≤ 5.77']])

    def test_scaling(self):
        self.assertEqual(T.scaling_table()[1], [
            ['1,000', '63', '5,475', '0.34', '3,500', '0.661', '16,749', '15,471–18,169', '21.5'],
            ['2,000', '125', '7,807', '0.98', '7,000', '0.972', '9,607', '8,645–10,673', '42.8'],
            ['4,000', '250', '12,675', '3.17', '3,500', '0.980', '4,605', '4,096–5,169', '82.7'],
            ['8,000', '500', '22,484', '11.24', '3,500', '0.966', '5,368', '4,855–5,937', '166.0']])
        f = T.scaling_facts()
        self.assertEqual(f['LUTs per group'], '3,043 + 38.8 G (max residual 2.6%)')
        self.assertEqual(f['registers per group'], '2,615 + 10.3 G')
        self.assertEqual(f['worst setup slack [ns]']['500'], '0.09')
        self.assertTrue(all(float(s) > 0 for s in f['worst setup slack [ns]'].values()))
        self.assertEqual(f['TTS(0.99) on K2000 by field latency L [cycles]'],
                         {'L = 4': '8,700', 'L = 8': '18,652', 'L = 16': '48,285'})
        self.assertEqual(f['largest N on the V80 (±1 couplings, m = 1)'], '3,500')
        self.assertEqual(f['largest N on the V80 (4 planes per sign, m = 8)'], '1,400')


class Figures(unittest.TestCase):
    def test_launch_values(self):
        import figures as F
        graph, runs = F.launch_runs()
        ks = sorted({r['K'] for r in runs})
        self.assertEqual(len(ks), len(runs) // 64)
        self.assertTrue(7000 in ks and 10000 in ks)
        ovh = [r['cycles'] - r['K'] for r in runs]
        self.assertEqual((min(ovh), max(ovh), round(st.mean(ovh))), (434, 560, 438))
        self.assertEqual(round(100 * ovh.count(434) / len(ovh)), 71)
        self.assertEqual(round(graph['beats'] * 64 / 1e6, 1), 4.1)

    def test_figures_render(self):
        import tempfile
        import figures as F
        with tempfile.TemporaryDirectory() as d:
            F.runtime_figure(Path(d))
            v = F.launch_figure(Path(d))
            self.assertTrue((Path(d) / 'gset_runtime.pdf').stat().st_size > 0)
            self.assertTrue((Path(d) / 'launch_time.pdf').stat().st_size > 0)
        self.assertEqual(v['host time per run [ms]'], '0.0120–0.0139')
        self.assertEqual(v['at K = 7,000: write ID / start and poll / read summary [ms]'], ['0.00166', '0.00690', '0.00359'])
        self.assertEqual(v['graph load [MB, ms]'], [4.1, '926'])
        self.assertEqual(v['TTS(0.99) with end-to-end run times [ms]'], {'RW': '0.0540', 'RS': '0.0661'})
