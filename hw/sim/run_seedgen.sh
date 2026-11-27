#!/usr/bin/env bash
# Unit test of the on-card seed generator (sbw_seedgen in hw/rtl/sbw_core.v) under tb_seedgen.v: about 1,100 trial IDs (all
# held-out IDs, bring-up, tuning and timing IDs, edge cases, IDs with a zero seed); every seed beat and the fault flag are
# compared with the reference model (sbw_gen_seeds.cpp).
# usage: run_seedgen.sh [G]     (groups, default 25; 125 is the size of the image)
# environment: SIM_DIR (work directory, default $TMPDIR/snowball_sim; the test runs in SIM_DIR/seedgen_gG)
set -e
S=$(cd "$(dirname "$0")" && pwd); HW=$(cd "$S/.." && pwd); REPO=$(cd "$HW/.." && pwd)
G=${1:-25}; SIM_DIR=${SIM_DIR:-${TMPDIR:-/tmp}/snowball_sim}
D="$SIM_DIR/seedgen_g$G"; rm -rf "$D"; mkdir -p "$D"; cd "$D"
${CXX:-c++} -O2 -std=c++17 -DSBW_G=$G -I"$REPO/model" -I"$HW/host" "$S/sbw_gen_seeds.cpp" -o sbw_gen_seeds
./sbw_gen_seeds > gen_seeds.log 2>&1
NID=$(tail -1 gen_seeds.log)
iverilog -g2012 -s tb_seedgen -P tb_seedgen.NID=$NID -P tb_seedgen.G=$G -o tb_seedgen.vvp "$HW/rtl/tb_seedgen.v" "$HW/rtl/sbw_core.v" "$HW/rtl/sbw_cluster.v"
vvp -n tb_seedgen.vvp < /dev/null > tb_seedgen.log 2>&1
cat gen_seeds.log; grep -E '^seedgen|PASS|FAIL' tb_seedgen.log
grep -q '^PASS' tb_seedgen.log
