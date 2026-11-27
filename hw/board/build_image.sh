#!/usr/bin/env bash
# Board image of the Snowball engine on the AMD Alveo V80 (image e: 125 groups x 16 spins, one flip per group and cycle).
#   hls    HLS data mover (hw/hls/run_hls.sh): C simulation, synthesis, IP export, C/RTL co-simulation
#   ooc    one cluster of 16 spins synthesized out of context at 3.0 ns (BCAST_REG 1, CH 25, PRECMP 1) to an EDIF netlist
#   board  AVED block design with the mover (cell "snowball") and the RTL core (FAR_HUB 1, PRECMP 1); the 125 clusters are black
#          boxes in synthesis and are filled from the EDIF before opt_design; floorplan pblocks_sbw.xdc; post-route phys_opt;
#          timing gates; AMC firmware; combined PDI and image manifest (logic UUID, clock, file hashes); host programs
# usage: build_image.sh [MHZ]          (default 250, the image of the paper; output BUILD_DIR/build/sbw<MHZ>fh1e/snowball_v80.pdi)
# environment, required: XILINX_VIVADO, XILINX_VITIS (2025.1 installations), AVED_ROOT (AVED repository with
#   hw/amd_v80_gen5x8_25.1 and fw/AMC), BUILD_DIR (new or empty directory)
# optional: STEPS (default "hls ooc board"), GRAPH (default instances/WK2000_1.rud), AMI_LIB (default /usr/local/lib/libami.a),
#   ARMR5_GCC_BIN (default $XILINX_VITIS/../gnu/armr5/lin/gcc-arm-none-eabi/bin)
set -Eeuo pipefail
MHZ=${1:-250}; [[ "$MHZ" =~ ^[0-9]+$ ]]
: "${XILINX_VIVADO:?set XILINX_VIVADO to the Vivado 2025.1 installation}" "${XILINX_VITIS:?set XILINX_VITIS to the Vitis 2025.1 installation}"
: "${AVED_ROOT:?set AVED_ROOT to the AVED repository}" "${BUILD_DIR:?set BUILD_DIR to the build directory}"
test -x "$XILINX_VIVADO/bin/vivado"; test -s "$XILINX_VITIS/settings64.sh"
test -s "$AVED_ROOT/hw/amd_v80_gen5x8_25.1/src/bd/create_bd_design.tcl"; test -d "$AVED_ROOT/fw/AMC"
B=$(cd "$(dirname "$0")" && pwd); HW=$(cd "$B/.." && pwd); REPO=$(cd "$HW/.." && pwd)
GRAPH=${GRAPH:-$REPO/instances/WK2000_1.rud}; STEPS=${STEPS:-hls ooc board}
mkdir -p "$BUILD_DIR"; T=$(cd "$BUILD_DIR" && pwd -P)
FH=1; PC=1; TAG="sbw${MHZ}fh${FH}e"; CL=cluster_m8e_bc1_ch25_pc1
mkdir -p "$T"/{src,build,data,results,scripts,logs,netlist}
export XILINX_VITIS AVED_ROOT BUILD_DIR="$T" TASK_ROOT="$T"
trap 'echo $? > "$T/results/build_image_exit_status"' EXIT
has() { [[ " $STEPS " == *" $1 "* ]]; }

# 1. HLS mover
if has hls; then bash "$HW/hls/run_hls.sh"; fi
test "$(cat "$T/results/hls_sbw_exit_status")" = 0
test "$(cat "$T/results/cosim_sbw_exit_status")" = 0
grep -Fq '*** C/RTL co-simulation finished: PASS ***' "$T/logs/cosim_sbw.log"
test -s "$T/hls/solution/impl/ip/component.xml"

