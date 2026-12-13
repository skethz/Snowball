# Floorplan of the 688-spin configuration (G 43, B 6): groups 0..21 (pb_sbw_lo) in SLR2, groups 22..42 (pb_sbw_hi) in SLR1,
# GH = (G + 1) / 2 = 22. The far hub (FAR_HUB 1) gives every address that crosses the halves one more register, so each half sits
# in its own SLR: all of SLR1 (X0Y5:X9Y7) and every SLR2 row with CLBs (X0Y8:X9Y10; row Y11 has none). The hub registers stay
# unconstrained. The larger half (22 clusters, odd G) goes into the larger SLR2; the core treats the halves alike, so the order
# changes the placement only.
# Capacity (V80 site counts: SLR2 53,360 SLICEM / 853,760 LUT / 106,720 slices / 5,112 DSP; SLR1 51,264 / 820,224 / 102,528 /
# 5,184). One cluster out of context at 3.0 ns, post-route: 25,179 LUTs = 14,379 logic + 10,752 LUTRAM + 48 SRL, 5,677 FFs,
# 16 DSPs, 4,070 slices of which 2,075 SLICEM:
#   coupling cells 16 spins x 2B ceil(G/7) = 16 x 12 x 7 = 1,344 RAM64M8 per cluster, one whole SLICEM each: 22 x 1,344 = 29,568
#   SLICEMs in pb_sbw_lo (55.4 %) and 21 x 1,344 = 28,224 in pb_sbw_hi (55.1 %);
#   LUTs 22 x 25,179 = 553,938 against 853,760 (64.9 %) and 21 x 25,179 = 528,759 against 820,224 (64.5 %);
#   slices at the out-of-context packing 22 x 4,070 = 89,540 against 106,720 (83.9 %) and 21 x 4,070 = 85,470 against 102,528
#   (83.4 %); DSPs 352 against 5,112 and 336 against 5,184.
create_pblock pb_sbw_lo
resize_pblock pb_sbw_lo -add {CLOCKREGION_X0Y8:CLOCKREGION_X9Y10}
create_pblock pb_sbw_hi
resize_pblock pb_sbw_hi -add {CLOCKREGION_X0Y5:CLOCKREGION_X9Y7}
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[0].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[1].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[2].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[3].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[4].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[5].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[6].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[7].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[8].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[9].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[10].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[11].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[12].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[13].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[14].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[15].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[16].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[17].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[18].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[19].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[20].u"}]
add_cells_to_pblock pb_sbw_lo [get_cells -hier -filter {NAME =~ "*cl[21].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[22].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[23].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[24].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[25].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[26].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[27].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[28].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[29].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[30].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[31].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[32].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[33].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[34].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[35].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[36].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[37].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[38].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[39].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[40].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[41].u"}]
add_cells_to_pblock pb_sbw_hi [get_cells -hier -filter {NAME =~ "*cl[42].u"}]
