#!/usr/bin/env python3
"""Board power of the image from a power session (run_power.sh): one `ami_tool sensors` reading per file in
samples/<phase>/<start time>.json (table text: ami_tool ignores -f json without -o), either as a directory or bundled in
samples.tar.gz; phase times in phases.jsonl, run counts and times of the load phases in runs_summary.jsonl. Total_Power is the
board input power (12 V PCIe + 2 x 12 V AUX + 3.3 V PCIe).
Load phases: only readings started between 3 s after the host program started (graph load, parameters) and 3 s before it ended
(the program writes its output file after the last run) are used. Writes power_summary.json and prints it.
usage: analyze_power.py [POWER_DIR] [--out FILE]   (default POWER_DIR: data/v80/power; default FILE: POWER_DIR/power_summary.json)"""
import json
import re
import statistics as st
import sys
import tarfile
from pathlib import Path, PurePosixPath

args = sys.argv[1:]
out_path = None
if '--out' in args:
    i = args.index('--out'); out_path = Path(args[i + 1]); del args[i:i + 2]
here = Path(args[0]) if args else Path(__file__).resolve().parent.parent.parent / 'data' / 'v80' / 'power'
out_path = out_path or here / 'power_summary.json'
ph = {}
for l in (here / 'phases.jsonl').read_text().splitlines():
    r = json.loads(l); ph.setdefault(r['phase'], {}).update({k: v for k, v in r.items() if k != 'phase'})
runs = {}
if (here / 'runs_summary.jsonl').exists():
    for l in (here / 'runs_summary.jsonl').read_text().splitlines():
        r = json.loads(l); runs[r['phase']] = r

# sample files per phase: {phase: [(file name, text), ...]} sorted by file name
samples = {}
if (here / 'samples').is_dir():
    for d in (here / 'samples').iterdir():
        if d.is_dir():
            samples[d.name] = [(f.name, f.read_text()) for f in sorted(d.iterdir())]
else:
    with tarfile.open(here / 'samples.tar.gz') as tf:
        for m in tf.getmembers():
            p = PurePosixPath(m.name)
            if m.isfile() and len(p.parts) == 3 and p.parts[0] == 'samples':
                samples.setdefault(p.parts[1], []).append((p.name, tf.extractfile(m).read().decode()))
    for v in samples.values():
        v.sort()


def reading(t):
    m = re.search(r'^Total_Power\s*\|\s*([0-9.]+) W', t, re.M)
    v = re.search(r'^VCCINT\s*\|[^\n]*\n\s*\|\s*([0-9.]+) A', t, re.M)
    d = re.search(r'^Device\s*\|\s*([0-9.]+) C', t, re.M)
    return (float(m.group(1)) if m else None, float(v.group(1)) if v else None, float(d.group(1)) if d else None)


out = {}
for name, p in ph.items():
    if name not in samples:
        continue
    lo, hi = p.get('start', 0), p.get('end', 1e30)
    if 'host_start' in p:
        lo, hi = p['host_start'] + 3.0, p['host_end'] - 3.0
    rs = [(float(PurePosixPath(fn).stem), *reading(t)) for fn, t in samples[name]]
    sel = [r for r in rs if lo <= r[0] <= hi and r[1] is not None]
    w = [r[1] for r in sel]
    o = dict(samples=len(sel), of=len(rs), total_w_mean=round(st.mean(w), 3), total_w_min=min(w), total_w_max=max(w),
             total_w_sd=round(st.pstdev(w), 3), vccint_a_mean=round(st.mean(r[2] for r in sel if r[2] is not None), 2),
             device_c_max=max(r[3] for r in sel if r[3] is not None), window_s=round(hi - lo, 1) if hi < 1e29 else None)
    if name in runs:
        R = runs[name]; o['runs'] = R
        o['run_window_s'] = round(R['sum_total_us'] / 1e6, 2)
        o['energy_per_run_mJ'] = round(o['total_w_mean'] * R['mean_total_us'] * 1e-3, 4)
    out[name] = o
idle = [out[k]['total_w_mean'] for k in out if k.startswith('e_idle')]
if idle:
    out['e_idle_mean_w'] = round(st.mean(idle), 3)
out_path.write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