# 2. cluster netlist (out of context): BCAST_REG 1, 3.0 ns, CH 25, PRECMP 1
if has ooc; then
  mkdir -p "$T/vtmp_ooc"
  ( set +u; source "$XILINX_VIVADO/settings64.sh"; set -u; cd "$T/vtmp_ooc"
    SBW_RTL_DIR="$HW/rtl" "$XILINX_VIVADO/bin/vivado" -mode batch -source "$B/ooc_cluster.tcl" -log "$T/logs/ooc_cluster.log" \
      -journal "$T/vtmp_ooc/ooc.jou" -tclargs 1 3.0 25 1 cluster_m8e )
  grep -E 'SBW_STAGE|SBW_CLUSTER' "$T/logs/ooc_cluster.log" > "$T/logs/ooc_cluster.stages" || true
fi
test -s "$T/$CL/sbw_cluster.edf"; test -s "$T/$CL/sbw_cluster_stub.v"
has board || exit 0

# 3. board image
export KERNEL_MHZ=$MHZ BOARD_TAG=$TAG NUM_ENGINES=1 SCA_VARIANT=sbw POST_ROUTE_OPT=1
export SNOWBALL_IP_REPO="$T/build/instrumented" INTEGRATE_TCL="$T/scripts/integrate_kernel.tcl" SBW_FAR_HUB=$FH SBW_PRECMP=$PC
export PBLOCK_XDC="$T/scripts/pblocks_sbw.xdc" AMC_BUILD_ROOT="$T/build/amc" FIRMWARE_STATUS_FILE=results/firmware_exit_status
unset INCREMENTAL_DCP
test ! -e "$T/build/$TAG/prj.xpr"
ln -sfn "$T/hls" "$T/build/hls_sca_sbw"
cp "$B"/{build_board.tcl,implement_board.tcl,finalize_board.tcl,record_kernel_clock.tcl,write_device_image_pre.tcl,check_timing_report.py} \
   "$B"/{image_manifest.py,prepare_ip.py,build_firmware.sh,package_image.sh,integrate_kernel.tcl,pblocks_sbw.xdc} "$T/scripts/"
# netlist-mode core: keep the parameterless cluster instantiation
python3 - "$HW/rtl/sbw_core.v" "$T/src/sbw_core.v" <<'PY'
import re, sys
s = open(sys.argv[1]).read()
s, n = re.subn(r'`ifdef SBW_NETLIST\n(.*?)`else\n.*?`endif\n', r'\1', s, flags=re.S)
assert n == 1
open(sys.argv[2], 'w').write(s)
PY
cp "$HW/rtl/sbw_top.v" "$T/$CL/sbw_cluster_stub.v" "$T/src/"
cp "$T/$CL/sbw_cluster.edf" "$T/netlist/"
# implementation hook with the netlist path written in (the implementation run may not inherit this shell's environment)
sed "s#\$::env(SBW_CLUSTER_EDF)#$T/netlist/sbw_cluster.edf#" "$B/fill_clusters.tcl" > "$T/scripts/fill_clusters.tcl"
grep -q "$T/netlist/sbw_cluster.edf" "$T/scripts/fill_clusters.tcl"
sha256sum "$T"/src/* "$T"/netlist/* "$HW/rtl/sbw_cluster.v" > "$T/results/sources.sha256"
# packed graph: recorded (hashed) in the image manifest only
python3 "$B/pack_graph.py" "$GRAPH" "$T/data/K2000.bin"
python3 "$T/scripts/prepare_ip.py"
bash "$HW/host/compile_hosts.sh" "$T"
cd "$T"
set +u; source "$XILINX_VIVADO/settings64.sh"; set -u
"$XILINX_VIVADO/bin/vivado" -mode batch -source "$T/scripts/build_board.tcl" -log "$T/logs/build.log" -journal "$T/logs/build.jou"
test -s "$T/build/$TAG/prj.runs/impl_1/top_wrapper.pdi"
printf '0\n' > "results/${TAG}_exit_status"
bash "$T/scripts/build_firmware.sh"
printf '0\n' > "$FIRMWARE_STATUS_FILE"
bash "$T/scripts/package_image.sh"
test -s "$T/build/$TAG/image_manifest.json"
echo "image: $T/build/$TAG/snowball_v80.pdi (manifest $T/build/$TAG/image_manifest.json)"
