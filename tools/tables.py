#!/usr/bin/env python3
"""Regenerate Tables 2 and 3 of the paper and the values plotted in Figs. 15, 16, 18 and 19 from the data in data/,
printed as Markdown tables.

usage: python3 tools/tables.py [gset ablation precision comparison hardware scaling]   (default: all)

Each item is built by a function that returns (header, rows) with the numbers formatted as in the paper;
tests/test_tables.py compares them with the published values."""
import csv
import json
import math
import statistics as st
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stats import interval, restarts, sig3, tts  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'

CLOCK_MHZ = 250.0
INSTANCES = ['G6', 'G61', 'G18', 'G64', 'G11', 'G62']
METHODS = ['SFG', 'MFG', 'SFA', 'MFA', 'ASF', 'AMF', 'ASA', 'Neal', 'Tabu', 'RWA', 'RSA']
LABEL = {'RWA': 'RW', 'RSA': 'RS'}   # data keys of the two Snowball modes: roulette-wheel (RW) and random-scan (RS)


def _json(path):
    return json.loads((DATA / path).read_text())


def _jsonl(path):
    return [json.loads(line) for line in (DATA / path).read_text().splitlines() if line.strip()]


def _int(x):
    return f'{int(round(x)):,}'


# ---------------------------------------------------------------- Table 2: best signed cut on Gset (and Fig. 14: time)
def gset_summary():
    with open(DATA / 'gset' / 'summary.csv', newline='') as f:
        return {(r['instance'], r['method']): r for r in csv.DictReader(f)}


def gset_table():
    s = gset_summary()
    header = [''] + [LABEL.get(m, m) for m in METHODS]
    return header, [[g] + [s[g, m]['best'] for m in METHODS] for g in INSTANCES]


# ---------------------------------------------------------------- Fig. 15: ablation on K2000 (cycle-level model)
UPDATES = [('step', 'One'), ('all', 'All'), ('group', 'One per group')]
INERTIA = ['none', 'constant', 'history']


def ablation_table():
    v = _json('ablation/summary.json')['variants']
    rows = []
    for u, ulab in UPDATES:
        for j, i in enumerate(INERTIA):
            h, c = v[f'{u}_{i}']['holdout'], v[f'{u}_{i}']['selected']
            rows.append([ulab if j == 0 else '', i, f"{c['K']:,}", f"{h['p']:.3f}", sig3(h['ta_ms']), sig3(h['tts_ms']),
                         interval(*h['tts_ci_ms'])])
    return ['Flips per cycle', 'Inertia', 'K', 'P_a', 't_a [ms]', 'TTS [ms]', '95% CI'], rows


# ---------------------------------------------------------------- Fig. 16: coupling precision (cycle-level model)
PRECISION = [('sign', '±1 (V80)', 1), ('B1', '1', 2), ('B2', '2', 4), ('B3', '3', 6), ('B4', '4', 8), ('orig', '7 (8-bit)', 14)]


def precision_table():
    d = _json('precision/precision_summary.json')['inst']
    rows = []
    for key, lab, mem in PRECISION:
        r = d[key]
        lo, hi = r['tts_ci_ms']
        rows.append([lab, str(mem), f"{100 * r['mean_ratio']:.2f}", f"{r['p']:.3f}", sig3(r['tts_ms']),
                     f"{sig3(lo)}–{sig3(hi)}"])
    return ['Planes per sign', 'Memories', 'Mean cut [%]', 'P_a', 'TTS [ms]', '95% CI'], rows


# ---------------------------------------------------------------- Table 3: TTS(0.99) on K2000, Snowball on the V80
V80_RUNS = {'RW': 'v80/holdout/rw', 'RS': 'v80/holdout/rs'}
PUBLISHED = [   # values taken from the cited publications (Table 3): t_a [ms], P_a, TTS(0.99) [ms]
    ('Neal (CPU)', 4610, 0.38, 44413), ('Neal (CPU)', 5646, 0.77, 17693), ('CIM (optics)', 5, 0.02, 1139.74),
    ('SB (FPGA)', 0.5, 0.04, 56.14), ('STATICA (ASIC, simulator)', 0.13, 0.07, 8.23),
    ('STATICA (ASIC, simulator)', 0.48, 0.77, 1.5), ('ReAIM (ASIC, simulator)', 0.15, 0.47, 1.11),
    ('ReAIM (ASIC, simulator)', 0.23, 0.8, 0.68)]


