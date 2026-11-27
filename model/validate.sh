#!/usr/bin/env bash
# Bit-exact check of the cycle-level model (snowball_model.cpp) against the formal reference model (sbw_ref.hpp).
#  (a) WK2000_1 (N = 2,000), roulette-wheel and random-scan mode, 32 runs each: seeds, final spins, flips and cuts identical.
#  (b) the model's calibration reproduces the V80 schedule (data/v80/sched) and validation/ byte for byte.
#  (c) sparse signed graphs G6, G18, G11 (N = 800 = 50 groups, reference built with SBW_G=50), both modes, 32 runs each,
#      schedules from the model's own calibration.
# Needs instances/WK2000_1.rud and instances/gset/G{6,18,11}.txt (python3 ../instances/fetch.py). About 30 s on 16 cores.
# Output: validation/out/ (or $OUT).
set -euo pipefail
cd "$(dirname "$0")"
make -s snowball_model cmp_ref cmp_ref_g50
I=../instances; V=validation; S=../data/v80/sched; O=${OUT:-validation/out}
mkdir -p "$O"
RS="-rs -m 8 -pv 1"

./cmp_ref $I/WK2000_1.rud $S/p_K7000_l3.2_T28.txt 7000 12 0 1 0 4 5 920000 32 > "$O/cmp_par.txt"; tail -1 "$O/cmp_par.txt"
./cmp_ref $I/WK2000_1.rud $V/r_m8s1_K8000_T35_q6_l2.4_ed12.txt 8000 12 1 8 1 4 5 920000 32 > "$O/cmp_rs.txt"; tail -1 "$O/cmp_rs.txt"

./snowball_model -g $I/WK2000_1.rud -T0 28 -T1 5 -q 6 -lam 3.2 -ed 12 -K 7000 -L 4 -Lf 5 -n 0 -ol 16 -calid 1920000 \
  -dump "$O/p_K7000_l3.2_T28.txt" > /dev/null
cmp "$O/p_K7000_l3.2_T28.txt" $S/p_K7000_l3.2_T28.txt && echo "PASS: calibration = $S/p_K7000_l3.2_T28.txt"
./snowball_model -g $I/WK2000_1.rud -T0 35 -T1 5 -q 6 -lam 2.4 -ed 12 -K 8000 -L 4 -Lf 5 $RS -n 0 -ol 16 -calid 1920000 \
  -dump "$O/r_m8s1_K8000_T35_q6_l2.4_ed12.txt" > /dev/null
cmp "$O/r_m8s1_K8000_T35_q6_l2.4_ed12.txt" $V/r_m8s1_K8000_T35_q6_l2.4_ed12.txt && echo "PASS: calibration = $V/r_m8s1_K8000_T35_q6_l2.4_ed12.txt"

for g in G6 G18 G11; do
  ./snowball_model -g $I/gset/$g.txt -sigma -T0 0.63 -T1 0.11 -q 0.13 -lam 3.2 -ed 12 -K 4096 -L 4 -Lf 5 -n 0 -dump "$O/${g}_par_check.txt" > /dev/null
  ./snowball_model -g $I/gset/$g.txt -sigma -T0 0.63 -T1 0.11 -q 0.13 -lam 3.2 -ed 12 -K 4096 -L 4 -Lf 5 $RS -n 0 -dump "$O/${g}_rs_check.txt" > /dev/null
  ./cmp_ref_g50 $I/gset/$g.txt "$O/${g}_par_check.txt" 4096 12 0 1 0 4 5 920000 32 > "$O/cmp_${g}_par.txt"; tail -1 "$O/cmp_${g}_par.txt"
  ./cmp_ref_g50 $I/gset/$g.txt "$O/${g}_rs_check.txt" 4096 12 1 8 1 4 5 920000 32 > "$O/cmp_${g}_rs.txt"; tail -1 "$O/cmp_${g}_rs.txt"
done
echo "validate.sh: all checks passed"
