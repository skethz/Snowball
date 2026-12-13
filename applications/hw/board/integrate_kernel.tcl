# Snowball-W: one HLS mover (cell "snowball") plus the RTL core as a module reference, in the AVED V80 block design.
current_bd_instance /
set kernel_mhz $::env(KERNEL_MHZ)
set_property CONFIG.CLKOUT_REQUESTED_OUT_FREQUENCY "$kernel_mhz,[expr {2*$kernel_mhz}]" [get_bd_cells clock_reset/usr_clk_wiz]
set n snowball
create_bd_cell -type ip -vlnv xilinx.com:hls:sca_v80:1.0 $n
connect_bd_net [get_bd_pins clock_reset/clk_usr_0] [get_bd_pins $n/ap_clk]
connect_bd_net [get_bd_pins clock_reset/resetn_usr_0_periph] [get_bd_pins $n/ap_rst_n]
# The cluster is a pre-synthesized netlist: a black-box stub in synthesis; the implementation run fills the G instances
# from the EDIF before opt_design (a module reference may not contain an EDIF source).
add_files -norecurse [list $root/src/sbw_core.v $root/src/sbw_top.v $root/src/sbw_cluster_stub.v]
add_files -fileset utils_1 -norecurse $root/scripts/fill_clusters.tcl
set_property STEPS.OPT_DESIGN.TCL.PRE [get_files *fill_clusters.tcl] [get_runs impl_1]
update_compile_order -fileset sources_1
create_bd_cell -type module -reference sbw_top core
# image geometry (build_image.sh exports SBW_G/B/HW/XB of CONFIG); it must equal the netlist's, whose stub build_image.sh checks
set_property -dict [list CONFIG.G $::env(SBW_G) CONFIG.B $::env(SBW_B) CONFIG.HW $::env(SBW_HW) CONFIG.XB $::env(SBW_XB) \
    CONFIG.FAR_HUB $::env(SBW_FAR_HUB) CONFIG.PRECMP $::env(SBW_PRECMP)] [get_bd_cells core]
foreach {k v} [list G $::env(SBW_G) B $::env(SBW_B) HW $::env(SBW_HW) XB $::env(SBW_XB)] {
    if {[get_property CONFIG.$k [get_bd_cells core]] != $v} { error "core CONFIG.$k is [get_property CONFIG.$k [get_bd_cells core]], expected $v" }
}
connect_bd_net [get_bd_pins clock_reset/clk_usr_0] [get_bd_pins core/clk]
connect_bd_net [get_bd_pins clock_reset/resetn_usr_0_periph] [get_bd_pins core/rst_n]
connect_bd_intf_net [get_bd_intf_pins $n/to_core] [get_bd_intf_pins core/s_axis]
connect_bd_intf_net [get_bd_intf_pins core/m_axis] [get_bd_intf_pins $n/from_core]
set_property CONFIG.NUM_MI 5 [get_bd_cells base_logic/pcie_slr0_mgmt_sc]
current_bd_instance /base_logic
create_bd_intf_pin -mode Master -vlnv xilinx.com:interface:aximm_rtl:1.0 m_axi_snowball_ctrl
connect_bd_intf_net [get_bd_intf_pins pcie_slr0_mgmt_sc/M04_AXI] [get_bd_intf_pins m_axi_snowball_ctrl]
current_bd_instance /
set ctrl_sc [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect snowball_ctrl_sc]
set_property -dict [list CONFIG.NUM_SI 1 CONFIG.NUM_MI 1 CONFIG.NUM_CLKS 2] $ctrl_sc
connect_bd_intf_net [get_bd_intf_pins base_logic/m_axi_snowball_ctrl] [get_bd_intf_pins snowball_ctrl_sc/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins snowball_ctrl_sc/M00_AXI] [get_bd_intf_pins $n/s_axi_control]
connect_bd_net [get_bd_pins cips/pl0_ref_clk] [get_bd_pins snowball_ctrl_sc/aclk]
connect_bd_net [get_bd_pins clock_reset/clk_usr_0] [get_bd_pins snowball_ctrl_sc/aclk1]
connect_bd_net [get_bd_pins clock_reset/resetn_pl_ic] [get_bd_pins snowball_ctrl_sc/aresetn]
set mem_sc [create_bd_cell -type ip -vlnv xilinx.com:ip:smartconnect snowball_mem_sc]
set_property -dict [list CONFIG.NUM_SI 2 CONFIG.NUM_MI 1 CONFIG.NUM_CLKS 1] $mem_sc
connect_bd_intf_net [get_bd_intf_pins $n/m_axi_gmem0] [get_bd_intf_pins snowball_mem_sc/S00_AXI]
connect_bd_intf_net [get_bd_intf_pins $n/m_axi_gmem1] [get_bd_intf_pins snowball_mem_sc/S01_AXI]
connect_bd_net [get_bd_pins clock_reset/clk_usr_0] [get_bd_pins snowball_mem_sc/aclk]
connect_bd_net [get_bd_pins clock_reset/resetn_usr_0_ic] [get_bd_pins snowball_mem_sc/aresetn]
set_property -dict [list CONFIG.NUM_SI 5 CONFIG.NUM_CLKS 6] [get_bd_cells axi_noc_cips]
set_property -dict [list CONFIG.DATA_WIDTH 512 CONFIG.CATEGORY pl \
    CONFIG.CONNECTIONS {HBM0_PORT0 {read_bw {2000} write_bw {500} read_avg_burst {16} write_avg_burst {16}}} \
    ] [get_bd_intf_pins axi_noc_cips/S04_AXI]
set_property CONFIG.ASSOCIATED_BUSIF S04_AXI [get_bd_pins axi_noc_cips/aclk5]
connect_bd_intf_net [get_bd_intf_pins snowball_mem_sc/M00_AXI] [get_bd_intf_pins axi_noc_cips/S04_AXI]
connect_bd_net [get_bd_pins clock_reset/clk_usr_0] [get_bd_pins axi_noc_cips/aclk5]
set cpm [get_property CONFIG.CPM_CONFIG [get_bd_cells cips]]
foreach {key value} {
    CPM_PCIE1_PF0_BAR2_QDMA_ENABLED 1
    CPM_PCIE1_PF0_BAR2_QDMA_64BIT 1
    CPM_PCIE1_PF0_BAR2_QDMA_PREFETCHABLE 1
    CPM_PCIE1_PF0_BAR2_QDMA_SCALE Megabytes
    CPM_PCIE1_PF0_BAR2_QDMA_SIZE 16
    CPM_PCIE1_PF0_BAR2_QDMA_TYPE AXI_Bridge_Master
    CPM_PCIE1_PF0_PCIEBAR2AXIBAR_QDMA_2 0x0000004000000000
} {dict set cpm $key $value}
set_property CONFIG.CPM_CONFIG $cpm [get_bd_cells cips]
foreach master {cips/CPM_PCIE_NOC_0 cips/CPM_PCIE_NOC_1} {
    assign_bd_address -offset 0x020101100000 -range 0x00001000 \
        -target_address_space [get_bd_addr_spaces $master] [get_bd_addr_segs $n/s_axi_control/Reg] -force
}
foreach g {gmem0 gmem1} {
    assign_bd_address -offset 0x004000000000 -range 0x40000000 \
        -target_address_space [get_bd_addr_spaces $n/Data_m_axi_$g] [get_bd_addr_segs axi_noc_cips/S04_AXI/HBM0_PC0] -force
}
