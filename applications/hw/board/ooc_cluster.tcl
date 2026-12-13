# Out-of-context synthesis and implementation of one cluster: netlist for the bottom-up flow, local timing and area.
# usage: vivado -mode batch -source ooc_cluster.tcl -tclargs BCAST_REG PERIOD_NS CH PRECMP NAME G B HW XB
#   output BUILD_DIR/NAME_bc<BCAST_REG>_ch<CH>_pc<PRECMP>: sbw_cluster.{edf,dcp}, sbw_cluster_stub.v (black box with the
#   configuration's port widths), util_synth.rpt, util.rpt, timing.rpt, paths.rpt (build_image.sh: NAME = cluster_<CONFIG>_g<G>b<B>)
# environment: SBW_RTL_DIR (hw/rtl), BUILD_DIR (the output directory is created there)
# Printed: SBW_STAGE lines (worst path into stage A r1/spin, stage C p_ch from the a_l copies, stage D hs/yp_r/yn_r), one
# SBW_CLUSTER line (WNS; LUT_cells / RAM_cells / DSP_cells are netlist cell counts that include macro sub-primitives, not
# resources; RAM64M8 is the coupling-cell count) and one SBW_UTIL line (post-route CLB LUTs, LUTRAM, registers, DSP, SLICEs).
if {[llength $argv] != 9} { error "usage: -tclargs BCAST_REG PERIOD_NS CH PRECMP NAME G B HW XB" }
lassign $argv bc per ch pc cn g b hw xb
set r $::env(BUILD_DIR)
set o $r/${cn}_bc${bc}_ch${ch}_pc${pc}; file mkdir $o
read_verilog [list $::env(SBW_RTL_DIR)/sbw_cluster.v]
synth_design -top sbw_cluster -part xcv80-lsva4737-2MHP-e-S -mode out_of_context -generic G=$g -generic B=$b -generic HW=$hw -generic XB=$xb \
    -generic BCAST_REG=$bc -generic CH=$ch -generic PRECMP=$pc -flatten_hierarchy rebuilt -verilog_define SBW_PRIM
create_clock -name clk -period $per [get_ports clk]
report_utilization -file $o/util_synth.rpt
write_checkpoint -force $o/sbw_cluster.dcp
write_edif -force $o/sbw_cluster.edf
write_verilog -force -mode synth_stub $o/sbw_cluster_stub.v
opt_design
place_design
phys_opt_design
route_design
report_utilization -file $o/util.rpt
report_timing_summary -file $o/timing.rpt -max_paths 10
report_timing -max_paths 12 -nworst 1 -unique_pins -file $o/paths.rpt
proc stage {name args} { set p [get_timing_paths -max_paths 1 -setup {*}$args]; if {[llength $p]} { puts "SBW_STAGE $name slack=[get_property SLACK $p] levels=[get_property LOGIC_LEVELS $p] delay=[get_property DATAPATH_DELAY $p]" } }
stage A -to [get_cells -hier -filter {NAME =~ r1_reg* || NAME =~ spin_reg*}]
stage C -from [get_cells -hier -filter {NAME =~ *a_l_reg*}] -to [get_cells -hier -filter {NAME =~ *p_ch_reg*}]
stage D -to [get_cells -hier -filter {NAME =~ *hs_reg* || NAME =~ *yp_r_reg* || NAME =~ *yn_r_reg*}]
puts "SBW_CLUSTER G=$g B=$b HW=$hw XB=$xb bc=$bc ch=$ch pc=$pc period=$per WNS=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] LUT_cells=[llength [get_cells -hier -filter {REF_NAME =~ LUT*}]] RAM_cells=[llength [get_cells -hier -filter {REF_NAME =~ RAM*}]] RAM64M8=[llength [get_cells -hier -filter {REF_NAME == RAM64M8}]] DSP_cells=[llength [get_cells -hier -filter {REF_NAME =~ DSP*}]]"
set u [report_utilization -return_string]
proc unum {u label} { if {[regexp -line "^\\|\\s*${label}\\s*\\|\\s*(\[0-9.\]+)\\s*\\|" $u -> v]} { return $v }; return NA }
puts "SBW_UTIL CLB_LUTs=[unum $u {CLB LUTs}] LUT_logic=[unum $u {LUT as Logic}] LUTRAM=[unum $u {LUT as Distributed RAM}] SRL=[unum $u {LUT as Shift Register}] FF=[unum $u {CLB Registers}] DSP=[unum $u {DSP Slices}] SLICE=[unum $u SLICE] SLICEL=[unum $u SLICEL] SLICEM=[unum $u SLICEM]"
exit
