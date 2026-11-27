# C simulation, synthesis and IP export of the mover (called by run_hls.sh: SBW_HLS_SRC = this directory, BUILD_DIR = build directory).
set src $::env(SBW_HLS_SRC)
open_project $::env(BUILD_DIR)/hls
set_top sca_v80
add_files $src/sbw_mover.cpp -cflags "-std=c++14"
add_files -tb $src/testbench.cpp -cflags "-std=c++14"
open_solution solution -flow_target vitis
set_part xcv80-lsva4737-2MHP-e-S
create_clock -period 3.0 -name default
config_export -format ip_catalog -rtl verilog
csim_design -clean
csynth_design
export_design -format ip_catalog -rtl verilog
exit
