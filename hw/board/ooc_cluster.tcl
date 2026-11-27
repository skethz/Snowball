# Out-of-context synthesis and implementation of one cluster: netlist for the bottom-up flow, local timing and area.
# usage: vivado -mode batch -source ooc_cluster.tcl -tclargs BCAST_REG PERIOD_NS CH PRECMP [NAME]   (output NAME_bc.._ch.._pc.., default cluster_m8)
# environment: SBW_RTL_DIR (hw/rtl), BUILD_DIR (the output directory is created there)
set bc [lindex $argv 0]; set per [lindex $argv 1]; set ch [lindex $argv 2]; set pc [lindex $argv 3]
set r $::env(BUILD_DIR); set cn cluster_m8; if {[llength $argv] > 4} { set cn [lindex $argv 4] }
set o $r/${cn}_bc${bc}_ch${ch}_pc${pc}; file mkdir $o
read_verilog [list $::env(SBW_RTL_DIR)/sbw_cluster.v]
synth_design -top sbw_cluster -part xcv80-lsva4737-2MHP-e-S -mode out_of_context -generic BCAST_REG=$bc -generic CH=$ch -generic PRECMP=$pc -flatten_hierarchy rebuilt -verilog_define SBW_PRIM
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
stage CF -to [get_cells -hier -filter {NAME =~ F_reg*}]
stage D -to [get_cells -hier -filter {NAME =~ *hs_reg* || NAME =~ *yp_r_reg* || NAME =~ *yn_r_reg*}]
puts "SBW_CLUSTER bc=$bc ch=$ch pc=$pc period=$per WNS=[get_property SLACK [get_timing_paths -max_paths 1 -setup]] LUT=[llength [get_cells -hier -filter {REF_NAME =~ LUT*}]] RAM=[llength [get_cells -hier -filter {REF_NAME =~ RAM*}]] DSP=[llength [get_cells -hier -filter {REF_NAME =~ DSP*}]]"
exit
