"""The Ising forms of the three applications against brute force on small made-up problems, Snowball's model on the same problems, and the
helpers around them (several copies in one run, repair, heuristic, KaMIS's log, run IDs, problem files)."""
import itertools
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
except ImportError:
    raise unittest.SkipTest('needs numpy')

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
if not shutil.which('make'):
    raise unittest.SkipTest('needs make and a C++17 compiler')
for d in ('model', 'stocks/native'):
    subprocess.run(['make', '-s', '-C', str(APP / d)], check=True)

from common import card  # noqa: E402
from common.ids import RunIds  # noqa: E402
from common.instance import copy_energies, energy, pack_instance  # noqa: E402
from common.settings import settings  # noqa: E402
from common.stats import tts99  # noqa: E402
from genes.networks import SignedGraph, reshuffle, to_instance as genes_instance, violated  # noqa: E402
from stocks import graph, heuristic, kamis  # noqa: E402


def all_spins(n):
    return np.array(list(itertools.product((-1, 1), repeat=n)), dtype=np.int8)


def random_graph(n, p, seed):
    u = np.triu(np.random.default_rng(seed).random((n, n)) < p, 1)
    return u | u.T


def signed_graph(n, p, seed):
    edges = np.argwhere(np.triu(random_graph(n, p, seed))).astype(np.int32)
    return SignedGraph('small', n, edges, np.random.default_rng(seed + 100).choice([-1, 1], len(edges)).astype(np.int8))


def largest_sets(adj):
    """(size of the largest independent set, all independent sets of that size as bool rows)."""
    b = all_spins(len(adj)) > 0
    ok = b[[graph.is_independent(adj, x) for x in b]]
    return int(ok.sum(1).max()), ok[ok.sum(1) == ok.sum(1).max()]


def snowball(inst, schedule, config='1536', runs=32, K=2048):
    return card.run([card.Job('x', inst, {**schedule, 'K': K}, RunIds(1, 1, 5), runs)], config)['x']


