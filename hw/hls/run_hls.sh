#!/usr/bin/env bash
# HLS C simulation, synthesis, IP export and C/RTL co-simulation of the data mover (Vitis 2025.1). The project is BUILD_DIR/hls;
# logs and exit codes go where the board flow (hw/board/build_image.sh, prepare_ip.py) expects them.
# usage: run_hls.sh     environment: XILINX_VITIS (Vitis 2025.1 installation), BUILD_DIR
set -Eeuo pipefail
: "${XILINX_VITIS:?set XILINX_VITIS to the Vitis 2025.1 installation}" "${BUILD_DIR:?set BUILD_DIR}"
export SBW_HLS_SRC=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$BUILD_DIR"; export BUILD_DIR=$(cd "$BUILD_DIR" && pwd -P)
mkdir -p "$BUILD_DIR"/{logs,results}; cd "$BUILD_DIR"
stage=hls; trap 'echo $? > "$BUILD_DIR/results/${stage}_sbw_exit_status"' EXIT
set +u; source "$XILINX_VITIS/settings64.sh"; set -u; ulimit -s unlimited
"$XILINX_VITIS/bin/vitis-run" --mode hls --tcl "$SBW_HLS_SRC/build.tcl" > logs/hls_build.log 2>&1
test -s hls/solution/impl/ip/component.xml; grep -q 'CSim done with 0 errors' logs/hls_build.log; echo 0 > results/hls_sbw_exit_status
stage=cosim
"$XILINX_VITIS/bin/vitis-run" --mode hls --tcl "$SBW_HLS_SRC/cosim.tcl" > logs/cosim_sbw.log 2>&1
grep -Fq '*** C/RTL co-simulation finished: PASS ***' logs/cosim_sbw.log
