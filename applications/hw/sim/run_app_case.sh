#!/usr/bin/env bash
# One RTL simulation case (Icarus Verilog 12 or later). The problem of CASE comes from app_cases.cpp;
# the command beats and the expected result beats come from app_gen (the model at the problem's geometry, beat contract
# hw/host/app_beats.hpp). The core (hw/rtl/sbw_core.v, sbw_cluster.v) runs under tb.v with the problem's G, B, HW and XB, and
# every result beat is compared: all 16 G spin slots, flips, seed fault, H, trial-ID echo and run command.
# usage: run_app_case.sh NAME CASE [CMD BC FH BACKDOOR STALL PC CH]
#   CMD 7, 6 or mix (app_gen --cmd) [7]; BC = BCAST_REG [1]; FH = FAR_HUB [1]; BACKDOOR [0]; STALL [0]; PC = PRECMP [1]; CH [25]
# environment: SIM_DIR (work directory, default $TMPDIR/snowball_app_sim; the case runs in SIM_DIR/NAME, emptied first); CORE,
#   CLUSTER (sources, default hw/rtl/sbw_core.v, hw/rtl/sbw_cluster.v; the negative control passes a modified core); CXX
# output: one line "NAME: PASS (...) (T s)" or "NAME: FAIL (cause) (T s)"; exit 0 on PASS, 1 on any failure (build, app_cases,
#   app_gen, iverilog, vvp, mismatches, watchdog). SIM_DIR/NAME/sim.log holds the bench output if the simulation ran.
S=$(cd "$(dirname "$0")" && pwd); HW=$(cd "$S/.." && pwd); APP=$(cd "$HW/.." && pwd); TOP=$(cd "$APP/.." && pwd)
INC=${INC:--I$APP/model -I$TOP/model -I$HW/host -I$TOP/hw/host}
NAME=$1; CASE=$2; CMD=${3:-7}; BC=${4:-1}; FH=${5:-1}; BD=${6:-0}; ST=${7:-0}; PC=${8:-1}; CH=${9:-25}
SIM_DIR=${SIM_DIR:-${TMPDIR:-/tmp}/snowball_app_sim}; CORE=${CORE:-$HW/rtl/sbw_core.v}; CLUSTER=${CLUSTER:-$HW/rtl/sbw_cluster.v}
T0=$(date +%s)
fail() { echo "$NAME: FAIL ($1) ($(( $(date +%s) - T0 )) s)"; exit 1; }
[ -n "$NAME" ] && [ -n "$CASE" ] || fail "usage: run_app_case.sh NAME CASE [CMD BC FH BACKDOOR STALL PC CH]"
D="$SIM_DIR/$NAME"; rm -rf "$D"; mkdir -p "$D" "$SIM_DIR/bin" || fail "cannot create $D"
build() { [ -x "$SIM_DIR/bin/$1" ] && return 0
    ${CXX:-c++} -O2 -std=c++17 $INC "$S/$1.cpp" -o "$SIM_DIR/bin/$1.$$" -pthread > "$D/build_$1.log" 2>&1 \
        && mv -f "$SIM_DIR/bin/$1.$$" "$SIM_DIR/bin/$1" || fail "build $1: $(grep -m1 -i error "$D/build_$1.log")"; }
build app_gen; build app_cases
cd "$D" || fail "cannot enter $D"
GEO=$("$SIM_DIR/bin/app_cases" "$CASE" case.prob 2> cases.log) || fail "app_cases $CASE: $(head -1 cases.log)"
read -r G B W X K <<< "$GEO"
"$SIM_DIR/bin/app_gen" case.prob . --cmd "$CMD" > nb.txt 2> gen.log || fail "app_gen: $(tail -1 gen.log)"
NB=$(cat nb.txt); NT=$(wc -l < trials.txt | tr -d ' ')
[ -n "$NB" ] && [ "$NT" -gt 0 ] && [ -s beats.hex ] && [ -s expect.hex ] || fail "app_gen produced no beats or launches"
echo "case $CASE: G $G B $B HW $W XB $X K $K, $NB command beats, $NT launches, cmd $CMD, BC $BC FH $FH BACKDOOR $BD STALL $ST PC $PC CH $CH, core $CORE, cluster $CLUSTER" > case.txt
iverilog -g2012 -P tb.G=$G -P tb.B=$B -P tb.HW=$W -P tb.XB=$X -P tb.NB=$NB -P tb.NT=$NT -P tb.BC=$BC -P tb.FH=$FH -P tb.BACKDOOR=$BD -P tb.STALL=$ST \
    -P tb.PC=$PC -P tb.CH=$CH -P tb.K=$K -o tb.vvp "$HW/rtl/tb.v" "$CORE" "$CLUSTER" > iverilog.log 2>&1 || fail "iverilog: $(grep -v -m1 -iE '^[^ ]*: warning' iverilog.log)"
vvp -n tb.vvp < /dev/null > sim.log 2>&1; RC=$?; echo "vvp exit $RC" >> sim.log
RES=$(grep -E "^result beats|^watchdog|^act check" sim.log | tr "\n" ";" | sed 's/;$//; s/;/; /g')
[ -n "$RES" ] || RES="no result line, last: $(grep -v '^vvp exit' sim.log | tail -1)"
if [ "$RC" = 0 ] && grep -q '^PASS$' sim.log; then echo "$NAME: PASS ($RES) ($(( $(date +%s) - T0 )) s)"; exit 0; fi
fail "$RES; $(grep -m1 -E '^FAIL' sim.log); vvp exit $RC"
