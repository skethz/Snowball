# Settings shared by the V80 session scripts (sourced).
# environment: BIN (directory with host_sca_sbw_e, host_sca_timing_e and probe_uuid: BUILD_DIR/build of hw/board/build_image.sh),
#   MANIFEST (image manifest; default data/v80/image_manifest.json, the image of the paper; use the manifest of your own build),
#   GRAPH (default instances/WK2000_1.rud), BDF (PCIe address of the card, default 01:00.0; the hosts are compiled for 01:00.0,
#   for another address compile them with -DV80_BDF=\"bb:dd.f\")
# Programming the card is not part of these scripts. If another image is resident, program image e first (as root), e.g.
#   ami_tool cfgmem_program -d <BDF> -t primary -p 1 -i <BUILD_DIR>/build/sbw250fh1e/snowball_v80.pdi -y
# then wait about 30 s; if the card's BAR2 is not assigned afterwards (lspci -vv -s <BDF>), rescan the bus:
#   echo 1 > /sys/bus/pci/rescan
EXP=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd); REPO=$(cd "$EXP/../.." && pwd)
: "${BIN:?set BIN to the directory with the host programs (BUILD_DIR/build)}"
MANIFEST=${MANIFEST:-$REPO/data/v80/image_manifest.json}
GRAPH=${GRAPH:-$REPO/instances/WK2000_1.rud}
SCHED=${SCHED:-$REPO/data/v80/sched}
BDF=${BDF:-01:00.0}
GRAPH_SHA256=9ed615e5e18726914f12740b7f9bedb6b69676477ed5958fac42c8ab0c252ba7   # WK2000_1.rud
stamp() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*"; }
UU=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["logic_uuid"])' "$MANIFEST")
MHZ=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["clock"]["actual_mhz"])' "$MANIFEST")
test -s "$GRAPH"
[[ $(sha256sum "$GRAPH" | cut -d' ' -f1) == "$GRAPH_SHA256" ]] || { echo "unexpected graph file $GRAPH" >&2; exit 2; }
# the logic UUID of the resident image must be the one of the manifest
require_image() {
  local u
  u=$("$BIN/probe_uuid" "$BDF" | python3 -c 'import sys,json;print(json.load(sys.stdin)["logic_uuid"])')
  if [[ $u != "$UU" ]]; then
    echo "resident image $u, expected $UU: program the image first (see experiments/v80/common.sh)" >&2
    exit 2
  fi
}
