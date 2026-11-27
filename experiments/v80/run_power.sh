#!/usr/bin/env bash
# Board power of image e from the V80 sensors (ami_tool sensors, read through the AMC) while the engine is idle and while it runs
# back to back as in the TTS measurement (fast path, host loop of host_sca_timing_e) (Table VII):
#   e_idle0  image e idle, 30 s
#   rw_load  RW (K 7000, schedule p_K7000_l3.2_T28, history 12): 700,000 back-to-back fast-path runs from ID 970000000
#   e_idle1  idle, 20 s
#   rs_load  RS (K 10000, M 8, odd stride, schedule r_m8s1_K10000_T35_q5_l2.4_ed12): 500,000 runs from ID 971000000
#   e_idle2  idle, 20 s
# Each sample is one `ami_tool sensors` call written to its own file samples/<phase>/<start time in s since epoch>.json (the tool
# prints its table text: -f json without -o only gives a warning on stderr). Phase times go to phases.jsonl, run counts and times
# of the load phases to runs_summary.jsonl, the per-run records to rw_runs.jsonl.gz and rs_runs.jsonl.gz.
# Analysis: experiments/v80/analyze_power.py OUTDIR
# usage: run_power.sh OUTDIR     (environment: see common.sh; AMI_TOOL, default ami_tool)
set -Eeuo pipefail
source "$(dirname "$0")/common.sh"
R=${1:?usage: run_power.sh OUTDIR}; AMI=${AMI_TOOL:-ami_tool}
H="$BIN/host_sca_timing_e"; SRW="$SCHED/p_K7000_l3.2_T28.txt"; SRS="$SCHED/r_m8s1_K10000_T35_q5_l2.4_ed12.txt"
test ! -e "$R"; test -x "$H"; test -s "$SRW"; test -s "$SRS"
mkdir -p "$R"
exec > >(tee -a "$R/session.log") 2>&1
sha256sum "$H" "$GRAPH" "$SRW" "$SRS" > "$R/inputs.sha256"
require_image
SPID=
sampler_start() {  # phase
  mkdir -p "$R/samples/$1"
  ( while :; do t=$(date +%s.%N); "$AMI" sensors -d "$BDF" -f json > "$R/samples/$1/$t.json" 2>/dev/null || rm -f "$R/samples/$1/$t.json"; sleep 0.3; done ) &
  SPID=$!
  echo "{\"phase\":\"$1\",\"start\":$(date +%s.%N)}" >> "$R/phases.jsonl"
}
sampler_stop() {  # phase
  echo "{\"phase\":\"$1\",\"end\":$(date +%s.%N)}" >> "$R/phases.jsonl"
  if [[ -n $SPID ]]; then kill "$SPID" 2>/dev/null || true; wait "$SPID" 2>/dev/null || true; SPID=; fi
}
trap 'if [[ -n $SPID ]]; then kill "$SPID" 2>/dev/null || true; fi' EXIT
idle_phase() { sampler_start "$1"; sleep "$2"; sampler_stop "$1"; stamp "$1: $(ls "$R/samples/$1" | wc -l) samples"; }
load_phase() {  # phase out id0 trials K sched mode [options]
  local ph=$1 out=$2 id0=$3 n=$4 k=$5 sc=$6 mode=$7; shift 7
  sampler_start "$ph"
  echo "{\"phase\":\"$ph\",\"host_start\":$(date +%s.%N)}" >> "$R/phases.jsonl"
  "$H" "$GRAPH" "$UU" "$MHZ" "$out" "$id0" "$n" "$sc" 12 4 5 "$k" --verify 0 --mode "$mode" "$@" || { sampler_stop "$ph"; return 1; }
  echo "{\"phase\":\"$ph\",\"host_end\":$(date +%s.%N)}" >> "$R/phases.jsonl"
  sampler_stop "$ph"
  python3 - "$out" "$ph" >> "$R/runs_summary.jsonl" <<'PY'
import json, sys
n = 0; tot = dev = 0.0; ok = 0; graph = None
for l in open(sys.argv[1]):
    r = json.loads(l)
    if r['phase'] == 'graph': graph = r; continue
    n += 1; tot += r['total_us']; dev += r['device_us']; ok += r['cut'] >= 33000
print(json.dumps({'phase': sys.argv[2], 'runs': n, 'sum_total_us': round(tot, 1), 'mean_total_us': round(tot / n, 4),
                  'mean_device_us': round(dev / n, 4), 'successes': ok, 'graph_us': graph and graph['total_us']}))
PY
  gzip "$out"
  stamp "$ph: $(tail -1 "$R/runs_summary.jsonl"), $(ls "$R/samples/$ph" | wc -l) samples"
}
"$AMI" sensors -d "$BDF" -v > "$R/sensors_table_start.txt" 2>&1 || true
idle_phase e_idle0 30
stamp "RW load: 700,000 fast-path runs, K 7000"
load_phase rw_load "$R/rw_runs.jsonl" 970000000 700000 7000 "$SRW" 0
idle_phase e_idle1 20
stamp "RS load: 500,000 fast-path runs, K 10000, M 8"
load_phase rs_load "$R/rs_runs.jsonl" 971000000 500000 10000 "$SRS" 1 --m 8 --pv 1
idle_phase e_idle2 20
"$AMI" sensors -d "$BDF" -v > "$R/sensors_table_end.txt" 2>&1 || true
stamp "Power measurement done"
