// Snowball-W core with external fields, zero couplings and bit planes: G identical clusters of 16 spins, couplings of B bit
// planes per sign, field width HW, XB extra threshold bits. Must match the model at the same geometry (model/snowball_model.cpp
// with G forced, through hw/sim/app_gen.cpp) bit for bit: lat = 3 + BCAST_REG, lat_far = lat + FAR_HUB with the groups split into g < GH and
// g >= GH, GH = (G+1)/2. Pipeline (stages A-D) and field latency 4 / 5 (BCAST_REG 1, FAR_HUB 1) are
// those of the K2000 image (hw/rtl/ at the top of the repository).
//
// Command stream (512-bit beats, the beat contract hw/host/app_beats.hpp):
//   op = s_data[511:504]
//   1 J     : plane = [499:496] (2b + sgn), slot = [495:480] (16 c + k; decoded in full, a slot >= 16 G writes nothing),
//             addr = [477:472] (32..63 = {1, sigma, sel}), [G-1:0] one RAM bit per group (one write per beat)
//   2 H0    : group = [487:480], 16 x HW-bit base fields at [k HW +: HW] (all spins +1, including the +1 self term; padding 1)
//   3 PARAM : [19:0] K, [35:20] stage_len, [46] mode (1 = random scan), [53:48] eda (history tap address = ED - 3),
//             [58:56] mm = proposals per group and cycle - 1 (random scan), [59] pv (0: nibbles of y, 1: odd stride from the offset),
//             [75:64] n: slots with index >= n never say yes
//   4 TAB   : beat t = [483:480], 16 x FW-bit fourT (unsigned Q.4, FW = 12 + XB) at [k FW +: FW]: fourT[16 t + k]
//   5 QTAB  : beat t = [484:480], 8 x {qc, qs} (QW = 12 + XB bits each, signed Q.4) at [k 2QW +: 2QW]: index 8 t + k
//   6 START : followed by SEED_BEATS raw beats of 16 x 32-bit seeds (NV = 17 G: 16 G spins first, then G groups); the run starts
//             after the last one
//   7 RUNID : [63:0] trial ID. sbw_seedgen produces the same SEED_BEATS beats on the card (16 splitmix64 outputs per cycle, see
//             below); they take the path of explicit seed beats, so the run is the one of command 6 with seeds(id).
// Result stream (both run commands): RES_BEATS beats (all 16 G slots, 1 = +1), then the summary beat
//   [30:0] flips, [31] seed fault (command 7: one of the 17 G generated seeds is zero; the host repeats the trial with
//   command 6), [63:32] H = sum_i s_i (hs_i - s_i) (signed), [127:64] trial ID (command 7, else 0), [135:128] run command.
// H: during flush cycles 8..15 (the fields have settled) every cluster adds s_k * hs_k over its 16 spins (two per cycle) into
// esum; a registered adder tree over the G clusters gives H + N, and the summary beat waits until E_RDY = 27 + clog2(G) cycles
// after the start of the flush (30 / 33 / 34 for G = 8 / 43 / 96; the flush itself takes 16 cycles, then the spin beats).
//
// Everything that goes from this control block to the clusters passes DP register stages (placement freedom over a large die);
// the clusters register it once more. That includes the static real-spin mask of op3 (act, one DP-deep chain per cluster like
// the per-cluster strobes). Only the address bus r1 -> a_in (stage B) is part of the feedback loop.
//
// Geometry (checked at elaboration, the rules of hw/host/problem.hpp): 1 <= G <= G_MAX = 128 (the 8-bit group field of op2
// and the 8-bit seed beat counter hold it), 1 <= B <= B_MAX = 8 (2B planes in the 4-bit plane field of op1),
// HW = bit_length((2^B - 1) 16 G - 1) + 2, XB = bit_length(2^B - 2) + 1.
`timescale 1ns/1ps
module sbw_core #(
    parameter G = 96,
    parameter B = 1,
    parameter HW = 13,
    parameter XB = 1,
    parameter CH = 25,
    parameter BCAST_REG = 1,
    parameter FAR_HUB = 1,
    parameter PRECMP = 1
) (
    input  wire         clk,
    input  wire         rst,
    input  wire [511:0] s_data,
    input  wire         s_valid,
    output wire         s_ready,
    output reg  [511:0] m_data,
    output reg          m_valid,
    input  wire         m_ready,
    output wire         busy
);
    localparam N = G * 16;
    localparam GH = (G + 1) / 2;
    localparam SEED_BEATS = (N + G + 15) / 16;
    localparam RES_BEATS = (N + 511) / 512;
    localparam THR_LAT = 5 + PRECMP;
    localparam [6:0] WAIT_LEN = 72;     // the spin history (up to 64 cycles) must hold the initial spins when the run starts
    localparam DP = 4;                  // distribution pipeline depth
    localparam FW = 12 + XB;            // fourT: unsigned Q.4, 1 .. 4095 * 2^XB
    localparam QW = 12 + XB;            // qs, qc: signed Q.4, -2048 * 2^XB .. 2047 * 2^XB

    localparam LV = $clog2(G);          // levels of the energy adder tree
    localparam P2 = 1 << LV;
    localparam EW = HW + 5;             // per-cluster energy word (16 terms of HW + 1 bits)
    localparam TW = $clog2(N) + HW + 1; // tree word: |H + N| <= 16 G * 2^(HW-1)
    localparam HCW = TW > 32 ? TW : 32;
    // cycles from the first flush cycle until H is valid: last energy cycle 15, distribution DP + 1, cluster 3, es1 and es2 2,
    // tree leaves 1, tree levels LV, H 1: 27 + LV (30 / 33 / 34 for G = 8 / 43 / 96)
    localparam [5:0] E_RDY = 15 + DP + 1 + 3 + 2 + 1 + LV + 1;

    // elaboration guard: a geometry that breaks the width rules must not build (the board flow passes these as generics); $error
    // takes one string (Icarus 13 supports no format arguments in elaboration tasks)
    localparam HW_RULE = $clog2(((1 << B) - 1) * 16 * G) + 2;   // bit_length((2^B - 1) 16 G - 1) + 2
    localparam XB_RULE = $clog2((1 << B) - 1) + 1;              // bit_length(2^B - 2) + 1
    generate if (G < 1 || G > 128 || B < 1 || B > 8 || HW != HW_RULE || XB != XB_RULE) begin : bad_geometry
        $error("sbw_core: geometry outside the rules of hw/host/problem.hpp: need 1 <= G <= 128, 1 <= B <= 8, HW = bit_length((2^B - 1) 16 G - 1) + 2, XB = bit_length(2^B - 2) + 1");
    end endgenerate

    localparam S_IDLE = 0, S_SEED = 1, S_INIT = 2, S_WAIT = 3, S_RUN = 4, S_FLUSH = 5, S_RES = 6;
    reg [2:0]  st;
    reg [19:0] K, tcnt;
    reg [15:0] stage_len, slcnt;
    reg [5:0]  eda;
    reg        mode;
    reg [2:0]  mm;
    reg        pv;
    reg [7:0]  beat;
    reg [6:0]  icnt;
    reg [7:0]  stage_a;
    reg [3:0]  resb;
    reg        gmode;                   // the current run takes its seeds from the generator (command 7)
    reg [63:0] rid;                     // trial ID of the current run (command 7)
    reg [7:0]  rop;                     // run command of the current run
    reg [5:0]  ecnt;
    wire       e_ok = ecnt >= E_RDY;
    wire [511:0] g_data; wire g_valid, g_fault;
    assign busy = st != S_IDLE;
    assign s_ready = (st == S_IDLE) || (st == S_SEED && !gmode);
    wire cmd = s_valid && st == S_IDLE;
    wire [7:0] op = s_data[511:504];
    wire seed_beat = st == S_SEED && (gmode ? g_valid : s_valid);
    wire adv_p  = (st == S_WAIT && icnt >= WAIT_LEN - THR_LAT) || (st == S_RUN);
    wire run_p  = st == S_RUN;
    wire init_p = st == S_INIT;
    wire seedph_p = st == S_SEED;
    wire ep_p   = st == S_FLUSH && icnt[3];   // energy phase: flush cycles 8..15, spin pair icnt[2:0]
    wire sum_wait = resb == RES_BEATS && !e_ok;

    always @(posedge clk) begin
        if (rst) begin st <= S_IDLE; m_valid <= 1'b0; end
        else begin
            case (st)
            S_IDLE: if (cmd) begin
                if (op == 8'd3) begin K <= s_data[19:0]; stage_len <= s_data[35:20]; mode <= s_data[46]; eda <= s_data[53:48]; mm <= s_data[58:56]; pv <= s_data[59]; end
                if (op == 8'd6) begin st <= S_SEED; beat <= 0; gmode <= 1'b0; rid <= 64'd0; rop <= op; end
                if (op == 8'd7) begin st <= S_SEED; beat <= 0; gmode <= 1'b1; rid <= s_data[63:0]; rop <= op; end
            end
            S_SEED: if (seed_beat) begin beat <= beat + 1'b1; if (beat == SEED_BEATS - 1) begin st <= S_INIT; icnt <= 0; end end
            S_INIT: begin icnt <= icnt + 1'b1; if (icnt == 15) begin st <= S_WAIT; icnt <= 0; end end   // icnt[3:0] is the init index
            S_WAIT: begin icnt <= icnt + 1'b1; if (icnt == WAIT_LEN - 1) begin st <= S_RUN; tcnt <= 0; end end
            S_RUN:  begin tcnt <= tcnt + 1'b1; if (tcnt == K - 1) begin st <= S_FLUSH; icnt <= 0; end end
            S_FLUSH: begin icnt <= icnt + 1'b1; if (icnt == 15) begin st <= S_RES; resb <= 0; end end
            S_RES:  if (!m_valid || m_ready) begin
                        if (resb == RES_BEATS + 1) begin st <= S_IDLE; m_valid <= 1'b0; end
                        else if (sum_wait) m_valid <= 1'b0;                 // the summary beat waits for H
                        else begin m_valid <= 1'b1; resb <= resb + 1'b1; end
                    end
            default: st <= S_IDLE;
            endcase
        end
    end
    // stage index of the value being generated by each advance
    always @(posedge clk) begin
        if (st == S_INIT) begin stage_a <= 0; slcnt <= 0; end
        else if (adv_p) begin
            if (slcnt == stage_len - 1) begin slcnt <= 0; if (stage_a != 8'd255) stage_a <= stage_a + 1'b1; end
            else slcnt <= slcnt + 1'b1;
        end
    end
    reg [FW-1:0] tab [0:255];
    integer ti;
    always @(posedge clk) if (cmd && op == 8'd4) for (ti = 0; ti < 16; ti = ti + 1) tab[{s_data[483:480], ti[3:0]}] <= s_data[ti*FW +: FW];
    reg [2*QW-1:0] tabq [0:255];
    always @(posedge clk) if (cmd && op == 8'd5) for (ti = 0; ti < 8; ti = ti + 1) tabq[{s_data[484:480], ti[2:0]}] <= s_data[ti*2*QW +: 2*QW];
    reg [FW-1:0] fT_top; reg [2*QW-1:0] q_top;
    always @(posedge clk) begin fT_top <= tab[stage_a]; q_top <= tabq[stage_a]; end
    // real spins: n of op3, static during a run; each cluster's 16 mask bits (slot < n) take a DP-deep chain (pa, below)
    (* max_fanout = 24 *) reg [11:0] n_r;
    always @(posedge clk) if (cmd && op == 8'd3) n_r <= s_data[75:64];

    // coupling load port: one write per J beat (plane, address, slot, one data bit per group)
    reg [5:0] jw_addr; reg [3:0] jw_pl; reg [15:0] jw_spin; reg [G-1:0] jw_data; reg jw_we;
    always @(posedge clk) begin jw_we <= cmd && op == 8'd1; jw_addr <= s_data[477:472]; jw_pl <= s_data[499:496]; jw_spin <= s_data[495:480]; jw_data <= s_data[G-1:0]; end

    // ------------------------------------------------------------------ distribution pipelines
    // broadcast controls, from the LSB: pv, mm[2:0], jk[3:0], jpl[3:0], jwa[5:0], fT[FW-1:0], qs[QW-1:0], qc[QW-1:0], eda[5:0], mode,
    // icnt[3:0], seedph, init, run, adv
    localparam O_FT = 18, O_Q = O_FT + FW, O_ED = O_Q + 2 * QW, O_MD = O_ED + 6, O_IC = O_MD + 1, BW = O_IC + 8;
    wire [BW-1:0] bc_in = {adv_p, run_p, init_p, seedph_p, icnt[3:0], mode, eda, q_top, fT_top, jw_addr, jw_pl, jw_spin[3:0], mm, pv};
    (* max_fanout = 24 *) reg [BW-1:0] bc [0:DP-1];
    (* max_fanout = 24 *) reg [G-1:0]  jd [0:DP-1];
    (* max_fanout = 24 *) reg [511:0]  sd [0:DP];        // one stage more: aligned with the strobes registered in the clusters
    integer pi;
    (* max_fanout = 24 *) reg [DP-1:0] epd;          // energy-phase strobe, same depth as bc
    always @(posedge clk) begin
        bc[0] <= bc_in; jd[0] <= jw_data; sd[0] <= g_valid ? g_data : s_data; epd <= {epd[DP-2:0], ep_p};
        for (pi = 1; pi < DP; pi = pi + 1) begin bc[pi] <= bc[pi-1]; jd[pi] <= jd[pi-1]; end
        for (pi = 1; pi <= DP; pi = pi + 1) sd[pi] <= sd[pi-1];
    end
    wire [BW-1:0] bcq = bc[DP-1];
    wire        d_adv = bcq[O_IC+7], d_run = bcq[O_IC+6], d_init = bcq[O_IC+5], d_seedph = bcq[O_IC+4];
    wire [3:0]  d_icnt = bcq[O_IC +: 4];
    wire        d_mode = bcq[O_MD];
    wire [5:0]  d_eda = bcq[O_ED +: 6];
    wire [QW-1:0] d_qc = bcq[O_Q+QW +: QW];
    wire [QW-1:0] d_qs = bcq[O_Q +: QW];
    wire [FW-1:0] d_fT = bcq[O_FT +: FW];
    wire [5:0]  d_jwa = bcq[17:12];
    wire [3:0]  d_jpl = bcq[11:8];
    wire [3:0]  d_jk = bcq[7:4];
    wire [2:0]  d_mm = bcq[3:1];
    wire        d_pv = bcq[0];
    wire        d_ep = epd[DP-1];
    wire [511:0] sdq = sd[DP];
    wire [G-1:0] jdq = jd[DP-1];

    // ------------------------------------------------------------------ clusters and the address bus
    wire [G*6-1:0] r1_all;
    wire [N-1:0]   spin_all;
    wire [G-1:0]   flip_all;
    wire [G*EW-1:0] esum_all;
    reg  [G*6-1:0] hub;
    always @(posedge clk) hub <= r1_all;
    genvar c, g;
    generate for (c = 0; c < G; c = c + 1) begin : cl
        wire [G*6-1:0] a_in;
        for (g = 0; g < G; g = g + 1) begin : ab
            if (FAR_HUB && ((g < GH) != (c < GH))) begin : far assign a_in[g*6 +: 6] = hub[g*6 +: 6]; end
            else begin : near assign a_in[g*6 +: 6] = r1_all[g*6 +: 6]; end
        end
        // per-cluster strobes: {ldx, ldy, ldh, jhit}
        wire [3:0] ps_in = {seed_beat && beat == c, seed_beat && beat == G + c / 16, cmd && op == 8'd2 && s_data[487:480] == c, jw_we && jw_spin[15:4] == c};
        reg [3:0] ps [0:DP-1];
        // real-spin mask of this group (slot 16 c + k < n), DP stages like ps: valid DP + 2 cycles after op3 in the cluster's
        // act_l, long before the first decision (a run command follows, then SEED_BEATS + 16 + WAIT_LEN cycles)
        wire [15:0] pa_in;
        for (g = 0; g < 16; g = g + 1) begin : am assign pa_in[g] = c * 16 + g < n_r; end
        reg [15:0] pa [0:DP-1];
        integer qi;
        always @(posedge clk) begin
            ps[0] <= ps_in; pa[0] <= pa_in;
            for (qi = 1; qi < DP; qi = qi + 1) begin ps[qi] <= ps[qi-1]; pa[qi] <= pa[qi-1]; end
        end
        wire [3:0] psq = ps[DP-1];
`ifdef SBW_NETLIST
        sbw_cluster u (                                    // pre-synthesized netlist (fixed G, B, HW, XB, CH, BCAST_REG, PRECMP)
`else
        sbw_cluster #(.G(G), .B(B), .HW(HW), .XB(XB), .CH(CH), .BCAST_REG(BCAST_REG), .PRECMP(PRECMP)) u (
`endif
            .clk(clk), .a_in(a_in), .d_in(jdq), .jwa_in(d_jwa), .jpl_in(d_jpl), .jhit_in(psq[0]), .jk_in(d_jk),
            .adv_p(d_adv), .run_p(d_run), .init_p(d_init), .seedph_p(d_seedph), .ep_p(d_ep), .icnt_p(d_icnt), .mode(d_mode), .mm(d_mm), .pvar(d_pv), .qs_p(d_qs), .qc_p(d_qc), .eda(d_eda), .fT_p(d_fT),
            .act_in(pa[DP-1]), .ldx_p(psq[3]), .ldy_p(psq[2]), .ldh_p(psq[1]),
            .sdata(sdq), .yseed(sdq[(c % 16)*32 +: 32]),
            .r1(r1_all[c*6 +: 6]), .spin(spin_all[c*16 +: 16]), .flip(flip_all[c]), .esum(esum_all[c*EW +: EW]));
    end endgenerate

    // ------------------------------------------------------------------ result
    reg [N-1:0] spin_c, spin_c2, spin_r; reg [G-1:0] flip_c, flip_c2, flip_r; reg [7:0] flip_n; reg [31:0] flips;
    integer fi; reg [7:0] facc;
    always @(posedge clk) begin
        spin_c <= spin_all; spin_c2 <= spin_c; spin_r <= spin_c2; flip_c <= flip_all; flip_c2 <= flip_c; flip_r <= flip_c2;
        facc = 0; for (fi = 0; fi < G; fi = fi + 1) facc = facc + flip_r[fi];
        flip_n <= facc;
        if (st == S_SEED) flips <= 0; else flips <= flips + flip_n;
    end
    wire [RES_BEATS*512-1:0] spin_pad = spin_r;       // zero-extended: bits from 16 G on are 0
    // energy: two register stages from the clusters (like spin_c, spin_c2), then a registered binary tree
    reg [G*EW-1:0] es1, es2; reg signed [TW-1:0] tr [1:2*P2-1]; reg signed [HCW-1:0] Hc;
    wire [P2*EW-1:0] esp = es2;                       // zero-extended to P2 leaves
    integer ei;
    always @(posedge clk) begin
        es1 <= esum_all; es2 <= es1;
        for (ei = 0; ei < P2; ei = ei + 1) tr[P2 + ei] <= (ei < G) ? {{(TW-EW){esp[ei*EW + EW-1]}}, esp[ei*EW +: EW]} : {TW{1'b0}};
        for (ei = 1; ei < P2; ei = ei + 1) tr[ei] <= tr[2*ei] + tr[2*ei+1];
        Hc <= tr[1] - N;                              // signed: tr[1] is sign-extended to HCW bits
        if (st == S_RUN) ecnt <= 6'd0; else if (!e_ok) ecnt <= ecnt + 1'b1;
    end
    wire [511:0] sum_beat = {376'd0, rop, rid, Hc[31:0], gmode & g_fault, flips[30:0]};
    always @(posedge clk) if (st == S_RES && (!m_valid || m_ready) && !sum_wait) m_data <= (resb < RES_BEATS) ? spin_pad[resb*512 +: 512] : sum_beat;

    // ------------------------------------------------------------------ on-card seeds (command 7)
    sbw_seedgen #(.NV(N + G), .NB(SEED_BEATS)) gen (.clk(clk), .start(cmd && op == 8'd7), .id(s_data[63:0]),
        .data(g_data), .valid(g_valid), .fault(g_fault));
endmodule

// On-card seeds: the splitmix64 stream of seeds() evaluated by index, 16 outputs per cycle.
//   output k = mix64(z0 + (k + 1) * gamma) >> 32 with z0 = id * 0xD1342543DE82EF95 + 0x5B5A57574F4E0001 (sbw_ref.hpp),
//   beat b carries outputs 16b .. 16b + 15 (lane l = bits [32l+31:32l]), the layout of the explicit seed beats.
// seeds() skips zero outputs, the generator does not: fault = one of outputs 0 .. NV-1 is zero (the host repeats the trial with
// explicit seeds); without a fault the NB beats equal run_beats(seeds(id)) bit for bit.
// Pipeline: z0 (sbw_mulc64, 6 cycles), lane start (1), two sbw_mulc64 (12), output register (1): the first beat is valid 20 cycles
// after start, then NB beats on consecutive cycles. start must not come while a sequence is in flight (the core is idle then).
module sbw_seedgen #(parameter NV = 2125, parameter NB = 133) (
    input  wire         clk,
    input  wire         start,
    input  wire [63:0]  id,
    output reg  [511:0] data,
    output reg          valid,
    output reg          fault
);
    localparam [63:0] GAMMA = 64'h9E3779B97F4A7C15, SM = 64'hD1342543DE82EF95, SA = 64'h5B5A57574F4E0001;
    localparam [63:0] C1 = 64'hBF58476D1CE4E5B9, C2 = 64'h94D049BB133111EB;
    localparam [63:0] G16 = GAMMA << 4;
    localparam NLAST = NV - 16 * (NB - 1);                    // valid lanes of the last beat
    wire [63:0] zp;
    sbw_mulc64 #(.C(SM)) mz (.clk(clk), .x(id), .p(zp));     // id * SM, valid 6 cycles after start
    reg [5:0] sp = 6'd0;
    reg [7:0] zrem = 8'd0;
    reg [11:0] vp = 12'd0;
    reg [7:0] ob;
    always @(posedge clk) begin
        sp <= {sp[4:0], start};
        if (sp[5]) zrem <= NB; else if (zrem != 0) zrem <= zrem - 1'b1;
        vp <= {vp[10:0], zrem != 0};
    end
    wire [511:0] o;
    genvar l;
    generate for (l = 0; l < 16; l = l + 1) begin : ln
        localparam [63:0] CL = SA + (l + 1) * GAMMA;
        reg [63:0] z;
        always @(posedge clk) if (sp[5]) z <= zp + CL; else if (zrem != 0) z <= z + G16;
        wire [63:0] m1, m2;
        sbw_mulc64 #(.C(C1)) u1 (.clk(clk), .x(z ^ (z >> 30)), .p(m1));
        sbw_mulc64 #(.C(C2)) u2 (.clk(clk), .x(m1 ^ (m1 >> 27)), .p(m2));
        assign o[l*32 +: 32] = m2[63:32] ^ {31'd0, m2[63]};
    end endgenerate
    // zero check on the registered outputs (padding lanes of the last beat excluded)
    wire [15:0] lane_ok = (ob == NB - 1) ? (16'hFFFF >> (16 - NLAST)) : 16'hFFFF;
    reg [15:0] zl; integer zi;
    always @(*) for (zi = 0; zi < 16; zi = zi + 1) zl[zi] = data[zi*32 +: 32] == 32'd0;
    always @(posedge clk) begin
        data <= o; valid <= vp[11];
        if (start) begin fault <= 1'b0; ob <= 8'd0; end
        else if (valid) begin fault <= fault | |(zl & lane_ok); ob <= ob + 1'b1; end
    end
endmodule

// Low 64 bits of x * C for a 64-bit constant C: six DSP58 products (x in 23-bit chunks, C in 26-bit chunks; the three products
// at or above bit 64 are dropped) and a registered three-level adder tree. Latency 6: input register, M, P, three adds.
module sbw_mulc64 #(parameter [63:0] C = 64'h0) (
    input  wire        clk,
    input  wire [63:0] x,
    output wire [63:0] p
);
    localparam [25:0] K0 = C[25:0];
    localparam [25:0] K1 = C[51:26];
    localparam [11:0] K2 = C[63:52];
    reg [22:0] x0, x1; reg [17:0] x2;
    (* use_dsp = "yes" *) reg [48:0] m00, m01, m10, m11;
    (* use_dsp = "yes" *) reg [34:0] m02;
    (* use_dsp = "yes" *) reg [43:0] m20;
    reg [48:0] q00, q01, q10, q11; reg [34:0] q02; reg [43:0] q20;
    reg [63:0] a, b, c, d, e, s;
    always @(posedge clk) begin
        x0 <= x[22:0]; x1 <= x[45:23]; x2 <= x[63:46];
        m00 <= x0 * K0; m01 <= x0 * K1; m02 <= x0 * K2; m10 <= x1 * K0; m11 <= x1 * K1; m20 <= x2 * K0;
        q00 <= m00; q01 <= m01; q02 <= m02; q10 <= m10; q11 <= m11; q20 <= m20;
        a <= {15'd0, q00} + {q01[37:0], 26'd0};               // offsets 0, 26
        b <= {q10[40:0], 23'd0} + {q02[11:0], 52'd0};         // 23, 52
        c <= {q11[14:0], 49'd0} + {q20[17:0], 46'd0};         // 49, 46
        d <= a + b; e <= c;
        s <= d + e;
    end
    assign p = s;
endmodule
