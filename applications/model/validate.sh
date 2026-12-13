#!/usr/bin/env bash
# Bit-exact check of this folder's model (external fields, fixed group count) against the reference model ../../model/sbw_ref.hpp
# of the V80 hardware, on the same graphs and schedules as ../../model/validate.sh:
#  (a) WK2000_1 (N = 2,000), roulette-wheel and random-scan mode, 32 runs each: seeds, final spins, flips and cuts identical;
#  (b) the calibration of the history-dependent inertia reproduces the V80 schedule in data/v80/sched byte for byte;
#  (c) sparse signed graphs G6, G18, G11 (N = 800, reference built with SBW_G=50), both modes, 32 runs each.
# External fields and bit planes are not part of that reference; for them the RTL is compared with this model, bit for bit
# (../hw/sim/run_app_sim.sh).
# Needs instances/WK2000_1.rud and instances/gset/G{6,18,11}.txt (python3 instances/fetch.py). About 30 s on 16 cores.
# Output: validation/ (or $OUT).
set -euo pipefail
cd "$(dirname "$0")"
make -s snowball_model cmp_ref cmp_ref_g50
I=../../instances; V=../../model/validation; S=../../data/v80/sched; O=${OUT:-validation}
mkdir -p "$O"
RS="-rs -m 8 -pv 1"

./cmp_ref $I/WK2000_1.rud $S/p_K7000_l3.2_T28.txt 7000 12 0 1 0 4 5 920000 32 > "$O/cmp_par.txt"; tail -1 "$O/cmp_par.txt"
./cmp_ref $I/WK2000_1.rud $V/r_m8s1_K8000_T35_q6_l2.4_ed12.txt 8000 12 1 8 1 4 5 920000 32 > "$O/cmp_rs.txt"; tail -1 "$O/cmp_rs.txt"

./snowball_model -g $I/WK2000_1.rud -T0 28 -T1 5 -q 6 -lam 3.2 -ed 12 -K 7000 -L 4 -Lf 5 -n 0 -ol 16 -calid 1920000 \
  -dump "$O/p_K7000_l3.2_T28.txt" > /dev/null
cmp "$O/p_K7000_l3.2_T28.txt" $S/p_K7000_l3.2_T28.txt && echo "PASS: calibration = data/v80/sched/p_K7000_l3.2_T28.txt"

for g in G6 G18 G11; do
  ./snowball_model -g $I/gset/$g.txt -sigma -T0 0.63 -T1 0.11 -q 0.13 -lam 3.2 -ed 12 -K 4096 -L 4 -Lf 5 -n 0 -dump "$O/${g}_par_check.txt" > /dev/null
  ./snowball_model -g $I/gset/$g.txt -sigma -T0 0.63 -T1 0.11 -q 0.13 -lam 3.2 -ed 12 -K 4096 -L 4 -Lf 5 $RS -n 0 -dump "$O/${g}_rs_check.txt" > /dev/null
  ./cmp_ref_g50 $I/gset/$g.txt "$O/${g}_par_check.txt" 4096 12 0 1 0 4 5 920000 32 > "$O/cmp_${g}_par.txt"; tail -1 "$O/cmp_${g}_par.txt"
  ./cmp_ref_g50 $I/gset/$g.txt "$O/${g}_rs_check.txt" 4096 12 1 8 1 4 5 920000 32 > "$O/cmp_${g}_rs.txt"; tail -1 "$O/cmp_${g}_rs.txt"
done
echo "validate.sh: all checks passed"
