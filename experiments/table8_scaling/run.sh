#!/usr/bin/env bash
# Table VIII: scalability. Time to solution versus N and versus the field latency L on the cycle-level model; area of one group
# versus G (run_ooc.sh, Vivado; only with AREA=1).
# Output: $OUT (default ./out); compare with data/table8/. Env: OUT, JOBS, NTH, AREA.
#
# Paper data and the commands that produced them:
#   nscale_summary.json   run_nscale.py 128
#   latency.json "4"      run_latency.py 8 16 4,16     (L = 4 complete: the first grid already holds the best inside)
#   latency.json "16"     the same run_latency.py call for L = 16, stopped during round 2 (rounds 0 and 1: 1,024 configurations),
#                         then run_latency2.py 8 16 16 on the same folder (it starts from all complete files: 1,156)
#   latency.json "8"      on a second server: run_latency.py with a wider first grid (648 configurations, among them T0 12,
#                         T1 2, q 4; the exact grid was not recorded), then run_latency2.py for L = 8 on the same folder; its
#                         "8" entry was copied into the same json file
#   group_area.json, timing_slack.json, ooc/   run_ooc.sh (ooc_g.tcl for G = 125, 250, 63, 32, 500), parse_util.py, parse_timing.py
# The L = 8 and L = 16 searches therefore cannot be replayed exactly; below they run with run_latency2.py from scratch (same
# procedure, the selection may differ), and holdout_latency.py re-measures the paper's three selections exactly.
# Cost: run_nscale.py ~31 min on 128 threads, ~50 core-h (40 of them for K8000, mostly its 200,000-cycle reference runs);
# latency ~200 core-h (2,842 configurations x 272 runs of 5,000 to 38,300 cycles; L = 4 and 16 took 71 min on 128 threads);
# holdout_latency.py ~0.5 core-h; run_ooc.sh ~20 min of one Vivado.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=../..
OUT=${OUT:-out}
make -C $ROOT/model
python3 $ROOT/instances/fetch.py WK2000_1
bash $ROOT/instances/generate.sh complete
python3 run_nscale.py --out "$OUT" ${NTH:-128}
python3 run_latency.py --out "$OUT" ${JOBS:-8} ${NTH:-16} 4
python3 run_latency2.py --out "$OUT" ${JOBS:-8} ${NTH:-16} 16,8
python3 holdout_latency.py --out "$OUT/holdout_check" ${NTH:-16}
if [ "${AREA:-0}" = 1 ]; then OUT="$OUT" bash run_ooc.sh; fi
