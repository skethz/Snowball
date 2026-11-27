#!/usr/bin/env bash
# Builds the host programs against a software model of the V80 (mock_ami.cpp) and runs them; no board, no AMI library needed.
# usage: hw/host/mock/run_mock_test.sh [OUTDIR]     (default: $TMPDIR/snowball_mock; GRAPH overrides the instance file)
set -e
M=$(cd "$(dirname "$0")" && pwd); H=$(cd "$M/.." && pwd); REPO=$(cd "$H/../.." && pwd)
O=${1:-${TMPDIR:-/tmp}/snowball_mock}; rm -rf "$O"; mkdir -p "$O"
CXX="${CXX:-g++} -O2 -std=c++17 -Wall -include $M/sca_timer_offsets_sbw.h -I$M -I$H -I$REPO/model"
$CXX $M/test_engine.cpp $M/mock_ami.cpp -o "$O/test_engine" -pthread
$CXX $H/host_sbw_e.cpp $M/mock_ami.cpp -o "$O/host_sbw_e" -pthread
$CXX $H/timing_sbw_e.cpp $M/mock_ami.cpp -o "$O/timing_sbw_e" -pthread
$CXX $H/host_sbw.cpp $M/mock_ami.cpp -o "$O/host_sbw" -pthread          # command-6 host on the same model
G=${GRAPH:-$REPO/instances/WK2000_1.rud}; S0=$REPO/data/v80/sched/p_K7000_l3.2_T28.txt; S1=$REPO/data/v80/sched/r_m8s1_K10000_T35_q5_l2.4_ed12.txt
test -s "$G"; test -s "$S0"; test -s "$S1"
cd "$O"
echo "== engine test, parallel mode";             ./test_engine $G $S0 300 0 1 0 | tail -25
echo "== engine test, random scan M=8 PV=1";      ./test_engine $G $S1 300 1 8 1 | tail -2
echo "== engine test with a stale command beat (command-7 run 7: fast, words 3; run 19: verify)"
MOCK_STALE_AT=7 ./test_engine $G $S0 300 0 1 0 | grep -E 'retry 1|PASS|FAIL'
MOCK_STALE_AT=19 ./test_engine $G $S0 300 0 1 0 | grep -E 'retry 1|PASS|FAIL'
echo "== host_sbw_e fast + exact (holdout IDs)";  ./host_sbw_e $G mockuuid 250 "$O/h_fast" 940000 24 300 $S1 12 4 5 1 --exact --m 8 --pv 1
echo "== host_sbw_e spins + exact";              ./host_sbw_e $G mockuuid 250 "$O/h_spins" 940000 24 300 $S1 12 4 5 1 --exact --spins --m 8 --pv 1
echo "== host_sbw (command 6) on the same model"; ./host_sbw $G mockuuid 250 "$O/h_d" 940000 24 300 $S1 12 4 5 1 --exact --m 8 --pv 1
echo "== timing_sbw_e";                           ./timing_sbw_e $G mockuuid 250 "$O/timing.jsonl" 960000 8 $S0 12 4 5 200,400 --verify 3 --exact && wc -l "$O/timing.jsonl" && tail -2 "$O/timing.jsonl"
python3 - "$O" <<'PY'
import json, sys
o = sys.argv[1]
a = [json.loads(l) for l in open(o + '/h_fast/trials.jsonl')]; b = [json.loads(l) for l in open(o + '/h_spins/trials.jsonl')]; d = [json.loads(l) for l in open(o + '/h_d/trials.jsonl')]
same = all(x['id'] == y['id'] == z['id'] and x['cut'] == y['cut'] == z['cut'] and x['flips'] == y['flips'] == z['flips'] for x, y, z in zip(a, b, d))
spins_e = open(o + '/h_spins/spins.bin', 'rb').read(); spins_d = open(o + '/h_d/spins.bin', 'rb').read()
print('command 7 fast / command 7 spins / command 6: per-ID cut and flips identical:', same, '| spins.bin identical (command 7 verify vs command 6):', spins_e == spins_d)
t = [json.loads(l) for l in open(o + '/timing.jsonl')]
print('timing lines', len(t), 'verify lines', sum(1 for r in t if r.get('verify')), 'all cut_spins_ok', all(r.get('cut_spins_ok', True) for r in t), 'all exact', all(r.get('exact', True) for r in t))
sys.exit(0 if same and spins_e == spins_d else 1)
PY
