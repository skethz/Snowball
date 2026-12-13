// Snowball-W cluster: one group of 16 spins with their fields, coupling cells and the group's flip selection.
// All clusters are identical (no per-instance parameters), so one synthesized netlist serves every instance.
// Signals ending in _p arrive one cycle early and are registered here; the stage-B bus (a_in and the load port) is sampled
// into local copies when BCAST_REG = 1.
//
// Geometry (beat contract hw/host/app_beats.hpp): G groups, couplings of B bit planes per sign (|w'| <= 2^B - 1),
// field width HW bits, XB extra threshold bits (fourT, qs and qc are 12 + XB bits wide).
//
// Feedback loop (field latency 3 + BCAST_REG cycles, one more for groups routed through the far hub in the top level):
//   A: yes -> group pick -> r1 = {valid, sigma, sel}                          (register in the source cluster)
//   B: r1 of every group -> local copies a_l                                 (pure routing stage)
//   C: coupling cells of the 2B planes (64x1 LUT RAM read at {valid, sigma, sel}) -> chunk popcounts p_ch of every plane
//   D: hs += 2 * sum_b 2^b (P_b - N_b), and (PRECMP) the comparison of the new field with the next threshold
// Plane p = 2b + sgn of the cells of spin i holds, at address {1, sigma, sel} and group g, bit b of |w'_ij| (j = 16 g + sel) if
// the sign of w'_ij s_new (s_new = sigma ? +1 : -1) is sgn (0 positive, 1 negative), else 0; addresses below 32 (no valid
// pick) hold 0 in every plane. P_b and N_b count the set cells of planes 2b and 2b + 1, so 2 sum_b 2^b (P_b - N_b) is the
// field change 2 sum_g w'_ij s_new of this cycle's picks. With B = 1 and every coupling +-1 it is the 4 P - 2 F of the
// K2000 image (hw/rtl/sbw_cluster.v at the top of the repository).
//
// Real spins: act_in[k] = 1 iff the slot 16 c + k is below the spin count n (op3). A padding slot never says yes; it flips
// only in the init phase, to the top bit of its seed, like every slot.
//
// Random scan: the group tests mm + 1 proposals k_0..k_mm in this order and applies the first whose spin says yes
// (pv 0: k_j = nibble j of y from the top; pv 1: k_j = o + j * (2 * y[26:24] + 1) mod 16). One-hot proposal masks are
// registered one stage before the pick, like the offset masks.
//
// Inertia: the threshold of a spin uses qs if the spin has the value it had ED cycles ago and qc if it changed since
// (ED - 2 - PRECMP is the tap address eda of the per-spin history shift register); qs and qc come from per-stage tables.
//
// Coupling cells: seven 64x1 RAMs with independent read addresses share one write port (one RAM64M8 per seven cells), so the
// G cells of a spin and plane take ceil(G / 7) LUT-RAM groups, 2B ceil(G / 7) per spin. The write port (address, data,
// enable of one plane) is used only while the couplings are loaded.
//
// Energy: during flush cycles 8..15 (ep; the fields have settled) the cluster adds s_k * hs_k of spins 2j and 2j + 1
// (j = icnt[2:0]) into esum (HW + 5 bits), three register stages after ep; the core sums esum over the clusters.
`timescale 1ns/1ps
module sbw_cell7 (input wire clk, input wire we, input wire [5:0] wa, input wire [6:0] d, input wire [41:0] ra, output wire [6:0] o);
`ifdef SBW_PRIM
    RAM64M8 #(.INIT_A(64'h0), .INIT_B(64'h0), .INIT_C(64'h0), .INIT_D(64'h0), .INIT_E(64'h0), .INIT_F(64'h0), .INIT_G(64'h0), .INIT_H(64'h0)) u (
        .DOA(o[0]), .DOB(o[1]), .DOC(o[2]), .DOD(o[3]), .DOE(o[4]), .DOF(o[5]), .DOG(o[6]), .DOH(),
        .DIA(d[0]), .DIB(d[1]), .DIC(d[2]), .DID(d[3]), .DIE(d[4]), .DIF(d[5]), .DIG(d[6]), .DIH(1'b0),
        .ADDRA(ra[5:0]), .ADDRB(ra[11:6]), .ADDRC(ra[17:12]), .ADDRD(ra[23:18]), .ADDRE(ra[29:24]), .ADDRF(ra[35:30]), .ADDRG(ra[41:36]),
        .ADDRH(wa), .WCLK(clk), .WE(we));
