#!/usr/bin/env bash
# Board image of one of the two configurations on the AMD Alveo V80 (G groups x 16 spins, one flip per group and cycle; field
# latency 4 / 5: BCAST_REG 1, FAR_HUB 1). The configuration is chosen by CONFIG (environment):
#   CONFIG=1536 (default)  G 96, B 1, HW 13, XB 1   (genes and stocks)   floorplan pblocks_1536.xdc
#   CONFIG=688             G 43, B 6, HW 18, XB 7   (DNA)                floorplan pblocks_688.xdc
# The scripts that both configurations share with the K2000 image are used from hw/board/ and hw/hls/ at the top of the repository.
# Steps (STEPS, default "hls ooc board"):
#   hls    HLS data mover (../../../hw/hls/run_hls.sh): C simulation, synthesis, IP export, C/RTL co-simulation
#   ooc    one cluster of 16 spins with the configuration's G/B/HW/XB synthesized out of context at 3.0 ns (BCAST_REG 1, CH 25, PRECMP 1)
#          to an EDIF netlist and a black-box stub (BUILD_DIR/cluster_<CONFIG>_g<G>b<B>_bc1_ch25_pc1)
#   board  AVED block design with the mover (cell "snowball") and the RTL core (G/B/HW/XB of the configuration, FAR_HUB 1, PRECMP 1);
#          the G clusters are black boxes in synthesis and are filled from the EDIF before opt_design; floorplan
#          pblocks_<CONFIG>.xdc; post-route phys_opt; timing checks; AMC firmware; combined PDI and image manifest (logic UUID,
#          clock, file hashes); host program; hierarchical utilization of the routed design (util_flat.rpt, util_hier.rpt)
# The results of each step are checked whether or not the step runs in this call, so STEPS=board continues a BUILD_DIR whose
# hls and ooc steps passed. The netlist-mode core instantiates the cluster without parameters: the stub and EDIF of the ooc
# step are the configuration's cluster, and the stub's port widths are checked against G, HW and XB before the board step.
# usage: CONFIG=1536 build_image.sh 225      CONFIG=688 build_image.sh 200      (the clocks of the paper)
#   output BUILD_DIR/build/sbw<MHZ>fh1_c<CONFIG>/snowball_v80.pdi
# environment, required: XILINX_VIVADO, XILINX_VITIS (2025.1 installations), AVED_ROOT (AVED repository with
#   hw/amd_v80_gen5x8_25.1 and fw/AMC), BUILD_DIR (new or empty directory, or one whose hls/ooc steps passed)
# optional: STEPS, AMI_LIB (default /usr/local/lib/libami.a),
#   ARMR5_GCC_BIN (default $XILINX_VITIS/../gnu/armr5/lin/gcc-arm-none-eabi/bin)
# BUILD_DIR/results/build_image_exit_status is removed first and written when the call ends, whatever stops it (absent while
# it runs). Before each Vivado / Vitis run the script waits while a Vivado or Vitis HLS process of any user runs on the host
# (one build at a time), and before the board run also while less than 50 GiB of memory is available; it logs the blocking
# PIDs every 5 minutes and gives up after 12 hours (exit 4).
# The images take their problems from files at run time (hw/host/host_app.cpp), so the image manifest records no graph.
set -Eeuo pipefail
MHZ=${1:?usage: CONFIG=1536|688 build_image.sh MHZ}
: "${BUILD_DIR:?set BUILD_DIR to the build directory}"
mkdir -p "$BUILD_DIR"; T=$(cd "$BUILD_DIR" && pwd -P); mkdir -p "$T/results"
rm -f "$T/results/build_image_exit_status"
trap 'echo $? > "$T/results/build_image_exit_status"' EXIT
if [[ ! "$MHZ" =~ ^[0-9]+$ ]]; then echo "build_image.sh: MHZ must be a whole number of MHz, not '$MHZ'" >&2; exit 2; fi
: "${XILINX_VIVADO:?set XILINX_VIVADO to the Vivado 2025.1 installation}" "${XILINX_VITIS:?set XILINX_VITIS to the Vitis 2025.1 installation}"
: "${AVED_ROOT:?set AVED_ROOT to the AVED repository}"
test -x "$XILINX_VIVADO/bin/vivado"; test -s "$XILINX_VITIS/settings64.sh"
test -s "$AVED_ROOT/hw/amd_v80_gen5x8_25.1/src/bd/create_bd_design.tcl"; test -d "$AVED_ROOT/fw/AMC"
B=$(cd "$(dirname "$0")" && pwd); HW=$(cd "$B/.." && pwd); HW0=$(cd "$HW/../../hw" && pwd); B0="$HW0/board"
STEPS=${STEPS:-hls ooc board}
has() { [[ " $STEPS " == *" $1 "* ]]; }

