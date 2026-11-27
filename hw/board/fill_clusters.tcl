# Implementation hook (before opt_design): fill the 125 black-box clusters with the pre-synthesized netlist.
set sbw_edf $::env(SBW_CLUSTER_EDF)
set sbw_cells [get_cells -hier -filter {REF_NAME == sbw_cluster || ORIG_REF_NAME == sbw_cluster}]
puts "SBW_FILL cells=[llength $sbw_cells] from $sbw_edf"
if {[llength $sbw_cells] != 125} { error "expected 125 cluster cells" }
update_design -cells $sbw_cells -from_file $sbw_edf
set left [llength [get_cells -hier -filter {IS_BLACKBOX && (REF_NAME == sbw_cluster || ORIG_REF_NAME == sbw_cluster)}]]
puts "SBW_FILL remaining_blackboxes=$left ram=[llength [get_cells -hier -filter {REF_NAME == RAM64M8}]]"
if {$left != 0} { error "cluster black boxes were not filled" }
