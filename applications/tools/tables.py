#!/usr/bin/env python3
"""Tables 4, 5 and 7 and the numbers in the text of Section 6 (Applications), from the data in applications/data/, as Markdown.
Table 6 (market graphs) is in the paper only: what was measured on graphs from licensed prices is not part of this repository.

usage: python3 applications/tools/tables.py [4 5 7 text]   (default: everything; standard library only)

Each table is built by a function that returns (header, rows) with the numbers formatted as in the paper; notes() and text() give the
numbers below the tables and in the text. tests/test_tables.py compares them with the published values. Measured values have three
significant digits; ratios are cut off, never rounded up."""
import json
import math
import statistics
import sys
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / 'data'
NETS = {'yeast': 'Yeast', 'ecoli': 'E. coli', 'egfr': 'EGFR', 'macrophage': 'Macrophage'}
CORES = 144                                                # processes of simulated annealing, one per core


def _json(name):
    return json.loads((DATA / f'{name}.json').read_text())


# ---------------------------------------------------------------- number formats
def fixed(x, places):
    return f'{Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):,f}'


def sig(x):
    """Three significant digits, whole numbers from 100 on."""
    if x == 0:
        return '0'
    for places in range(2 - math.floor(math.log10(abs(x))), -1, -1):
        s = fixed(x, places)
        if len(s.replace('.', '').replace(',', '').lstrip('0')) <= 3:
            return s
    return fixed(x, 0)


def down(x):
    """A ratio, cut off: whole from 10 on, two significant digits below."""
    places = 0 if x >= 10 else 0 - math.floor(math.log10(x)) + 1
    return f'{Decimal(repr(float(x))).quantize(Decimal(1).scaleb(-places), ROUND_DOWN):,f}'


def span(values, fmt=sig):
    lo, hi = fmt(min(values)), fmt(max(values))
    return lo if lo == hi else f'{lo}–{hi}'


def mean_count(x):
    return f'{x:.0f}' if float(x) == int(x) else fixed(x, 1)


# ---------------------------------------------------------------- TTS(0.99)
def r99(p):
    """Independent runs until one succeeds with probability 0.99."""
    return math.inf if p <= 0 else 1.0 if p >= 0.99 else math.log(0.01) / math.log1p(-p)


def tts(cell, clock='host_s', calibration=False):
    """Snowball: seconds to the wanted solution with probability 0.99, if wanted with the runs that calibrate the inertia."""
    return cell[clock] * (r99(cell['successes'] / cell['runs']) + calibration * cell['calibration_runs'])


def tts_sa(cells):
    """Simulated annealing on 144 cores, which anneal independently of each other: the best number of sweeps."""
    return min(c['seconds_per_run'] * max(1.0, r99(c['successes'] / c['runs']) / CORES) for c in cells)


# ---------------------------------------------------------------- Table 4
def table4():
    c = _json('hardware')['configurations']
    a, b = c['1536'], c['688']

    def row(label, f):
        return [label, f(a), f(b)]
    return ['', '1,536-spin configuration', '688-spin configuration'], [
        ['Used for', 'genes and stocks', 'DNA'],
        row('Groups G / bits of a local field', lambda x: f"{x['groups']} / {x['field_bits']}"),
        row('Spin selection', lambda x: x['spin_selection']),
        row('Clock [MHz] / cycles of a run', lambda x: f"{sig(x['clock_mhz'])} / K + {x['fixed_cycles']:.0f}"),
        row('LUTs', lambda x: f"{x['lut']:,} ({fixed(100 * x['lut'] / x['lut_available'], 1)}%)"),
        row('LUT RAM / registers / DSP blocks', lambda x: f"{x['lut_ram']:,} / {x['registers']:,} / {x['dsp']:,}"),
        row('Power, idle / running [W]', lambda x: f"{sig(x['idle_w'])} / {sig(x['running_w'])}"),
    ]


# ---------------------------------------------------------------- Table 5
def genes():
    """Per network the cell of Snowball with the smallest TTS(0.99) and the times of the three solvers in seconds."""
    out = {}
    for net, e in _json('genes')['networks'].items():
        best = min(e['snowball'], key=tts)
        out[net] = {**e, 'cell': best, 'highs': statistics.median(e['highs_s']), 'sa': tts_sa(e['sa_144_cores']), 'host': tts(best),
                    'device': tts(best, 'device_s')}
    return out


def table5():
    rows = []
    for net, e in genes().items():
        highs = 1000 * Decimal(sig(e['highs']).replace(',', ''))                      # the seconds with three digits, in ms
        rows.append([f"{NETS[net]} ({e['nodes']:,} nodes, L = {e['L']})", fixed(highs, 0), sig(1e3 * e['sa']), sig(1e3 * e['host']),
                     down(e['sa'] / e['host']) + '×'])
    return ['TTS(0.99) [ms]', 'HiGHS, one core (time to the proof)', 'SA, 144 cores', 'Snowball, FPGA', 'SA / Snowball'], rows


