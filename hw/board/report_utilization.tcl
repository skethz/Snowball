# Hierarchical utilization of an implemented image (for the resource table of the paper).
# usage: vivado -mode batch -source report_utilization.tcl -tclargs ROUTED_DCP OUTPREFIX
#   ROUTED_DCP: the last checkpoint of BUILD_DIR/build/sbw250fh1e/prj.runs/impl_1 (after post-route phys_opt);
#   writes OUTPREFIX_flat.rpt and OUTPREFIX_hier.rpt
lassign $argv dcp pre
open_checkpoint $dcp
report_utilization -file ${pre}_flat.rpt
report_utilization -hierarchical -hierarchical_depth 5 -file ${pre}_hier.rpt
