#!/usr/bin/env bash
# Area of one group versus G (Table VIII): out-of-context synthesis, placement and routing of hw/rtl/sbw_cluster.v at 4.0 ns
# for G = 125, 250, 63, 32, 500 (the paper's order), one Vivado at a time; then parse_util.py (group_area.json) and
# parse_timing.py (timing_slack.json). Needs Vivado 2025.1 with the V80 part xcv80-lsva4737-2MHP-e-S in PATH.
# Cost: 2-5 min per G, about 20 min for all five. Output: $OUT/ooc (default ./out/ooc); compare with data/table8/.
set -euo pipefail
cd "$(dirname "$0")"
HERE=$PWD
RTL=$(cd ../.. && pwd)/hw/rtl/sbw_cluster.v
mkdir -p "${OUT:-out}/ooc/logs"
D=$(cd "${OUT:-out}/ooc" && pwd)
for g in ${GS:-125 250 63 32 500}; do
  (cd "$D/logs" && vivado -mode batch -source "$HERE/ooc_g.tcl" -log g$g.log -journal g$g.jou -tclargs $g 25 "$RTL" "$D" > g$g.out 2>&1) \
    || echo "G=$g: vivado failed, see $D/logs/g$g.log" >&2
done
python3 parse_util.py "$D"
python3 parse_timing.py "$D"