def v80_mode(mode):
    """Held-out runs of one mode on the card: K, successes, mean device and end-to-end time per run, TTS(0.99), interval."""
    d = V80_RUNS[mode]
    s = _json(f'{d}/summary.json')
    runs = _jsonl(f'{d}/trials.jsonl')
    n, k = len(runs), sum(r['success'] for r in runs)
    t_a = st.mean(r['device_ms'] for r in runs)
    t, ci = tts(t_a, k, n)
    return dict(K=s['K'], M=s['mprop'], n=n, ok=k, p=k / n, ta=t_a, tts=t, ci=ci, R=restarts(k / n),
                e2e=st.mean(r['total_us'] for r in runs) / 1e3, exact=all(r['exact'] for r in runs))


def comparison_table():
    m = {x: v80_mode(x) for x in ('RW', 'RS')}
    rows = [[name, f'{ta:g}', f'{p:g}', f'{t:g}'] for name, ta, p, t in PUBLISHED]
    for x in ('RW', 'RS'):
        r = m[x]
        rows.append([f'Snowball {x} (V80)', f"{r['ta']:.2f} ({sig3(r['ta'])})", f"{r['p']:.2f} ({r['p']:.3f})",
                     f"{r['tts']:.2f} ({sig3(r['tts'])}, 95% CI {interval(*r['ci'])})"])
    return ['Ising machine', 't_a [ms]', 'P_a', 'TTS(0.99) [ms]'], rows


def speedups():
    """TTS(0.99) speedups of Snowball (Fig. 1 and Section 5.2.5), three significant digits."""
    m = {x: v80_mode(x)['tts'] for x in ('RW', 'RS')}
    ref = {'Neal': 17693, 'ReAIM': 0.68, 'STATICA': 1.5}
    return {f'{x} vs {r}': f'{float(f"{t / m[x]:.3g}"):,g}' for x in m for r, t in ref.items()}


# ---------------------------------------------------------------- Fig. 18: time, power and energy per mode on the V80
def hardware_table():
    m = {x: v80_mode(x) for x in ('RW', 'RS')}
    p = _json('v80/power/power_summary.json')
    idle = p['e_idle_mean_w']
    load = {'RW': p['rw_load'], 'RS': p['rs_load']}
    e_run = {x: load[x]['total_w_mean'] * load[x]['runs']['mean_total_us'] * 1e-3 for x in m}   # mJ, an upper bound
    col = lambda f: [f(x) for x in ('RW', 'RS')]
    rows = [
        ['Spins tested per group and cycle'] + ['16', str(m['RS']['M'])],
        ['Run length K [cycles]'] + col(lambda x: f"{m[x]['K']:,}"),
        ['Run time, device / end to end [ms]'] + col(lambda x: f"{sig3(m[x]['ta'])} / {sig3(m[x]['e2e'])}"),
        ['TTS(0.99), device / end to end [ms]'] + col(lambda x: f"{sig3(m[x]['tts'])} / {sig3(m[x]['e2e'] * m[x]['R'])}"),
        ['Board power, idle / running [W]'] + col(lambda x: f"{idle:.1f} / {load[x]['total_w_mean']:.1f}"),
        ['Energy per run [mJ]'] + col(lambda x: f"≤ {sig3(e_run[x])}"),
        ['Energy per solution, TTS(0.99) [mJ]'] + col(lambda x: f"≤ {sig3(e_run[x] * m[x]['R'])}"),
    ]
    return ['', 'RW', 'RS'], rows


# ---------------------------------------------------------------- Fig. 19: scaling with the number of spins
SCALE = [('K1000', 1000), ('WK2000_1', 2000), ('K4000', 4000), ('K8000', 8000)]


