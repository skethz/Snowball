#!/usr/bin/env python3
"""Merge the summary.json files of the ablation runs (one per run_ablation.py invocation) into one summary (Fig. 15) and print
one line per variant. Every variant must have its held-out result, and the checks of every run must have passed.
The paths are stored as given (keys of "check", values of "sources").
usage (from data/ablation to rebuild data/ablation/summary.json):
  merge_ablation.py [-o OUT] runs/group_all/summary.json runs/step_history/summary.json runs/step_none_constant/summary.json
OUT defaults to summary.json in the current folder."""
import argparse
import json
from pathlib import Path

ap = argparse.ArgumentParser(description='Merge ablation summaries (Fig. 15)')
ap.add_argument('-o', '--out', default='summary.json')
ap.add_argument('files', nargs='+')
args = ap.parse_args()
merged = {'check': {}, 'variants': {}, 'sources': {}}
for f in args.files:
    s = json.loads(Path(f).read_text())
    merged['check'][f] = s['check']
    assert all(v['match'] for k, v in s['check'].items() if isinstance(v, dict)) and s['check']['grid_point_is_image_d_schedule'], f
    for v, d in s['variants'].items():
        assert v not in merged['variants'], v
        assert 'holdout' in d, (f, v)
        merged['variants'][v] = d
        merged['sources'][v] = f
want = [f'{u}_{i}' for u in ('step', 'all', 'group') for i in ('none', 'constant', 'history')]
missing = [v for v in want if v not in merged['variants']]
assert not missing, missing
Path(args.out).write_text(json.dumps(merged, indent=1, default=str))
for v in want:
    h = merged['variants'][v]['holdout']
    print(f"{v:16s} {h['config']:28s} {h['success']:4d}/{h['n']} p {h['p']:.3f} t_a {h['ta_ms']:.5g} ms TTS {h['tts_ms']:.4g} ms "
          f"[{h['tts_ci_ms'][0]:.4g}, {h['tts_ci_ms'][1]:.4g}] flips {h['flips']:.0f}  (configs {merged['variants'][v]['configs']})")
