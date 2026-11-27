#!/usr/bin/env bash
# Compiles the V80 host programs against a finished build (its timer offsets from prepare_ip.py and the HLS register map):
#   build/host_sca_sbw       command-6 host (seeds written by the host); recorded in the image manifest
#   build/host_sca_sbw_e     host of the held-out runs (command 7: seeds generated on the card, compact result; --spins verify mode)
#   build/host_sca_timing_e  launch-timing program (timing sweep and power measurement)
#   build/probe_uuid         prints the logic UUID of the resident image
# usage: compile_hosts.sh BUILD_DIR
# environment: AVED_ROOT (AMI headers in sw/AMI/api/include), AMI_LIB (static AMI library, default /usr/local/lib/libami.a)
set -Eeuo pipefail
H=$(cd "$(dirname "$0")" && pwd); REPO=$(cd "$H/../.." && pwd)
T=$(cd "${1:?usage: compile_hosts.sh BUILD_DIR}" && pwd -P)
: "${AVED_ROOT:?set AVED_ROOT to the AVED repository}"
AMI_LIB=${AMI_LIB:-/usr/local/lib/libami.a}
AMI_INC="$AVED_ROOT/sw/AMI/api/include"
test -s "$AMI_INC/ami.h"; test -s "$AMI_LIB"; test -s "$REPO/model/sbw_ref.hpp"
test -s "$T/build/sca_timer_offsets_sbw.h"
driver=$(find "$T/hls/solution/impl/misc/drivers" -name xsca_v80_hw.h -print -quit); test -n "$driver"
for p in "host_sbw host_sca_sbw" "host_sbw_e host_sca_sbw_e" "timing_sbw_e host_sca_timing_e"; do set -- $p
  g++ -O3 -mpopcnt -std=c++17 -include "$T/build/sca_timer_offsets_sbw.h" \
    -I"$(dirname "$driver")" -I"$H" -I"$REPO/model" -I"$AMI_INC" "$H/$1.cpp" "$AMI_LIB" -pthread -o "$T/build/$2"
done
g++ -O2 -std=c++17 -I"$AMI_INC" "$H/probe_uuid.cpp" "$AMI_LIB" -pthread -o "$T/build/probe_uuid"
mkdir -p "$T/results"
sha256sum "$T"/build/{host_sca_sbw,host_sca_sbw_e,host_sca_timing_e,probe_uuid} "$H"/{host_sbw.cpp,host_sbw_e.cpp,timing_sbw_e.cpp,sbw_e_host.hpp,sbw_beats.hpp,v80_device.hpp} \
  "$REPO/model/sbw_ref.hpp" > "$T/results/hosts.sha256"
echo "hosts compiled in $T/build"
