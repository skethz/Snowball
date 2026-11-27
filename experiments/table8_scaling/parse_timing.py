#!/usr/bin/env python3
"""Worst setup slack of each out-of-context run (Table VIII): the first data row of the Design Timing Summary of
DIR/g<G>/timing.rpt (the first line that starts with two decimal numbers: WNS and TNS in ns), plus the worst hold slack of the
same row and the clock period of the Clock Summary. Writes DIR/timing_slack.json (or -o FILE) and prints one line per G.
usage: parse_timing.py DIR [-o FILE]"""
import argparse
import json
import os
import re

ap = argparse.ArgumentParser(description='Worst setup slack per G from the timing reports')
ap.add_argument('dir')
ap.add_argument('-o', '--out')
a = ap.parse_args()
rows = []
for g in sorted(int(x[1:]) for x in os.listdir(a.dir) if re.fullmatch(r'g\d+', x)):
    t = open(os.path.join(a.dir, 'g%d' % g, 'timing.rpt')).read()
    m = re.search(r'^\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)\s+(\d+)\s+(\d+)\s+(-?\d+\.\d+)\s+(-?\d+\.\d+)', t, re.M)
    c = re.search(r'^clk\s+\{[^}]*\}\s+(\d+\.\d+)\s+(\d+\.\d+)', t, re.M)
    rows.append(dict(G=g, period_ns=float(c.group(1)), wns_ns=float(m.group(1)), tns_ns=float(m.group(2)),
                     failing_endpoints=int(m.group(3)), setup_endpoints=int(m.group(4)), whs_ns=float(m.group(5))))
    print('G %4d  period %.3f ns  WNS %.3f ns  TNS %.3f ns  failing %d of %d endpoints  WHS %.3f ns'
          % (g, rows[-1]['period_ns'], rows[-1]['wns_ns'], rows[-1]['tns_ns'], rows[-1]['failing_endpoints'], rows[-1]['setup_endpoints'], rows[-1]['whs_ns']))
json.dump(dict(rows=rows), open(a.out or os.path.join(a.dir, 'timing_slack.json'), 'w'), indent=1)
