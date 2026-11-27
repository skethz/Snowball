#!/usr/bin/env bash
# RTL verification of the core against the reference model (Icarus Verilog 12 or later). Every case compares all result beats
# with the model; held-out trial IDs (940000-941023) are used, "fK" is an ID whose generated seed K is zero (seed fault).
# 25-group cases use a random +-1 complete graph; 125-group cases (2,000 spins) use the K2000 instance and need several GB of
# memory and tens of minutes each. A negative control (summary beat one cycle early) must FAIL.
# usage: run_sim.sh [all|quick]     (quick: 25-group cases and the control only)
# environment: SIM_DIR (work directory, default $TMPDIR/snowball_sim), GRAPH (default instances/WK2000_1.rud)
cd "$(dirname "$0")"
S=$PWD; HW=$(cd .. && pwd); REPO=$(cd ../.. && pwd)
export SIM_DIR=${SIM_DIR:-${TMPDIR:-/tmp}/snowball_sim}; mkdir -p "$SIM_DIR"
GRAPH=${GRAPH:-$REPO/instances/WK2000_1.rud}
run() { NAME=$1; M=$2; PV=$3; CMD=$4; IDS=$5; shift 5; SBW_M=$M SBW_PV=$PV SBW_CMD=$CMD SBW_IDS=$IDS ./run_case.sh $NAME "$@"; }
H3=940000,940511,941023
#    name            M PV cmd  ids                                   G   K   LAT LF MODE NT BC FH BD ST PC CH ED [graph]
run  e25_par         1 0  7    $H3                                   25  800 4   5  0    3  1  1  1  0  1  25 12 &
run  e25_rs1_mix     1 0  mix  940001,940002,940003,940004           25  800 4   5  1    4  1  1  1  0  1  25 12 &
run  e25_rs8s1       8 1  7    $H3,f5,f424,f430                      25  800 4   5  1    6  1  1  1  0  1  25 12 &
run  e25_rs8s0       8 0  7    $H3                                   25  800 4   5  1    3  1  1  1  0  1  25 12 &
run  e25_rs3s1_st    3 1  mix  f0,940100,940200,940300               25  800 4   5  1    4  1  1  1  1  1  25 16 &
run  e25_rs5s0_ed40  5 0  7    $H3                                   25  800 4   5  1    3  1  1  1  0  1  25 40 &
run  e25_par_st_fh0  1 0  mix  940400,940500,940600,940700           25  800 4   0  0    4  1  0  1  1  1  25 12 &
run  e25_par_load    1 0  7    940000,940001                         25  300 4   5  0    2  1  1  0  0  1  25 12 &
wait
if [ "${1:-all}" = all ]; then
run  e125_par        1 0  7    $H3                                   125 300 4   5  0    3  1  1  1  0  1  25 12 "$GRAPH" &
run  e125_rs8s1      8 1  7    $H3                                   125 300 4   5  1    3  1  1  1  0  1  25 12 "$GRAPH" &
run  e125_mix_fault  8 1  mix  f5,940001,f2124,940002,f2126          125 300 4   5  1    5  1  1  1  0  1  25 12 "$GRAPH" &
wait
fi
echo "-- negative control: summary beat one cycle earlier than E_RDY (must FAIL)"
mkdir -p "$SIM_DIR/ctl" && sed 's/localparam \[5:0\] E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV + 1;/localparam [5:0] E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV;/' "$HW/rtl/sbw_core.v" > "$SIM_DIR/ctl/sbw_core_erdy_m1.v"
grep -q 'E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV;' "$SIM_DIR/ctl/sbw_core_erdy_m1.v"
(cd "$SIM_DIR/e25_par" && iverilog -g2012 -P tb.G=25 -P tb.NB=$(cat nb.txt) -P tb.NT=3 -P tb.BC=1 -P tb.FH=1 -P tb.BACKDOOR=1 -P tb.STALL=0 -P tb.PC=1 -P tb.CH=25 -P tb.K=800 \
   -o ../ctl/tb.vvp "$HW/rtl/tb.v" ../ctl/sbw_core_erdy_m1.v "$HW/rtl/sbw_cluster.v" && vvp -n ../ctl/tb.vvp | grep -E '^result beats|PASS|FAIL' | sed 's/^/control: /')