# image geometry (hw/host/problem.hpp rules; the RTL's elaboration guard stops a build that breaks them) and names
CONFIG=${CONFIG:-1536}
case "$CONFIG" in
  1536) SBW_G=96; SBW_B=1; SBW_HW=13; SBW_XB=1 ;;
  688) SBW_G=43; SBW_B=6; SBW_HW=18; SBW_XB=7 ;;
  *) echo "build_image.sh: CONFIG must be 1536 or 688, not '$CONFIG'" >&2; exit 2 ;;
esac
FH=1; PC=1; TAG="sbw${MHZ}fh${FH}_c${CONFIG}"
CN="cluster_${CONFIG}_g${SBW_G}b${SBW_B}"; CL="${CN}_bc1_ch25_pc1"
PB="pblocks_${CONFIG}.xdc"
if has board && [[ ! -s "$B/$PB" ]]; then
  echo "build_image.sh: no floorplan $B/$PB" >&2
  exit 2
fi

mkdir -p "$T"/{src,build,data,results,scripts,logs,netlist,tmp,cache,config,state}
export XILINX_VITIS AVED_ROOT BUILD_DIR="$T" TASK_ROOT="$T" SBW_G SBW_B SBW_HW SBW_XB
export TMPDIR="$T/tmp" TMP="$T/tmp" TEMP="$T/tmp" XDG_CACHE_HOME="$T/cache" XDG_CONFIG_HOME="$T/config" XDG_STATE_HOME="$T/state" XDG_DATA_HOME="$T/state"
echo "build_image.sh: configuration $CONFIG (G $SBW_G, B $SBW_B, HW $SBW_HW, XB $SBW_XB), $MHZ MHz, tag $TAG, steps '$STEPS', BUILD_DIR $T"

wait_tools() {   # $1 = minimum MemAvailable in kB (0: no memory condition)
  local t0=$SECONDS last=-1 pids mem
  while :; do
    pids=$( { pgrep -x vivado || true; pgrep -f 'unwrapped/lnx64.o/(vivado|vitis_hls|vitis-run)' || true; } | sort -u | tr '\n' ' ')
    mem=$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)
    if [[ -z "${pids// }" ]] && (( mem >= $1 )); then return 0; fi
    if (( last < 0 || SECONDS - last >= 300 )); then
      echo "build_image.sh: $(date -u +%FT%TZ) waiting $(( (SECONDS - t0) / 60 )) min: Vivado / Vitis PIDs [ ${pids}] ($(ps -o pid=,user=,comm= -p "${pids// /,}0" 2>/dev/null | tr -s ' \n' ' ')), MemAvailable $mem kB (need $1)" >&2
      last=$SECONDS
    fi
    if (( SECONDS - t0 >= 43200 )); then
      echo "build_image.sh: $(date -u +%FT%TZ) gave up after 12 h waiting for other Vivado / Vitis runs (PIDs [ ${pids}]) or memory; nothing was started" >&2
      exit 4
    fi
    sleep 60
  done
}
# the netlist must be the configuration's cluster: a_in and d_in carry G, qs_p carries XB, esum carries HW (and with G the plane count B)
check_stub() {
  local s="$T/$CL/sbw_cluster_stub.v" p
  for p in "input [$((6*SBW_G-1)):0]a_in;" "input [$((SBW_G-1)):0]d_in;" "input [$((11+SBW_XB)):0]qs_p;" "output [$((SBW_HW+4)):0]esum;"; do
    grep -Fq "$p" "$s" || { echo "build_image.sh: $s does not declare '$p': not the cluster of configuration $CONFIG" >&2; exit 3; }
  done
}

# 1. HLS mover
if has hls; then wait_tools 0; bash "$HW0/hls/run_hls.sh"; fi
test "$(cat "$T/results/hls_sbw_exit_status")" = 0
test "$(cat "$T/results/cosim_sbw_exit_status")" = 0
grep -Fq '*** C/RTL co-simulation finished: PASS ***' "$T/logs/cosim_sbw.log"
test -s "$T/hls/solution/impl/ip/component.xml"

# 2. cluster netlist (out of context): the configuration's G/B/HW/XB, BCAST_REG 1, 3.0 ns, CH 25, PRECMP 1
if has ooc; then
  mkdir -p "$T/vtmp_ooc"; wait_tools 0
  ( set +u; source "$XILINX_VIVADO/settings64.sh"; set -u; cd "$T/vtmp_ooc"
    SBW_RTL_DIR="$HW/rtl" "$XILINX_VIVADO/bin/vivado" -mode batch -source "$B/ooc_cluster.tcl" -log "$T/logs/ooc_cluster.log" \
      -journal "$T/vtmp_ooc/ooc.jou" -tclargs 1 3.0 25 1 "$CN" "$SBW_G" "$SBW_B" "$SBW_HW" "$SBW_XB" )
  grep -E '^SBW_(STAGE|CLUSTER|UTIL)' "$T/logs/ooc_cluster.log" > "$T/logs/ooc_cluster.stages" || true
fi
test -s "$T/$CL/sbw_cluster.edf"; test -s "$T/$CL/sbw_cluster_stub.v"; check_stub
has board || exit 0

