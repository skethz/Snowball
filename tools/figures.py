#!/usr/bin/env python3
"""Regenerate Fig. 14 (CPU time per run on Gset) and Fig. 17 (time per run on the V80 versus the run length K) from data/.

usage: python3 tools/figures.py [OUT_DIR]   (default: results/)

Also prints the launch-time values stated with Fig. 17 in Section 5.2.6."""
import json
import statistics as st
import sys
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stats import sig3  # noqa: E402
from tables import DATA, INSTANCES, LABEL, METHODS, ROOT, gset_summary, v80_mode  # noqa: E402

plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 9, 'font.weight': 'bold', 'axes.labelweight': 'bold'})
COLORS = ['#d9d9d9', '#b0b0b0', '#525252', '#bcbddc', '#756bb1', '#a1d99b', '#fdd0a2', '#fd8d3c', '#c6dbef', '#4f8fd0', '#1f3fbf']


def runtime_figure(out):
    """Mean CPU time of one run per instance and algorithm (log scale). Snowball's bars include its schedule calibration
    divided by the 20 runs."""
    s = gset_summary()
    fig, ax = plt.subplots(figsize=(5.0, 1.75))
    w = 0.8 / len(METHODS)
    for j, (m, c) in enumerate(zip(METHODS, COLORS)):
        xs = [i - 0.4 + (j + 0.5) * w for i in range(len(INSTANCES))]
        ax.bar(xs, [float(s[g, m]['time_s']) * 1e3 for g in INSTANCES], width=w, color=c, label=LABEL.get(m, m),
               edgecolor='none')
    for i in range(1, len(INSTANCES)):
        ax.axvline(i - 0.5, color='0.6', ls='--', lw=0.5)
    ax.set_xticks(range(len(INSTANCES)))
    ax.set_xticklabels(INSTANCES)
    ax.set_xlim(-0.5, len(INSTANCES) - 0.5)
    ax.set_yscale('log')
    ax.set_ylabel('Time per run [ms]')
    ax.grid(axis='y', which='major', color='0.88', lw=0.5)
    ax.set_axisbelow(True)
    fig.tight_layout(pad=0.2, rect=(0, 0, 1, 0.86))
    fig.legend(*ax.get_legend_handles_labels(), ncol=11, fontsize=7.6, frameon=False, loc='lower left', mode='expand',
               bbox_to_anchor=(0.0, 0.87, 1.0, 0.1), bbox_transform=fig.transFigure, handlelength=0.9, handletextpad=0.25,
               columnspacing=0.3, borderaxespad=0.0, borderpad=0.0)
    fig.savefig(out / 'gset_runtime.pdf')
    plt.close(fig)
    return {g: {LABEL.get(m, m): round(float(s[g, m]['time_s']) * 1e3, 2) for m in METHODS} for g in INSTANCES}


def launch_runs():
    recs = [json.loads(line) for line in (DATA / 'v80' / 'timing' / 'timing.jsonl').read_text().splitlines() if line.strip()]
    graph = next(r for r in recs if r['phase'] == 'graph')
    runs = [r for r in recs if r['phase'] == 'run' and not r['verify']]   # fast path; the verify launches also read the spins
    return graph, runs


def launch_figure(out):
    """Device time (cycle counter) and end-to-end time of one run versus K, roulette-wheel mode, 64 runs per K."""
    graph, runs = launch_runs()
    ks = sorted({r['K'] for r in runs})
    by = {k: [r for r in runs if r['K'] == k] for k in ks}
    dev = [st.mean(r['device_us'] for r in by[k]) / 1e3 for k in ks]
    e2e = [st.mean(r['total_us'] for r in by[k]) / 1e3 for k in ks]
    fig, ax = plt.subplots(figsize=(5.0, 1.75))
    ax.plot(ks, e2e, '-s', color='black', ms=4, lw=1.4, label='End-to-end (host, per run)')
    ax.plot(ks, dev, '--o', color='black', ms=4, lw=1.4, mfc='white', label='Device (cycle counter)')
    for k, name in ((7000, 'RW'), (10000, 'RS')):   # run lengths of Table 3
        ax.axvline(k, color='black', ls=':', lw=0.9)
        ax.text(k * 1.04, 0.04, name, fontsize=7.5, va='bottom', ha='left', transform=ax.get_xaxis_transform())
    ax.set_xscale('log')
    ax.set_yscale('log')
    ax.set_xlabel('Run length K [cycles]')
    ax.set_ylabel('Time [ms]')
    ax.set_ylim(min(dev) / 1.6, max(e2e) * 6)
    ax.legend(fontsize=7.5, frameon=True, loc='upper left', ncol=2)
    ax.grid(which='both', color='0.88', lw=0.5)
    fig.tight_layout(pad=0.2)
    fig.savefig(out / 'launch_time.pdf')
    plt.close(fig)

    ovh = [r['cycles'] - r['K'] for r in runs]
    host = [st.mean(r['total_us'] - r['device_us'] for r in by[k]) / 1e3 for k in ks]
    rw = by[7000]
    return {
        'points': [{'K': k, 'device_ms': round(d, 5), 'end_to_end_ms': round(e, 5)} for k, d, e in zip(ks, dev, e2e)],
        'overhead cycles (min, max, mean, share at min)': [min(ovh), max(ovh), round(st.mean(ovh)),
                                                           f'{round(100 * ovh.count(min(ovh)) / len(ovh))}%'],
        'host time per run [ms]': f'{sig3(min(host))}–{sig3(max(host))}',
        'at K = 7,000: write ID / start and poll / read summary [ms]': [
            sig3(st.mean(r['write_us'] for r in rw) / 1e3), sig3(st.mean(r['run_us'] - r['device_us'] for r in rw) / 1e3),
            sig3(st.mean(r['read_us'] for r in rw) / 1e3)],
        'graph load [MB, ms]': [round(graph['beats'] * 64 / 1e6, 1), sig3(graph['total_us'] / 1e3)],
        'TTS(0.99) with end-to-end run times [ms]': {x: sig3(v80_mode(x)['e2e'] * v80_mode(x)['R']) for x in ('RW', 'RS')},
    }


if __name__ == '__main__':
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / 'results'
    out.mkdir(parents=True, exist_ok=True)
    print('Fig. 14, mean CPU time per run [ms]:', json.dumps(runtime_figure(out), indent=1))
    print('Fig. 17 and Section 5.2.6:', json.dumps(launch_figure(out), indent=1, ensure_ascii=False))
    print(f'figures written to {out}')
