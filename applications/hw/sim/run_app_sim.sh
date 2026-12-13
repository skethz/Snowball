#!/usr/bin/env bash
# RTL verification of the two configurations (1,536 spins: G 96, B 1, HW 13, XB 1; 688 spins: G 43, B 6, HW 18, XB 7) against
# the model, Icarus Verilog 12 or later. Every case compares all result beats with app_gen (run_app_case.sh), using the
# held-out IDs RunIds(1, 1, 990100).take(3); f1 first runs two IDs with a generated seed of zero, one in the spin seeds and one
# in the group seeds (command 7, then command 6 each).
# The G 8 cases load the couplings through the op1 beats; pack and bsize preload the coupling cells (tb.v BACKDOOR), because
# Icarus needs hours for their 98,304 and 264,192 op1 beats (H0, parameters and runs still go through the beats).
# Problems: app_cases.cpp. Three controls must FAIL with real mismatches (a "result beats N, mismatches M" line with M >= 1 in
# their sim.log; a build, generation or simulation error does not count): the summary beat one cycle early (E_RDY - 1), and
# the field latency 3 / 4 (BCAST_REG 0) and 4 / 4 (FAR_HUB 0) instead of 4 / 5, which the model's runs use.
# usage: run_app_sim.sh [all|quick]     (default all; quick: the G 8 cases and the controls; all adds pack and bsize, about
#   25 minutes); any other argument is an error
# environment: SIM_DIR (work directory, default $TMPDIR/snowball_app_sim)
# output: one line per case and control, then the verdict; exit 0 iff every case PASSES, every control FAILS with mismatches
#   and the number of verdicts is the expected one (quick 5 + 3, all 7 + 3); exit 2 on a usage or setup error
MODE=${1:-all}
case "$MODE" in all) NC=7;; quick) NC=5;; *) echo "usage: run_app_sim.sh [all|quick] (got '$*')" >&2; exit 2;; esac
[ $# -le 1 ] || { echo "usage: run_app_sim.sh [all|quick] (got '$*')" >&2; exit 2; }
cd "$(dirname "$0")"
S=$PWD; HW=$(cd .. && pwd); APP=$(cd ../.. && pwd); TOP=$(cd ../../.. && pwd)
export INC="-I$APP/model -I$TOP/model -I$HW/host -I$TOP/hw/host"      # shared headers: model/sbw_ref.hpp, hw/host/sbw_test_ids.hpp
export SIM_DIR=${SIM_DIR:-${TMPDIR:-/tmp}/snowball_app_sim}; mkdir -p "$SIM_DIR/bin" "$SIM_DIR/ctl"
rm -f "$SIM_DIR"/bin/app_gen "$SIM_DIR"/bin/app_cases "$SIM_DIR/verdicts.txt"
for t in app_gen app_cases; do ${CXX:-c++} -O2 -std=c++17 $INC "$S/$t.cpp" -o "$SIM_DIR/bin/$t" -pthread || exit 2; done
# run KIND NAME CASE [CMD BC FH BACKDOOR STALL PC CH]: KIND case (must PASS) or control (must FAIL with mismatches)
run() { KIND=$1; shift
    if ./run_app_case.sh "$@"; then r=PASS
    elif grep -qE '^result beats [0-9]+, mismatches [1-9][0-9]*' "$SIM_DIR/$1/sim.log" 2>/dev/null; then r=FAIL
    else r=ERROR; fi
    echo "$KIND $1 $r" >> "$SIM_DIR/verdicts.txt"; }
#        name    case   cmd  BC FH BD ST
run case a1      a1     7    1  1  0  0 &
run case a2      a2     mix  1  1  0  1 &
run case b1      b1     mix  1  1  0  0 &
run case edge    edge   7    1  1  0  0 &
run case f1      f1     7    1  1  0  0 &
echo "-- controls (must FAIL with mismatches): summary beat one cycle earlier than E_RDY; field latency 3 / 4 and 4 / 4"
sed 's/localparam \[5:0\] E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV + 1;/localparam [5:0] E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV;/' "$HW/rtl/sbw_core.v" > "$SIM_DIR/ctl/sbw_core_erdy_m1.v"
grep -q 'E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV;' "$SIM_DIR/ctl/sbw_core_erdy_m1.v" || { echo "control: E_RDY line not found"; exit 2; }
CORE="$SIM_DIR/ctl/sbw_core_erdy_m1.v" run control ctl_erdy a1 7 1 1 0 0 &
run control ctl_lat34 a1 7 0 1 0 0 &
run control ctl_lat44 a1 7 1 0 0 0 &
wait
if [ "$MODE" = all ]; then
run case pack    pack   7    1  1  1  0 &
run case bsize   bsize  mix  1  1  1  0 &
wait
fi
V="$SIM_DIR/verdicts.txt"
nc=$(awk '$1 == "case"' "$V" | wc -l | tr -d ' '); nk=$(awk '$1 == "control"' "$V" | wc -l | tr -d ' ')
bad=$(awk '($1 == "case" && $3 != "PASS") || ($1 == "control" && $3 != "FAIL")' "$V")
[ "$nc" = "$NC" ] && [ "$nk" = 3 ] || bad="$bad verdicts: $nc cases (expected $NC), $nk controls (expected 3)"
echo "-- $(awk '$1 == "case" && $3 == "PASS"' "$V" | wc -l | tr -d ' ') of $NC cases PASS, $(awk '$1 == "control" && $3 == "FAIL"' "$V" | wc -l | tr -d ' ') of 3 controls FAIL with mismatches ($MODE: $nc + $nk verdicts)"
if [ -z "$bad" ]; then echo "run_app_sim: PASS"; else echo "run_app_sim: FAIL: $(echo $bad)"; exit 1; fi