# ---------------------------------------------------------------- Table 7
def haplotypes():
    out = {}
    for region, e in _json('haplotypes')['regions'].items():
        s = e['snowball']
        mean = {k: statistics.mean(r[k] for r in s) for k in s[0]}
        tools = {'WhatsHap': (e['whatshap'], 'phasing_s'), 'HapCUT2': (e['hapcut2'], 'process_s'), 'QHap': (e['qhap_gpu'], 'solve_s')}
        out[region] = {'mean': mean, 'data': e, 'tools': {n: (t[k]['median'], t['hamming_errors']['mean'], t['switch_errors']['mean'])
                                                          for n, (t, k) in tools.items()}}
    return out


def table7():
    rows = []
    for region, e in haplotypes().items():
        m, t = e['mean'], e['tools']
        rows += [[f'{region}: time [s]', *(sig(x[0]) for x in t.values()), sig(m['host_s']), down(t['QHap'][0] / m['host_s']) + '×'],
                 [f'{region}: Hamming errors', *(mean_count(x[1]) for x in t.values()), mean_count(m['hamming_errors']), ''],
                 [f'{region}: switch errors', *(mean_count(x[2]) for x in t.values()), mean_count(m['switch_errors']), '']]
    return ['', 'WhatsHap, one core', 'HapCUT2, one core', 'QHap, GPU (GH200)', 'Snowball, FPGA', 'QHap / Snowball'], rows


# ---------------------------------------------------------------- notes and text
def text():
    """The other numbers of Section 6: below the tables, in the text and in the abstract."""
    g, h = genes(), haplotypes()
    chr22, mhc = h['chr22'], h['MHC']
    errors = sorted(r['hamming_errors'] for r in chr22['data']['snowball'])
    steps = {r: sum(e['data']['qhap_other_steps_s'].values()) + e['tools']['QHap'][0] for r, e in h.items()}
    gurobi = [t for x in g.values() for t in x['gurobi_published_s'].values()]
    return {
        'genes': {
            'networks on which Snowball reaches the frustration index': str(sum(x['cell']['successes'] > 0 for x in g.values())),
            'TTS(0.99) on the device [ms]': ', '.join(sig(1e3 * x['device']) for x in g.values()),
            'copies': ', '.join(str(x['cell']['copies']) for x in g.values()),
            'run length K': ', '.join(f"{x['cell']['K']:,}" for x in g.values()),
            'EGFR with the calibration runs [ms]': sig(1e3 * tts(g['egfr']['cell'], calibration=True)),
            'HiGHS, median time to the proof [s]': span([x['highs'] for x in g.values()]),
            'HiGHS, longest [s]': sig(max(t for x in g.values() for t in x['highs_s'])),
            'Gurobi, published [s]': f'{min(gurobi)}–{max(gurobi)}',
        },
        'haplotypes': {
            'SNPs': ', '.join(f"{e['data']['snps']:,}" for e in h.values()),
            'problems of one phasing': ', '.join(str(e['data']['windows'] + e['data']['orientation_problems']) for e in h.values()),
            'time on the device [s]': ', '.join(sig(e['mean']['device_s']) for e in h.values()),
            'chr22, Hamming errors of the repeats': ', '.join(map(str, errors)),
            'chr22, switch errors of the repeats': span([r['switch_errors'] for r in chr22['data']['snowball']], str),
            'chr22, misphased SNPs': f"{mean_count(chr22['mean']['hamming_errors'])} of {chr22['mean']['phased_snps']:,.0f} "
                                     f"({sig(100 * chr22['mean']['hamming_errors'] / chr22['mean']['phased_snps'])}%)",
            'MHC, misphased SNPs': mean_count(mhc['mean']['hamming_errors']),
            'chr22, windows with unrounded couplings': mean_count(chr22['data']['windows_unrounded']['hamming_errors']['mean']),
            'QHap, from the aligned reads to the phased variants [s]': ', '.join(sig(x) for x in steps.values()),
        },
    }


TABLES = {'4': table4, '5': table5, '7': table7}
TITLES = {
    '4': 'Table 4. The two configurations for the applications',
    '5': 'Table 5. Times on four gene regulatory networks',
    '7': 'Table 7. Comparison on haplotype phasing (time of the optimization step)',
}


def markdown(header, rows):
    out = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join('---' for _ in header) + '|']
    return '\n'.join(out + ['| ' + ' | '.join(r) + ' |' for r in rows])


def main(names):
    for name in names or [*TABLES, 'text']:
        if name == 'text':
            print('### Notes of the tables and text of Section 6\n\n' + json.dumps(text(), indent=1, ensure_ascii=False) + '\n')
        else:
            print(f'### {TITLES[name]}\n\n{markdown(*TABLES[name]())}\n')


if __name__ == '__main__':
    main(sys.argv[1:])
