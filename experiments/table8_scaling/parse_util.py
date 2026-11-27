#!/usr/bin/env python3
"""Area of one group (16 spins) out of context versus G: parse g<G>/util.rpt (post-route) and util_synth.rpt, fit
LUT = a + b G (least squares), print a table and write group_area.json. usage: parse_util.py DIR"""
import json, re, sys, os
D = sys.argv[1]
rows = []
for g in sorted(int(x[1:]) for x in os.listdir(D) if re.fullmatch(r'g\d+', x)):
    out = dict(G=g)
    for kind in ('util', 'util_synth'):
        f = os.path.join(D, 'g%d' % g, kind + '.rpt')
        if not os.path.exists(f): continue
        t = open(f).read()
        def num(label):
            m = re.search(r'^\|\s*' + re.escape(label) + r'\*?\s*\|\s*([\d.]+)', t, re.M)
            return float(m.group(1)) if m else None
        out[kind] = dict(lut=num('CLB LUTs'), logic=num('LUT as Logic'), ram=num('LUT as Distributed RAM'), srl=num('LUT as Shift Register'),
                         ff=num('CLB Registers') or num('Registers'), dsp=num('DSP Slices'))
    rows.append(out)
for r in rows:
    print(r['G'], r.get('util'), '| synth', r.get('util_synth'))
pts = [(r['G'], r['util']) for r in rows if r.get('util') and r['util']['lut']]
def fit(key):
    xs = [g for g, u in pts]; ys = [u[key] for g, u in pts]
    n = len(xs); mx = sum(xs) / n; my = sum(ys) / n
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs); a = my - b * mx
    res = max(abs(y - (a + b * x)) / y for x, y in zip(xs, ys))
    return dict(a=a, b=b, max_rel_residual=res)
fits = {k: fit(k) for k in ('lut', 'logic', 'ram', 'ff')} if len(pts) >= 2 else {}
for k, v in fits.items(): print('fit %-5s = %.1f + %.2f G   (max rel. residual %.3f)' % (k, v['a'], v['b'], v['max_rel_residual']))
json.dump(dict(rows=rows, fits=fits), open(os.path.join(D, 'group_area.json'), 'w'), indent=1)
