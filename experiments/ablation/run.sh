#!/usr/bin/env bash
# Fig. 15: ablation on K2000 (WK2000_1), 3 update rules x 3 inertia rules on the cycle-level model.
# The paper ran the three invocations below on three Linux servers (jobs x threads per job as given) and merged the summaries;
# the results do not depend on jobs and threads. Cost: about 400 core-h in all. The group and all variants (5,763
# configurations) took 8,072 s on 128 threads (<= 290 core-h); the step variants (387 configurations, runs of 280,000 to
# 784,000 cycles, 49 x 10^9 cycles in all) about 100 core-h (estimated at ~6 us per cycle and core for N = 2,000).
# Output: $OUT (default ./out); $OUT/summary.json corresponds to data/ablation/summary.json. Env: OUT, JOBS, NTH (override
# jobs and threads of every invocation).
set -euo pipefail
cd "$(dirname "$0")"
ROOT=../..
OUT=${OUT:-out}
make -C $ROOT/model
python3 $ROOT/instances/fetch.py WK2000_1
python3 run_ablation.py --out "$OUT/runs/group_all" ${JOBS:-8} ${NTH:-16} group_none,group_constant,group_history,all_none,all_constant,all_history
python3 run_ablation.py --out "$OUT/runs/step_history" ${JOBS:-4} ${NTH:-16} step_history
python3 run_ablation.py --out "$OUT/runs/step_none_constant" ${JOBS:-5} ${NTH:-8} step_none,step_constant
cd "$OUT"
python3 "$OLDPWD/merge_ablation.py" runs/group_all/summary.json runs/step_history/summary.json runs/step_none_constant/summary.json