# 3. board image
export KERNEL_MHZ=$MHZ BOARD_TAG=$TAG NUM_ENGINES=1 SCA_VARIANT=sbw POST_ROUTE_OPT=1
export SNOWBALL_IP_REPO="$T/build/instrumented" INTEGRATE_TCL="$T/scripts/integrate_kernel.tcl" SBW_FAR_HUB=$FH SBW_PRECMP=$PC
export PBLOCK_XDC="$T/scripts/$PB" AMC_BUILD_ROOT="$T/build/amc" FIRMWARE_STATUS_FILE=results/firmware_exit_status
unset INCREMENTAL_DCP
test ! -e "$T/build/$TAG/prj.xpr"
ln -sfn "$T/hls" "$T/build/hls_sca_sbw"
cp "$B0"/{build_board.tcl,implement_board.tcl,finalize_board.tcl,record_kernel_clock.tcl,write_device_image_pre.tcl,check_timing_report.py} \
   "$B0"/{prepare_ip.py,build_firmware.sh,package_image.sh,report_utilization.tcl} "$B"/{image_manifest.py,integrate_kernel.tcl,"$PB"} "$T/scripts/"
# netlist-mode core: keep the parameterless cluster instantiation (the stub carries the port widths)
python3 - "$HW/rtl/sbw_core.v" "$T/src/sbw_core.v" <<'PY'
import re, sys
s = open(sys.argv[1]).read()
s, n = re.subn(r'`ifdef SBW_NETLIST\n(.*?)`else\n.*?`endif\n', r'\1', s, flags=re.S)
assert n == 1
open(sys.argv[2], 'w').write(s)
PY
cp "$HW/rtl/sbw_top.v" "$T/$CL/sbw_cluster_stub.v" "$T/src/"
cp "$T/$CL/sbw_cluster.edf" "$T/netlist/"
# implementation hook with the netlist path and the cluster count written in (the implementation run may not inherit this
# shell's environment)
sed -e "s#\$::env(SBW_CLUSTER_EDF)#$T/netlist/sbw_cluster.edf#" -e "s#\$::env(SBW_G)#$SBW_G#" "$B/fill_clusters.tcl" > "$T/scripts/fill_clusters.tcl"
grep -q "$T/netlist/sbw_cluster.edf" "$T/scripts/fill_clusters.tcl"; grep -q "^set sbw_g $SBW_G\$" "$T/scripts/fill_clusters.tcl"
if grep -q '::env' "$T/scripts/fill_clusters.tcl"; then echo "build_image.sh: fill_clusters.tcl still reads the environment" >&2; exit 3; fi
sha256sum "$T"/src/* "$T"/netlist/* "$HW/rtl/sbw_cluster.v" "$T/scripts/$PB" > "$T/results/sources.sha256"
printf '{"configuration": "%s", "G": %d, "B": %d, "HW": %d, "XB": %d, "requested_mhz": %d, "board_tag": "%s", "cluster_netlist": "%s", "floorplan": "%s", "far_hub": %d, "precmp": %d}\n' \
  "$CONFIG" "$SBW_G" "$SBW_B" "$SBW_HW" "$SBW_XB" "$MHZ" "$TAG" "$CL" "$PB" "$FH" "$PC" > "$T/results/${TAG}_image.json"
python3 "$T/scripts/prepare_ip.py"
bash "$HW/host/compile_hosts.sh" "$T"
cd "$T"
set +u; source "$XILINX_VIVADO/settings64.sh"; set -u
wait_tools 52428800
date -u +%FT%TZ > "$T/results/${TAG}.build_begin"
"$XILINX_VIVADO/bin/vivado" -mode batch -source "$T/scripts/build_board.tcl" -log "$T/logs/build_${TAG}.log" -journal "$T/logs/build_${TAG}.jou"
test -s "$T/build/$TAG/prj.runs/impl_1/top_wrapper.pdi"
printf '0\n' > "results/${TAG}_exit_status"
bash "$T/scripts/build_firmware.sh"
printf '0\n' > "$FIRMWARE_STATUS_FILE"
bash "$T/scripts/package_image.sh"
test -s "$T/build/$TAG/image_manifest.json"
date -u +%FT%TZ > "$T/results/${TAG}.build_end"
# resources of the routed design (after post-route phys_opt), flat and by hierarchy
dcp="$T/build/$TAG/prj.runs/impl_1/top_wrapper_postroute_physopt.dcp"; test -s "$dcp"
mkdir -p "$T/vtmp_util"
( cd "$T/vtmp_util"; "$XILINX_VIVADO/bin/vivado" -mode batch -source "$T/scripts/report_utilization.tcl" -log "$T/logs/util_${TAG}.log" \
    -journal "$T/vtmp_util/util.jou" -tclargs "$dcp" "$T/build/$TAG/util" )
test -s "$T/build/$TAG/util_hier.rpt"
echo "image: $T/build/$TAG/snowball_v80.pdi (manifest $T/build/$TAG/image_manifest.json)"
