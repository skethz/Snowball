#!/usr/bin/env bash
# One RTL simulation case (Icarus Verilog): test vectors from the reference model (sbw_gen.cpp), the core (hw/rtl/sbw_core.v,
# sbw_cluster.v) under tb.v, every result beat compared (spins, flips, seed fault, H, trial-ID echo, run command).
# usage: run_case.sh NAME G K LAT LATFAR MODE TRIALS BC FH BACKDOOR STALL [PC CH ED GRAPH]
# environment: SBW_M, SBW_PV (random-scan proposals and order), SBW_CMD (6, 7, mix), SBW_IDS (trial IDs; fK = an ID whose
#   generated seed K is zero), SIM_DIR (work directory, default $TMPDIR/snowball_sim; the case runs in SIM_DIR/NAME)
set -e
S=$(cd "$(dirname "$0")" && pwd); HW=$(cd "$S/.." && pwd); REPO=$(cd "$HW/.." && pwd)
NAME=$1; G=$2; K=$3; LAT=$4; LF=$5; MODE=$6; NT=$7; BC=$8; FH=$9; BD=${10}; ST=${11}; PC=${12:-1}; CH=${13:-25}; ED=${14:-12}; GR=${15:-}
SIM_DIR=${SIM_DIR:-${TMPDIR:-/tmp}/snowball_sim}; mkdir -p "$SIM_DIR/bin"
GEN="$SIM_DIR/bin/sbw_gen_g$G"
[ -x "$GEN" ] || { ${CXX:-c++} -O2 -std=c++17 -DSBW_G=$G -I"$REPO/model" -I"$HW/host" "$S/sbw_gen.cpp" -o "$GEN.$$" && mv -f "$GEN.$$" "$GEN"; }
D="$SIM_DIR/$NAME"; rm -rf "$D"; mkdir -p "$D"; cd "$D"
"$GEN" $K $LAT $LF $MODE $NT 2 $ED $GR > nb.txt 2> gen.log
NB=$(cat nb.txt)
iverilog -g2012 -P tb.G=$G -P tb.NB=$NB -P tb.NT=$NT -P tb.BC=$BC -P tb.FH=$FH -P tb.BACKDOOR=$BD -P tb.STALL=$ST -P tb.PC=$PC -P tb.CH=$CH \
  -P tb.K=$K -o tb.vvp "$HW/rtl/tb.v" "$HW/rtl/sbw_core.v" "$HW/rtl/sbw_cluster.v"
set +e; vvp -n tb.vvp < /dev/null > sim.log 2>&1; RC=$?; set -e; echo "vvp exit $RC" >> sim.log
RES=$(grep -E "^result beats|^PASS|^FAIL|[Ee]rror|^vvp exit" sim.log | head -4 | tr "\n" " ")
echo "$NAME: $RES"
