# Implementation hook (before opt_design): fill the G black-box clusters of the image with the pre-synthesized netlist.
# build_image.sh writes the netlist path and G (SBW_CLUSTER_EDF, SBW_G) into its copy.
set sbw_edf $::env(SBW_CLUSTER_EDF)
set sbw_g $::env(SBW_G)
set sbw_cells [get_cells -hier -filter {REF_NAME == sbw_cluster || ORIG_REF_NAME == sbw_cluster}]
puts "SBW_FILL cells=[llength $sbw_cells] expected=$sbw_g from $sbw_edf"
if {[llength $sbw_cells] != $sbw_g} { error "expected $sbw_g cluster cells, found [llength $sbw_cells]" }
update_design -cells $sbw_cells -from_file $sbw_edf
set left [llength [get_cells -hier -filter {IS_BLACKBOX && (REF_NAME == sbw_cluster || ORIG_REF_NAME == sbw_cluster)}]]
puts "SBW_FILL remaining_blackboxes=$left ram=[llength [get_cells -hier -filter {REF_NAME == RAM64M8}]]"
if {$left != 0} { error "cluster black boxes were not filled" }
