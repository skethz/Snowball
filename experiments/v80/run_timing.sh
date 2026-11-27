#!/usr/bin/env bash
# Host-side launch timing of image e versus the run length K (Fig. 14, Table VII): RW schedule p_K7000_l3.2_T28 (history 12),
# 64 fast-path launches per K (IDs 960000-960063), then 4 verify-mode launches per K checked against the fast launches and,
# bit for bit, against the CPU reference. One JSON line per launch (and one for the graph load) in OUTDIR/timing.jsonl.
# usage: run_timing.sh OUTDIR     (environment: see common.sh)
set -Eeuo pipefail
source "$(dirname "$0")/common.sh"
R=${1:?usage: run_timing.sh OUTDIR}
H="$BIN/host_sca_timing_e"; S="$SCHED/p_K7000_l3.2_T28.txt"
test ! -e "$R"; test -x "$H"; test -s "$S"
mkdir -p "$R"
exec > >(tee -a "$R/session.log") 2>&1
sha256sum "$H" "$GRAPH" "$S" > "$R/inputs.sha256"
require_image
stamp "Timing sweep: 64 launches per K, IDs 960000-960063 (fast path), 4 verify-mode launches per K"
"$H" "$GRAPH" "$UU" "$MHZ" "$R/timing.jsonl" 960000 64 "$S" 12 4 5 1000,2000,4000,7000,10000,20000,40000 --verify 4 --exact
stamp "Timing sweep done"
