#!/usr/bin/env bash
# Compiles the host program of the two configurations against a finished build (its timer offsets from prepare_ip.py and the HLS
# register map):
#   build/host_app       problem files in, result files out (host_app.cpp); reads hw/host/images.json of this tree at run time
#                        ($SBW_IMAGES overrides)
#   build/probe_uuid     prints the logic UUID of the resident image
# usage: compile_hosts.sh BUILD_DIR
# environment: AVED_ROOT (AMI headers in sw/AMI/api/include), AMI_LIB (static AMI library, default /usr/local/lib/libami.a)
set -Eeuo pipefail
H=$(cd "$(dirname "$0")" && pwd); TOP=$(cd "$H/../../.." && pwd); H0="$TOP/hw/host"
T=$(cd "${1:?usage: compile_hosts.sh BUILD_DIR}" && pwd -P)
: "${AVED_ROOT:?set AVED_ROOT to the AVED repository}"
AMI_LIB=${AMI_LIB:-/usr/local/lib/libami.a}
AMI_INC="$AVED_ROOT/sw/AMI/api/include"
test -s "$AMI_INC/ami.h"; test -s "$AMI_LIB"; test -s "$TOP/model/sbw_ref.hpp"
test -s "$T/build/sca_timer_offsets_sbw.h"
driver=$(find "$T/hls/solution/impl/misc/drivers" -name xsca_v80_hw.h -print -quit); test -n "$driver"
g++ -O3 -mpopcnt -std=c++17 -include "$T/build/sca_timer_offsets_sbw.h" -DAPP_IMAGES_JSON="\"$H/images.json\"" \
  -I"$(dirname "$driver")" -I"$H" -I"$H0" -I"$TOP/model" -I"$AMI_INC" "$H/host_app.cpp" "$AMI_LIB" -pthread -o "$T/build/host_app"
g++ -O2 -std=c++17 -I"$AMI_INC" "$H0/probe_uuid.cpp" "$AMI_LIB" -pthread -o "$T/build/probe_uuid"
mkdir -p "$T/results"
sha256sum "$T"/build/{host_app,probe_uuid} "$H"/{host_app.cpp,app_beats.hpp,problem.hpp,sha256.hpp,images.json} "$H0/v80_device.hpp" "$TOP/model/sbw_ref.hpp" \
  > "$T/results/hosts.sha256"
echo "hosts compiled in $T/build"
