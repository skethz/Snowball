# C/RTL co-simulation of the exported mover (called by run_hls.sh after build.tcl).
open_project $::env(BUILD_DIR)/hls
open_solution solution -flow_target vitis
cosim_design -rtl verilog -trace_level none
exit
