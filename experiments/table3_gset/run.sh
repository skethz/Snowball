#!/usr/bin/env bash
# Table III and Fig. 13: Gset Max-Cut at an equal budget of 4,096 steps, 20 runs per instance and algorithm, one CPU core.
# Paper run: Linux on a 144-core Arm Neoverse-V2 server, pinned to one core (CORE=100), Python 3.12.3, numpy 2.x, dimod 0.12.20,
# dwave-neal 0.6.0, dwave-samplers 1.5.0 (requirements.txt), g++ 13.3.0 -O3 -std=c++17.
# Cost: selection ~150 core-s (16 threads); the 20 x 11 x 6 runs ~4 min on one core. The cuts do not depend on the machine
# (except Tabu, whose builds differ between platforms); the times of Fig. 13 do.
# Output: $OUT (default ./out); compare with data/table3/. Env: OUT, CORE (core for taskset, Linux only; empty: no pinning).
set -euo pipefail
cd "$(dirname "$0")"
ROOT=../..
OUT=${OUT:-out}
CORE=${CORE:-}
make -C $ROOT/model
make -C $ROOT/baselines
python3 $ROOT/instances/fetch.py gset
# 1) one Snowball setting per mode, chosen on G7, G12, G19 (the paper's: data/table3/snowball_selected.json)
python3 select_snowball.py --out "$OUT"
# 2) the runs of all algorithms, interleaved, on one core
PIN=()
if [ -n "$CORE" ] && command -v taskset > /dev/null; then PIN=(taskset -c "$CORE"); fi
${PIN[@]+"${PIN[@]}"} python3 run_equal.py --out "$OUT" --selected "$OUT/snowball_selected.json"
# 3) summary.csv and the tables
python3 summarize.py "$OUT"
