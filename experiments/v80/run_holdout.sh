#!/usr/bin/env bash
# Held-out runs of image e on the V80 (Table VI). The configuration of each mode is fixed by data/v80/holdout/selection.json
# (mode 0 = roulette wheel, RW: K 7000; mode 1 = random scan, RS: K 10000, M 8 proposals, odd-stride order).
#   1. bring-up: 16 trials per configuration (IDs 905000-905015) in verify mode (spins read), bit-exact against the CPU reference;
#   2. per mode: 1,024 held-out trials from ID 940000 on the fast path (trial ID in, flips/H/ID echo out), every trial checked
#      against the CPU reference (cut and flips), then the same IDs in verify mode (spins read, bit-exact, spins.bin written).
# Results: OUTDIR/holdout_rw, holdout_rs (fast path: trials.jsonl, summary.json), holdout_rw_spins, holdout_rs_spins (verify mode),
# bringup_*; TTS(0.99) with its interval: experiments/v80/tts_table.py OUTDIR/holdout_rw/trials.jsonl RW ...
# usage: run_holdout.sh OUTDIR     (environment: see common.sh; SELECTION overrides the selection file)
set -Eeuo pipefail
source "$(dirname "$0")/common.sh"
R=${1:?usage: run_holdout.sh OUTDIR}; SEL=${SELECTION:-$REPO/data/v80/holdout/selection.json}
LAT=4; LATF=5; HID=940000
H="$BIN/host_sca_sbw_e"
test ! -e "$R"; test -x "$H"; test -s "$SEL"; test -d "$SCHED"
mkdir -p "$R"
exec > >(tee -a "$R/session.log") 2>&1
cp "$SEL" "$R/selection.json"; cp "$MANIFEST" "$R/image_manifest.json"
sha256sum "$H" "$GRAPH" "$SEL" "$SCHED"/*.txt > "$R/inputs.sha256"
require_image
# run OUT ID0 TRIALS K SCHEDULE ED MODE [flags]
run() { local out=$1 id0=$2 n=$3 k=$4 sc=$5 ed=$6 mode=$7; shift 7
  "$H" "$GRAPH" "$UU" "$MHZ" "$out" "$id0" "$n" "$k" "$SCHED/$sc" "$ed" "$LAT" "$LATF" "$mode" --exact "$@"; }
stamp "Bring-up: graph load and 16 bit-exact trials per configuration (verify mode)"
run "$R/bringup_par" 905000 16 2000 bringup_par.txt 16 0 --spins
run "$R/bringup_rs" 905000 16 4000 bringup_rs.txt 40 1 --noload --spins
run "$R/bringup_rs8" 905000 16 4000 bringup_rs.txt 12 1 --noload --spins --m 8 --pv 1
stamp "Bring-up passed"
for mode in 0 1; do
  name=$([[ $mode == 0 ]] && echo rw || echo rs)
  read -r k sc ed mp pvr < <(python3 -c 'import json,sys;s=json.load(open(sys.argv[1]))[sys.argv[2]];print(s["K"],s["schedule"],s["ed"],s["mprop"],s["pvar"])' "$R/selection.json" "$mode")
  stamp "Holdout $name (mode $mode, fast path): K $k history $ed schedule $sc proposals $mp order $pvr, 1,024 starts from ID $HID"
  run "$R/holdout_$name" "$HID" 1024 "$k" "$sc" "$ed" "$mode" --noload --m "$mp" --pv "$pvr"
  stamp "Holdout $name (verify mode, spins read)"
  run "$R/holdout_${name}_spins" "$HID" 1024 "$k" "$sc" "$ed" "$mode" --noload --spins --m "$mp" --pv "$pvr"
done
stamp "Session complete"
