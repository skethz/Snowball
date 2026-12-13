#!/usr/bin/env bash
# Builds host_app against a software model of the V80 (mock_ami.cpp) and runs it on problem files from app_gen; no board, no AMI
# library needed. Every run's spins, flips, H and fallback flag must equal app_gen's expectation (the model at the geometry of the
# configuration through model/sbm_lib.cpp):
#   mock1536  G 96, n 1,316: four copies of a sparse 329-spin +-1/0 problem with a local field, 8 IDs (and again with a stale
#             command beat: one ID-echo retry)
#   mock688   G 43, n 688, B 6: w uniform in -63..63 with half zeros, 8 IDs
#   fault     an ID whose generated seed k < 17*96 is zero: fallback 1 (command 6) and the model result
#   refuse    a G 43 problem against UUID mock-1536 (and an unknown UUID, and a card UUID other than the argument): exit 3, no AMI
#             write
# usage: applications/hw/host/mock/run_mock_test.sh [OUTDIR]     (default: $TMPDIR/snowball_app_mock)
set -e
M=$(cd "$(dirname "$0")" && pwd); H=$(cd "$M/.." && pwd); APP=$(cd "$H/../.." && pwd); TOP=$(cd "$APP/.." && pwd); M0=$TOP/hw/host/mock
O=${1:-${TMPDIR:-/tmp}/snowball_app_mock}; rm -rf "$O"; mkdir -p "$O"
CXX="${CXX:-g++} -O2 -std=c++17 -Wall -include $M0/sca_timer_offsets_sbw.h -I$M0 -I$H -I$TOP/hw/host -I$APP/model -I$TOP/model -DAPP_IMAGES_JSON=\"$H/images.json\""
$CXX $H/host_app.cpp $M/mock_ami.cpp -o "$O/host_app" -pthread
$CXX $APP/hw/sim/app_gen.cpp -o "$O/app_gen" -pthread
S1=$TOP/data/v80/sched/r_m8s1_K10000_T35_q5_l2.4_ed12.txt; test -s "$S1"
A=$O/jobs; mkdir -p "$A"/{mock1536,mock1536_stale,mock688,fault,refuse}; cd "$O"
./app_gen --make mock1536 $S1 "$A/mock1536/mock1536.prob"
cp "$A/mock1536/mock1536.prob" "$A/mock1536_stale/mock1536.prob"
./app_gen --make mock688 $S1 "$A/mock688/mock688.prob"
./app_gen --make fault $S1 "$A/fault/fault.prob"
./app_gen --make mock688 $S1 "$A/refuse/mock688.prob"
# app_case NAME UUID [VAR=VALUE ...]: host_app on the job directory $A/NAME (card = UUID), then each .res against app_gen
app_case() {
    local name=$1 uuid=$2 rc=0; shift 2
    echo "== host_app $name on $uuid $*"
    env MOCK_UUID=$uuid "$@" ./host_app $uuid "$A/$name" > "$A/$name.log" || rc=$?
    for p in "$A/$name"/*.prob; do
        [ $rc = 0 ] || break
        ./app_gen "$p" "${p%.prob}_gen" > "${p%.prob}_gen.log" || rc=$?
        [ $rc = 0 ] || break
        ./app_gen --compare "${p%.prob}_gen/expect.res" "${p%.prob}.res" >> "$A/$name.log" || rc=$?
    done
    cat "$A/$name.log"
    [ $rc = 0 ] || { echo "FAIL: $name (exit $rc)"; exit 1; }
}
app_case mock1536 mock-1536
app_case mock1536_stale mock-1536 MOCK_STALE_AT=3
grep -q '"echo_retries":1' "$A/mock1536_stale.log" || { echo "FAIL: the stale command beat did not cause one ID-echo retry"; exit 1; }
app_case mock688 mock-688
app_case fault mock-1536
grep -q 'fallbacks 1' "$A/fault.log" && grep -q '"fallbacks":1' "$A/fault.log" || { echo "FAIL: fault case without exactly one fallback"; exit 1; }
# refuse_case LABEL ARG_UUID CARD_UUID: host_app must exit 3 without any AMI write
refuse_case() {
    local rc=0
    MOCK_UUID=$3 MOCK_COUNTS="$A/refuse/counts_$1.txt" ./host_app $2 "$A/refuse" > "$A/refuse/out_$1.txt" 2>&1 || rc=$?
    local wr; wr=$(awk '{print $2}' "$A/refuse/counts_$1.txt" 2>/dev/null || true)
    echo "refuse $1: exit $rc, AMI writes ${wr:-?} | $(tail -1 "$A/refuse/out_$1.txt")"
    [ "$rc" = 3 ] && [ "$wr" = 0 ] && ! ls "$A/refuse"/*.res >/dev/null 2>&1 || { echo "FAIL: refuse $1"; exit 1; }
}
echo "== host_app refusals (exit 3, no AMI write)"
refuse_case wrong_image mock-1536 mock-1536
refuse_case unknown_uuid not-an-image mock-1536
refuse_case card_uuid mock-688 mock-1536
echo "== host_app on both configurations: PASS"