class Genes(unittest.TestCase):
    def test_energy_counts_violated_edges(self):
        for seed in range(4):
            g = signed_graph(10, 0.4, seed)
            inst, s = genes_instance(g), all_spins(10)
            count = (len(g.edges) + energy(inst, s)) // 2
            self.assertEqual(count.tolist(), [violated(g, x) for x in s])

    def test_frustrated_triangle(self):
        """Two activating edges and one inhibiting edge: one of the three is always violated."""
        g = SignedGraph('triangle', 3, np.array([[0, 1], [1, 2], [0, 2]], dtype=np.int32), np.array([1, 1, -1], dtype=np.int8))
        self.assertEqual(min(violated(g, s) for s in all_spins(3)), 1)

    def test_snowball_finds_the_frustration_index_in_every_copy_set(self):
        g, s = signed_graph(14, 0.4, 7), settings('genes')
        inst = genes_instance(g)
        L = min(violated(g, x) for x in all_spins(14))
        packed = pack_instance(inst, 3)
        for problem, copies in ((inst, 1), (packed, 3)):
            r = snowball(problem, s['schedules']['32768'])
            e = copy_energies(inst, r.spins, copies)
            self.assertTrue((e.sum(1) == r.energy).all())
            self.assertEqual(int((len(g.edges) + e.min()) // 2), L)

    def test_shuffled_signs_keep_the_edges(self):
        g = signed_graph(12, 0.5, 3)
        h = reshuffle(g, 1)
        self.assertTrue((g.edges == h.edges).all() and sorted(g.sign) == sorted(h.sign) and (g.sign != h.sign).any())

    def test_highs(self):
        try:
            import highspy  # noqa: F401
        except ImportError:
            self.skipTest('needs highspy')
        from genes.highs import exact_frustration
        from stocks.highs import exact_mis
        g, adj = signed_graph(14, 0.4, 7), random_graph(14, 0.3, 5)
        self.assertEqual(exact_frustration(g, 60)[0], min(violated(g, x) for x in all_spins(14)))
        self.assertEqual(exact_mis(adj, 60)[0], largest_sets(adj)[0])


class Stocks(unittest.TestCase):
    def test_ground_states_are_the_largest_sets(self):
        for seed in range(4):
            adj, s = random_graph(12, 0.35, seed), all_spins(12)
            e = energy(graph.to_instance(adj), s)
            size, sets = largest_sets(adj)
            self.assertEqual(sorted(map(tuple, s[e == e.min()] > 0)), sorted(map(tuple, sets)))
            b = s > 0
            edges = np.array([adj[np.ix_(x, x)].sum() // 2 for x in b])
            self.assertTrue((e - e[~b.any(1)] == 4 * edges - 2 * b.sum(1)).all())            # 2 down per stock, 4 up per edge inside

    def test_snowball_heuristic_and_repair(self):
        for seed in range(3):
            adj = random_graph(16, 0.3, seed)
            size = largest_sets(adj)[0]
            r = snowball(graph.to_instance(adj), settings('stocks')['schedules']['100'])
            sets = [graph.repair(adj, s > 0)[0] for s in r.spins]
            self.assertTrue(all(graph.is_independent(adj, b) for b in sets))
            self.assertEqual(max(int(b.sum()) for b in sets), size)
            b, seconds = heuristic.heuristic(adj)
            self.assertTrue(graph.is_independent(adj, b) and b.sum() <= size and seconds['time_s'] > 0)

    def test_reductions_keep_the_size(self):
        for seed in range(6):
            adj = random_graph(15, 0.15 + 0.05 * seed, seed)
            rest, taken, sub = heuristic.reduce_graph(adj)
            self.assertEqual(len(taken) + (largest_sets(sub)[0] if len(rest) else 0), largest_sets(adj)[0])

    def test_repair(self):
        rng = np.random.default_rng(2)
        for seed in range(6):
            adj = random_graph(40, 0.2, seed)
            b = rng.random(40) < 0.5
            mine, dropped = graph.repair(adj, b)
            native = b.astype(np.uint8)
            self.assertEqual(heuristic.lib().mis_repair(40, heuristic._bytes(adj).ctypes.data, native.ctypes.data), dropped)
            self.assertTrue((native.astype(bool) == mine).all() and graph.is_independent(adj, mine))
            self.assertTrue(all(mine[i] or (adj[i] & mine).any() for i in range(40)))                          # maximal

    def test_market_graph(self):
        rng = np.random.default_rng(0)
        common, noise = rng.normal(size=(500, 1)), rng.normal(size=(500, 6))
        x = np.hstack([common + 0.5 * noise[:, :3], noise[:, 3:5], np.zeros((500, 1))])                        # 3 move together, 2 alone, 1 constant
        adj = graph.market_graph(x, 0.25)
        self.assertEqual(np.argwhere(np.triu(adj)).tolist(), [[0, 1], [0, 2], [1, 2]])
        with tempfile.TemporaryDirectory() as d:
            graph.write_metis(adj, f'{d}/top100_2020.graph')
            self.assertTrue((graph.read_metis(f'{d}/top100_2020.graph') == adj).all())
            self.assertEqual(graph.kind(f'{d}/top100_2020.graph'), (100, 2020))

    def test_returns_file(self):
        try:
            import pandas  # noqa: F401
        except ImportError:
            self.skipTest('needs pandas')
        rng, days = np.random.default_rng(1), np.arange('2017-12-20', '2021-01-11', dtype='datetime64[D]')
        ret = rng.normal(0, 0.01, (len(days), 4))
        with tempfile.TemporaryDirectory() as d:
            with open(f'{d}/r.csv', 'w') as f:
                f.write('id,date,ret,mktcap\n')
                for i, day in enumerate(days):
                    for k, name in enumerate('abcd'):
                        if not (name == 'b' and str(day) == '2019-05-05'):                                     # b misses a day
                            f.write(f'{name},{day},{ret[i, k]},{[10, 40, 30, 20][k] if str(day) == "2020-12-30" else ""}\n')
            x = graph.load_returns(f'{d}/r.csv', 1500, '2020-12-31')
        inside = (days > np.datetime64('2017-12-31')) & (days <= np.datetime64('2020-12-31'))
        self.assertTrue(np.allclose(x, np.log1p(ret[inside][:, [2, 3, 0]])))                                   # c, d, a by market capitalization

    def test_kamis_log(self):
        self.assertEqual(kamis.parse_line('3\t\tILS improvement\t\t130\t133\t1.25\n'), (133, 1.25))
        self.assertEqual(kamis.parse_line('Size:\t\t132\t[0.5]\n'), (132, 0.5))
        self.assertIsNone(kamis.parse_line('IO time: \t\t0.03\n'))
        self.assertEqual(kamis.first_reach([[130, 1.0, 0.9], [133, 2.0, 1.9], [133, 3.0, 2.9]], 133), [2.0, 1.9])
        self.assertAlmostEqual(kamis.tts([1.0] * 5 + [None] * 5), tts99(0.5, 1.0))


class Common(unittest.TestCase):
    def test_run_ids_of_the_paper_differ(self):
        from genes.snowball import run_ids as genes_ids
        from stocks.snowball import run_ids as stocks_ids
        base = [genes_ids(i, c).take(1)[0] for i in range(4) for c in (1, 2)]
        with tempfile.TemporaryDirectory() as d:
            for y in range(2016, 2026):
                for s in (100, 500, 1500):
                    p = Path(d) / f'top{s}_{y}.graph'
                    p.write_text('1 0\n\n')
                    base.append(stocks_ids(p).take(1)[0])
        self.assertEqual(len(set(base)), 38)
        self.assertGreaterEqual(int(np.diff(np.sort(base)).min()), 1 << 31)

    def test_problem_file_and_limits(self):
        rng = np.random.default_rng(4)
        w = np.triu(rng.integers(-63, 64, (50, 50)), 1).astype(np.int16)
        inst = card.Instance('p', w + w.T, np.zeros(50, dtype=np.int32))
        h = settings('haplotypes')
        job = card.Job('p', inst, h['schedule'], RunIds(3, 1, 1), 5)
        p, ids = card.problem_params(job, '688')
        with tempfile.TemporaryDirectory() as d:
            card.write_problem(f'{d}/p.prob', inst, p, ids, '688')
            back, back_ids = card.read_problem(f'{d}/p.prob')
        self.assertTrue((back.w == inst.w).all() and (back.hf == inst.hf).all() and (back_ids == ids).all())
        with self.assertRaises(ValueError):                                        # couplings of +-63 do not fit the 1,536-spin configuration
            card.check(inst, p, ids, '1536')


if __name__ == '__main__':
    unittest.main()
