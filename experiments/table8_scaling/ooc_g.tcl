# One group (cluster of 16 spins) out of context at G groups in the system: area vs G for the scaling model (Table VIII).
# usage: vivado -mode batch -source ooc_g.tcl -tclargs G CH RTL OUTDIR
#   G groups, CH = 25 (as the image), RTL = hw/rtl/sbw_cluster.v of this repository, reports in OUTDIR/g<G>/
# Same options as the V80 image (BCAST_REG 1, PRECMP 1, SBW_PRIM); clock 4.0 ns; synthesis, opt, place, route (Vivado 2025.1).
set g [lindex $argv 0]; set ch [lindex $argv 1]; set rtl [lindex $argv 2]; set D [lindex $argv 3]
set o $D/g${g}; file mkdir $o
read_verilog [list $rtl]
synth_design -top sbw_cluster -part xcv80-lsva4737-2MHP-e-S -mode out_of_context -generic G=$g -generic CH=$ch -generic BCAST_REG=1 -generic PRECMP=1 -flatten_hierarchy rebuilt -verilog_define SBW_PRIM
create_clock -name clk -period 4.0 [get_ports clk]
report_utilization -file $o/util_synth.rpt
opt_design
place_design
route_design
report_utilization -file $o/util.rpt
report_timing_summary -file $o/timing.rpt -max_paths 5
puts "SBW_G g=$g ch=$ch WNS=[get_property SLACK [get_timing_paths -max_paths 1 -setup]]"
exit