def scaling_table():
    area = {r['G']: r['util'] for r in _json('scaling/group_area.json')['rows']}
    nsc = _json('scaling/nscale_summary.json')['inst']
    rows = []
    for key, n in SCALE:
        d = nsc[key]
        h, g = d['holdout'], d['G']
        lo, hi = h['ci_cyc']
        rows.append([f'{n:,}', str(g), _int(area[g]['lut']), f"{g * area[g]['lut'] / 1e6:.2f}", f"{d['selected_K']:,}",
                     f"{h['p']:.3f}", _int(h['tts_cyc']), f'{_int(lo)}–{_int(hi)}', f"{h['flips_per_cycle']:.1f}"])
    return ['N', 'G', 'LUTs per group', 'Engine LUTs [M]', 'K', 'P_a', 'TTS(0.99) [cycles]', '95% CI', 'Flips per cycle'], rows


def scaling_facts():
    """Area model and field-latency results stated with Fig. 19 (Section 5.2.7)."""
    a = _json('scaling/group_area.json')
    lut, ff = a['fits']['lut'], a['fits']['ff']
    lat = _json('scaling/latency.json')['lat']
    cyc = {L: lat[L]['holdout']['tts_ms'] * CLOCK_MHZ * 1e3 for L in lat}
    slack = {r['G']: r['wns_ns'] for r in _json('scaling/timing_slack.json')['rows']}
    img_groups, img_total, dev_lut = 981272, 1029392, 2574208   # LUTs: 125 groups of the image, whole image, whole XCV80

    def n_max(m):   # largest N = 16 G with G (a + m b G) LUTs within what the rest of the image leaves on the device
        aa, bb, room = lut['a'], m * lut['b'], dev_lut - (img_total - img_groups)
        return 16 * (-aa + math.sqrt(aa * aa + 4 * bb * room)) / (2 * bb)

    return {
        'LUTs per group': f"{_int(lut['a'])} + {lut['b']:.1f} G (max residual {100 * lut['max_rel_residual']:.1f}%)",
        'registers per group': f"{_int(ff['a'])} + {ff['b']:.1f} G",
        'worst setup slack [ns]': {str(g): f'{s:.2f}' for g, s in sorted(slack.items())},
        'TTS(0.99) on K2000 by field latency L [cycles]': {f'L = {L}': _int(cyc[L]) for L in sorted(cyc, key=int)},
        'largest N on the V80 (±1 couplings, m = 1)': _int(round(n_max(1) / 100) * 100),
        'largest N on the V80 (4 planes per sign, m = 8)': _int(round(n_max(8) / 100) * 100),
    }


TABLES = {'gset': gset_table, 'ablation': ablation_table, 'precision': precision_table, 'comparison': comparison_table,
          'hardware': hardware_table, 'scaling': scaling_table}
TITLES = {
    'gset': 'Table 2. Best signed cut of 20 runs on Gset, all algorithms at 4,096 steps',
    'ablation': 'Fig. 15. Ablation on K2000 (roulette-wheel mode, cycle-level model, 1,024 held-out runs per row)',
    'precision': 'Fig. 16. Effect of coupling precision (cycle-level model, 8-bit Gaussian couplings)',
    'comparison': 'Table 3. TTS(0.99) on K2000 (published values and Snowball on the V80; in brackets: unrounded)',
    'hardware': 'Fig. 18. Snowball on the AMD Alveo V80 at 250 MHz: time, power and energy per mode',
    'scaling': 'Fig. 19. Scaling with the number of spins (area: one group out of context; time: cycle-level model)',
}


def markdown(header, rows):
    out = ['| ' + ' | '.join(header) + ' |', '|' + '|'.join('---' for _ in header) + '|']
    return '\n'.join(out + ['| ' + ' | '.join(r) + ' |' for r in rows])


def main(names):
    for name in names or TABLES:
        print(f'### {TITLES[name]}\n')
        print(markdown(*TABLES[name]()))
        if name == 'comparison':
            print('\nSpeedups of TTS(0.99):', json.dumps(speedups()))
        if name == 'scaling':
            print('\n' + json.dumps(scaling_facts(), indent=1, ensure_ascii=False))
        print()


if __name__ == '__main__':
    main(sys.argv[1:])