`else
    reg [6:0] mem [0:63];
    integer n;
    initial for (n = 0; n < 64; n = n + 1) mem[n] = 7'd0;
    always @(posedge clk) if (we) mem[wa] <= d;
    genvar b;
    generate for (b = 0; b < 7; b = b + 1) begin : rd
        wire [6:0] w = mem[ra[b*6 +: 6]];
        assign o[b] = w[b];
    end endgenerate
`endif
endmodule

module sbw_spin #(parameter G = 96, parameter B = 1, parameter HW = 13, parameter XB = 1, parameter CH = 25, parameter PRECMP = 1) (
    input  wire             clk,
    input  wire [G*6-1:0]   a,          // stage C: read address per group
    input  wire [G-1:0]     d,          // load data per group
    input  wire [5:0]       wa,         // load address
    input  wire [3:0]       wpl,        // load plane 2b + sgn
    input  wire             we,         // load write enable of this spin
    input  wire             act,        // the slot is a real spin (static during a run)
    input  wire             adv,        // advance the generator (local timeline)
    input  wire             ld_x,
    input  wire [31:0]      seed,
    input  wire [11+XB:0]   fT,         // unsigned Q.4, 1 .. 4095 * 2^XB
    input  wire [11+XB:0]   qs,         // inertia (signed Q.4, -2048 * 2^XB .. 2047 * 2^XB) if the spin is unchanged, aligned with m_r
    input  wire [11+XB:0]   qc,         // inertia if it changed
    input  wire             sold,       // the spin's value ED cycles before the decision that uses these thresholds
    input  wire             ld_h0,
    input  wire [HW-1:0]    h0_in,
    input  wire             load_hs,
    output wire             yp,         // decision if the spin is +1
    output wire             yn,         // decision if the spin is -1
    output wire [HW-1:0]    hs_o        // stored field (energy readout after the run)
);
    localparam NCH = (G + CH - 1) / CH;
    localparam CW = $clog2(CH + 1);
    localparam NG7 = (G + 6) / 7;
    localparam NPL = 2 * B;             // coupling planes 2b + sgn
    localparam FW = 12 + XB;            // fourT
    localparam QW = 12 + XB;            // qs, qc
    localparam THW = QW - 1;            // threshold: floor((U fT + q 2^16) / 2^20) + 1, |thr| <= 256 * 2^XB
    localparam DW = (HW > THW ? HW : THW) + 2;  // stage-D sum and comparisons (exact: |hs_n| < 2^(HW-1), |thr| <= 2^(THW-2))
    // ---- xorshift32 and threshold pipeline (independent of the spin state)
    reg [31:0] x;
    wire [31:0] x1 = x ^ (x << 13);
    wire [31:0] x2 = x1 ^ (x1 >> 17);
    wire [31:0] x3 = x2 ^ (x2 << 5);
    always @(posedge clk) if (ld_x) x <= seed; else if (adv) x <= x3;
    reg signed [16:0] u_r;
    reg signed [FW:0] f_r;
    (* use_dsp = "yes" *) reg signed [FW+17:0] m_r;   // U fT, |U fT| <= 2^15 * 4095 * 2^XB
    reg signed [QW+2:0] ps_r, pc_r;     // floor(M / 2^16) + q for an unchanged / a changed spin
    wire signed [THW-1:0] thr_s = ps_r[QW+2:4] + 1'b1;
    wire signed [THW-1:0] thr_c = pc_r[QW+2:4] + 1'b1;
    reg signed [THW-1:0] thp, thq, thn; // threshold if the spin is now +1; if it is now -1; and the negated one for the direct compare
    always @(posedge clk) begin
        u_r <= $signed({~x[31], ~x[31], x[30:16]});     // (x >> 16) - 32768 without an adder
        f_r <= $signed({1'b0, fT});
        m_r <= u_r * f_r;
        ps_r <= $signed(m_r[FW+17:16]) + $signed(qs);
        pc_r <= $signed(m_r[FW+17:16]) + $signed(qc);
        thp <= sold ? thr_s : thr_c;    // now +1: unchanged iff the old value was +1
        thq <= sold ? thr_c : thr_s;    // now -1: unchanged iff the old value was -1
        thn <= -(sold ? thr_c : thr_s);
    end
    // ---- field
    reg signed [HW-1:0] hs;
    // ---- coupling cells: NPL planes of NG7 RAM groups
    wire [NPL*G-1:0]  tb;
    wire [NG7*42-1:0] ax = a;           // zero-extended
    wire [NG7*7-1:0]  dx = d;
    genvar k, pl;
    generate for (pl = 0; pl < NPL; pl = pl + 1) begin : pp
        wire [NG7*7-1:0] tbx;
        for (k = 0; k < NG7; k = k + 1) begin : jg
            sbw_cell7 u (.clk(clk), .we(we && wpl == pl), .wa(wa), .d(dx[k*7 +: 7]), .ra(ax[k*42 +: 42]), .o(tbx[k*7 +: 7]));
        end
        assign tb[pl*G +: G] = tbx[G-1:0];
    end endgenerate
    // stage C: popcount of every chunk of CH groups of every plane (combinational from the cells, registered in p_ch)
    reg [NPL*NCH*CW-1:0] p_cnt, p_ch;
    integer pq, pc, pn; reg [7:0] pacc;
    always @* for (pq = 0; pq < NPL; pq = pq + 1) for (pc = 0; pc < NCH; pc = pc + 1) begin
        pacc = 0;
        for (pn = 0; pn < CH; pn = pn + 1) if (pc*CH + pn < G) pacc = pacc + tb[pq*G + pc*CH + pn];
        p_cnt[(pq*NCH + pc)*CW +: CW] = pacc[CW-1:0];
    end
    always @(posedge clk) p_ch <= p_cnt;
    // stage D: hs + 2 sum_b 2^b (P_b - N_b), modulo 2^DW (the new field fits HW bits: the row bound of the problem)
    reg [DW-1:0] dsum; integer sb, sc;
    always @* begin
        dsum = {DW{1'b0}};
        for (sb = 0; sb < B; sb = sb + 1) for (sc = 0; sc < NCH; sc = sc + 1)
            dsum = dsum + ({{(DW-CW){1'b0}}, p_ch[((2*sb)*NCH + sc)*CW +: CW]} << sb) - ({{(DW-CW){1'b0}}, p_ch[((2*sb+1)*NCH + sc)*CW +: CW]} << sb);
    end
    wire [DW-1:0] hs_n = {{(DW-HW){hs[HW-1]}}, hs} + {dsum[DW-2:0], 1'b0};
    reg [HW-1:0] h0;
    assign hs_o = hs;
    always @(posedge clk) begin
        if (ld_h0) h0 <= h0_in;
        if (load_hs) hs <= $signed(h0); else hs <= hs_n[HW-1:0];
    end
    generate if (PRECMP) begin : pre
        // next-cycle decisions from the next field: thp here is one cycle ahead of its use
        wire [DW-1:0] tep = {{(DW-THW){thp[THW-1]}}, thp};
        wire [DW-1:0] ten = {{(DW-THW){thq[THW-1]}}, thq};
        wire [DW-1:0] dp = hs_n + ~tep;     // hs_n - thr(+1) - 1 >= 0  <=>  hs_n > thr(+1)
        wire [DW-1:0] dn = hs_n + ten;      // hs_n + thr(-1) < 0       <=>  hs_n < -thr(-1)
        reg yp_r, yn_r;
        always @(posedge clk) begin yp_r <= act & ~dp[DW-1]; yn_r <= act & dn[DW-1]; end
        assign yp = yp_r; assign yn = yn_r;
    end else begin : cmb
        assign yp = act & (hs > thp); assign yn = act & (hs < thn);
    end endgenerate
endmodule

module sbw_cluster #(parameter G = 96, parameter B = 1, parameter HW = 13, parameter XB = 1, parameter CH = 25, parameter BCAST_REG = 1, parameter PRECMP = 1) (
    input  wire             clk,
    // stage-B bus
    input  wire [G*6-1:0]   a_in,
    // coupling load port (same pipeline position as the stage-B bus)
    input  wire [G-1:0]     d_in,
    input  wire [5:0]       jwa_in,     // write address
    input  wire [3:0]       jpl_in,     // write plane 2b + sgn
    input  wire             jhit_in,    // the write targets this cluster
    input  wire [3:0]       jk_in,      // spin within the cluster
    // early controls
    input  wire             adv_p, run_p, init_p, seedph_p,
    input  wire             ep_p,        // energy phase (flush cycles 8..15), same timing as icnt_p
    input  wire [3:0]       icnt_p,
    input  wire             mode,
    input  wire [2:0]       mm,          // random scan: proposals - 1 (static during a run)
    input  wire             pvar,        // random scan: proposal order (static during a run)
    input  wire [11+XB:0]   qs_p, qc_p,  // per-stage inertia values, same timing as fT_p
    input  wire [5:0]       eda,         // history tap address (static during a run)
    input  wire [11+XB:0]   fT_p,
    input  wire [15:0]      act_in,      // real spins of this group: slot 16 c + k < n (static during a run)
    input  wire             ldx_p, ldy_p, ldh_p,
    // data aligned with the registered strobes
    input  wire [511:0]     sdata,
    input  wire [31:0]      yseed,
    // outputs
    output reg  [5:0]       r1,         // {valid, sigma, sel} of this group
    output reg  [15:0]      spin,
    output reg              flip,
    output reg  [HW+4:0]    esum        // sum over the 16 spins of s_k * hs_k, valid three cycles after the last ep cycle
);
    // elaboration guard (also for the out-of-context cluster build): the width rules of hw/host/problem.hpp, as in sbw_core; $error
    // takes one string (Icarus 13 supports no format arguments in elaboration tasks)
    localparam HW_RULE = $clog2(((1 << B) - 1) * 16 * G) + 2;   // bit_length((2^B - 1) 16 G - 1) + 2
    localparam XB_RULE = $clog2((1 << B) - 1) + 1;              // bit_length(2^B - 2) + 1
    generate if (G < 1 || G > 128 || B < 1 || B > 8 || HW != HW_RULE || XB != XB_RULE) begin : bad_geometry
        $error("sbw_cluster: geometry outside the rules of hw/host/problem.hpp: need 1 <= G <= 128, 1 <= B <= 8, HW = bit_length((2^B - 1) 16 G - 1) + 2, XB = bit_length(2^B - 2) + 1");
    end endgenerate
    // ---- local control registers
    reg adv, run, init, seedph, ldx, ldy, ldh, mode_l, pv_l, ep; reg [2:0] mm_l;
    reg [3:0] icnt; reg [11+XB:0] fT; reg [11+XB:0] qs1, qs2, qs3, qc1, qc2, qc3; reg [5:0] eda_l; reg [15:0] act_l;
    always @(posedge clk) begin
        adv <= adv_p; run <= run_p; init <= init_p; seedph <= seedph_p; ep <= ep_p; icnt <= icnt_p; mode_l <= mode; mm_l <= mm; pv_l <= pvar; fT <= fT_p; eda_l <= eda;
        qs1 <= qs_p; qs2 <= qs1; qs3 <= qs2; qc1 <= qc_p; qc2 <= qc1; qc3 <= qc2;    // q is used two cycles after fT
        ldx <= ldx_p; ldy <= ldy_p; ldh <= ldh_p; act_l <= act_in;
    end
    // seeds and base fields: one more local stage, so that the wide data bus ends in a register of this cluster
    reg [511:0] sdata_l; reg [31:0] yseed_l; reg ldx2, ldy2, ldh2;
    always @(posedge clk) begin sdata_l <= sdata; yseed_l <= yseed; ldx2 <= ldx; ldy2 <= ldy; ldh2 <= ldh; end
    // ---- stage-B local copies
    wire [G*6-1:0] a_u; wire [G-1:0] d_u; wire [5:0] jwa_u; wire [3:0] jpl_u; wire jhit_u; wire [3:0] jk_u;
    generate if (BCAST_REG) begin : br
        (* dont_touch = "true" *) reg [G*6-1:0] a_l;
        reg [G-1:0] d_l; reg [5:0] jwa_l; reg [3:0] jpl_l; reg jhit_l; reg [3:0] jk_l;
        always @(posedge clk) begin a_l <= a_in; d_l <= d_in; jwa_l <= jwa_in; jpl_l <= jpl_in; jhit_l <= jhit_in; jk_l <= jk_in; end
        assign a_u = a_l; assign d_u = d_l; assign jwa_u = jwa_l; assign jpl_u = jpl_l; assign jhit_u = jhit_l; assign jk_u = jk_l;
    end else begin : nbr
        assign a_u = a_in; assign d_u = d_in; assign jwa_u = jwa_in; assign jpl_u = jpl_in; assign jhit_u = jhit_in; assign jk_u = jk_in;
    end endgenerate
    // ---- group generator and offset pipeline (aligned with the spin thresholds)
    reg [31:0] yg;
    wire [31:0] y1 = yg ^ (yg << 13);
    wire [31:0] y2 = y1 ^ (y1 >> 17);
    wire [31:0] y3 = y2 ^ (y2 << 5);
    reg [31:0] z1, z2, z3, z4;          // y of the decision, delayed to the pick stage
    reg [15:0] mk;                      // positions >= offset
    reg [15:0] pm [0:7];                // one-hot proposal masks (zero for j > mm)
    wire [31:0] zl = PRECMP ? z4 : z3;
    wire [3:0] ol = zl[31:28];
    wire [3:0] dst = {zl[26:24], 1'b1};
    integer pj; reg [3:0] kj;
    always @(posedge clk) begin
        if (ldy2) yg <= yseed_l; else if (adv) yg <= y3;
        z1 <= yg; z2 <= z1; z3 <= z2; z4 <= z3;
        mk <= 16'hFFFF << ol;
        for (pj = 0; pj < 8; pj = pj + 1) begin
            kj = pv_l ? ol + pj[3:0] * dst : zl[31 - 4*pj -: 4];
            pm[pj] <= (pj <= mm_l) ? (16'h0001 << kj) : 16'h0000;
        end
    end
    // ---- spins
    wire [15:0] yp, yn;
    wire [16*HW-1:0] hs_v;
    reg  [15:0] init_neg;
    reg  [63:0] sh [0:15];              // spin history (no reset: maps to shift-register LUTs)
    integer hi_;
    always @(posedge clk) for (hi_ = 0; hi_ < 16; hi_ = hi_ + 1) sh[hi_] <= {sh[hi_][62:0], spin[hi_]};
    genvar i;
    generate for (i = 0; i < 16; i = i + 1) begin : sp
        sbw_spin #(.G(G), .B(B), .HW(HW), .XB(XB), .CH(CH), .PRECMP(PRECMP)) u (.clk(clk), .a(a_u), .d(d_u), .wa(jwa_u), .wpl(jpl_u), .we(jhit_u && jk_u == i),
            .act(act_l[i]), .adv(adv), .ld_x(ldx2), .seed(sdata_l[i*32 +: 32]), .fT(fT), .qs(qs3), .qc(qc3), .sold(sh[i][eda_l]), .ld_h0(ldh2),
            .h0_in(sdata_l[i*HW +: HW]), .load_hs(seedph), .yp(yp[i]), .yn(yn[i]), .hs_o(hs_v[i*HW +: HW]));
        always @(posedge clk) if (ldx2) init_neg[i] <= ~sdata_l[i*32 + 31];
    end endgenerate
    wire [15:0] yes_p = (spin & yp) | (~spin & yn);
    // ---- stage A: parallel mode picks the first yes spin at or cyclically after the offset;
    //      random scan picks the first proposal (in proposal order) whose spin says yes
    wire [15:0] hi = yes_p & mk;
    wire [15:0] h1 = hi & (~hi + 16'd1);
    wire [15:0] l1 = yes_p & (~yes_p + 16'd1);
    wire [15:0] pk0 = (|hi) ? h1 : l1;
    wire [7:0]  bj;
    genvar jb;
    generate for (jb = 0; jb < 8; jb = jb + 1) begin : pb assign bj[jb] = |(yes_p & pm[jb]); end endgenerate
    wire [7:0]  fj = bj & (~bj + 8'd1);  // first accepted proposal
    reg  [15:0] pk1; integer fq;
    always @(*) begin pk1 = 16'h0000; for (fq = 0; fq < 8; fq = fq + 1) if (fj[fq]) pk1 = pk1 | pm[fq]; end
    wire [15:0] pk = mode_l ? pk1 : pk0;
    wire        pv = mode_l ? |bj : |yes_p;
    wire [3:0]  sel = {|(pk & 16'hFF00), |(pk & 16'hF0F0), |(pk & 16'hCCCC), |(pk & 16'hAAAA)};
    wire        sig = |(pk & ~spin);    // new value of the picked spin
    always @(posedge clk) begin
        if (init) r1 <= {init_neg[icnt], 1'b0, icnt};
        else if (run) r1 <= {pv, sig, sel};
        else r1 <= 6'd0;
        if (seedph) spin <= 16'hFFFF;
        else if (init) begin if (init_neg[icnt]) spin[icnt] <= 1'b0; end
        else if (run) spin <= spin ^ pk;
        flip <= run & pv;
    end
    // ---- energy readout (two spins per cycle, read-only taps on hs and spin)
    wire [3:0] ea = {icnt[2:0], 1'b0}, eb = {icnt[2:0], 1'b1};
    reg [HW-1:0] eh0, eh1; reg es0, es1, ev1, ev2, ef1, ef2; reg signed [HW:0] et0, et1;
    always @(posedge clk) begin
        eh0 <= hs_v[ea*HW +: HW]; eh1 <= hs_v[eb*HW +: HW]; es0 <= spin[ea]; es1 <= spin[eb];
        ev1 <= ep; ef1 <= icnt[2:0] == 3'd0;
        et0 <= es0 ? $signed({eh0[HW-1], eh0}) : -$signed({eh0[HW-1], eh0});
        et1 <= es1 ? $signed({eh1[HW-1], eh1}) : -$signed({eh1[HW-1], eh1});
        ev2 <= ev1; ef2 <= ef1;
        if (ev2) esum <= (ef2 ? {(HW+5){1'b0}} : esum) + {{4{et0[HW]}}, et0} + {{4{et1[HW]}}, et1};
    end
endmodule
