#!/usr/bin/env bash
# Fig. 16: coupling precision (bit planes) on the cycle-level model, K_2000 with Gaussian 8-bit couplings and its reductions.
# Paper: run_precision.py 5 8 (5 jobs x 8 threads, ~7 min wall on a Linux server, ~4 core-h), then analyze_precision.py 0.01.
# Output: $OUT (default ./out); compare with data/precision/. Env: OUT, JOBS, NTH.
set -euo pipefail
cd "$(dirname "$0")"
ROOT=../..
OUT=${OUT:-out}
make -C $ROOT/model
bash $ROOT/instances/generate.sh precision
python3 run_precision.py --out "$OUT" ${JOBS:-5} ${NTH:-8}
python3 analyze_precision.py 0.01 "$OUT"
