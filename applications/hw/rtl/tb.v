// Compares the core with the reference vectors of app_gen (beat contract hw/host/app_beats.hpp). BACKDOOR = 1 preloads the
// coupling cells of the 2B planes instead of sending the op1 beats (the first 2B * 16G * 32 beats, order plane, slot, address).
// The last result beat of a launch is the summary beat (flips, seed fault, H, trial ID, command), compared in full like every
// spin beat. Every received beat is written to got.hex; per launch the bench prints the cycles from the accepted run command to
// the accepted summary beat (core only: no HBM, no mover) minus K.
// Checks besides the beats: in every wait, run and flush cycle the real-spin mask act_l of every cluster equals slot < n of the
// last op3 sent (the mask must have settled through its distribution chain); a watchdog ends a hung run after LIMIT cycles
// (printed as FAIL without a "result beats" line).
`timescale 1ns/1ps
module tb;
    parameter G = 8; parameter B = 1; parameter HW = 9; parameter XB = 1;
    parameter NB = 1; parameter NT = 1; parameter BC = 1; parameter FH = 1; parameter BACKDOOR = 0; parameter STALL = 0; parameter PC = 1; parameter CH = 25;
    parameter K = 0;
    localparam N = G * 16; localparam RB = (N + 511) / 512 + 1; localparam NJ = 2 * B * N * 32;
    localparam integer LIMIT = 4 * NB + NT * (K + 4 * G + 1000);   // beats (with stalls), then per launch: seeds, init, wait, run, flush, results
    reg clk = 0, rst = 1; always #1 clk = ~clk;
    reg [511:0] beats [0:NB-1]; reg [511:0] expv [0:NT*RB-1];
    reg [511:0] s_data; reg s_valid = 0; wire s_ready; wire [511:0] m_data; wire m_valid; wire busy; reg m_ready = 1;
    sbw_core #(.G(G), .B(B), .HW(HW), .XB(XB), .CH(CH), .BCAST_REG(BC), .FAR_HUB(FH), .PRECMP(PC)) dut (.clk(clk), .rst(rst), .s_data(s_data), .s_valid(s_valid), .s_ready(s_ready),
        .m_data(m_data), .m_valid(m_valid), .m_ready(m_ready), .busy(busy));
    integer bi, ri = 0, bad = 0, badsum = 0, cyc = 0, tcmd = 0, ovmin = 1 << 30, ovmax = -1, fd;
    integer actn = 0, actbad = 0, t3 = 0, gap = 1 << 30; reg [11:0] n_tb = 0;   // act check; op3 -> run start
    initial bi = BACKDOOR ? NJ : 0;
    always @(posedge clk) begin
        cyc <= cyc + 1;
        if (STALL) m_ready <= ($random & 3) != 0;
        if (cyc > LIMIT) begin
            $display("watchdog: %0d of %0d result beats after %0d cycles (limit %0d)", ri, NT*RB, cyc, LIMIT); $display("FAIL watchdog"); $finish;
        end
        if (!rst && dut.st == 4 && cyc - t3 < gap) gap = cyc - t3;
        if (!rst) begin
            if (s_valid && s_ready) begin
                if (dut.st == 0 && (s_data[511:504] == 8'd6 || s_data[511:504] == 8'd7)) tcmd = cyc;   // run command (idle state; not a seed word)
                if (dut.st == 0 && s_data[511:504] == 8'd3) begin n_tb = s_data[75:64]; t3 = cyc; end
                bi = bi + 1;
            end
            if (bi < NB && !(STALL && ($random & 7) == 0)) begin s_data <= beats[bi]; s_valid <= 1; end else s_valid <= 0;
            if (m_valid && m_ready) begin
                $fdisplay(fd, "%0128h", m_data);
                if (m_data !== expv[ri]) begin
                    bad = bad + 1; if (ri % RB == RB - 1) badsum = badsum + 1;
                    $display("MISMATCH beat %0d%s", ri, ri % RB == RB - 1 ? " (summary)" : "");
                end
                ri = ri + 1;
                if (ri % RB == 0) begin
                    $display("launch %0d done at cycle %0d, cmd %0d, flips %0d (expect %0d), H %0d (expect %0d), fault %0d, id %0d, cmd->summary %0d cycles = K + %0d",
                             ri/RB - 1, cyc, m_data[135:128], m_data[30:0], expv[ri-1][30:0], $signed(m_data[63:32]), $signed(expv[ri-1][63:32]), m_data[31],
                             m_data[127:64], cyc - tcmd, cyc - tcmd - K);
                    if (cyc - tcmd - K < ovmin) ovmin = cyc - tcmd - K; if (cyc - tcmd - K > ovmax) ovmax = cyc - tcmd - K;
                end
                if (ri == NT*RB) begin
                    $display("act check: %0d cluster-cycles in wait, run and flush, %0d wrong, op3 -> run start >= %0d cycles", actn, actbad, gap);
                    $display("result beats %0d, mismatches %0d (summary beats %0d), core overhead K + %0d..%0d cycles", ri, bad, badsum, ovmin, ovmax);
                    if (bad || actbad) $display("FAIL %0d", bad + actbad); else $display("PASS");
                    $fclose(fd); $finish;
                end
            end
        end
    end
    initial begin fd = $fopen("got.hex", "w"); $readmemh("beats.hex", beats); $readmemh("expect.hex", expv); repeat (4) @(posedge clk); rst <= 0; end
    genvar p, c, i, k;
    generate for (c = 0; c < G; c = c + 1) begin : ac
        integer j;
        always @(posedge clk) if (!rst && (dut.st == 3 || dut.st == 4 || dut.st == 5)) begin
            actn = actn + 1;
            for (j = 0; j < 16; j = j + 1) if (dut.cl[c].u.act_l[j] !== (c * 16 + j < n_tb)) actbad = actbad + 1;
        end
    end endgenerate
    generate if (BACKDOOR) begin : bd
        for (p = 0; p < 2 * B; p = p + 1) begin : bp
            for (c = 0; c < G; c = c + 1) begin : bc
                for (i = 0; i < 16; i = i + 1) begin : bs
                    for (k = 0; k < (G + 6) / 7; k = k + 1) begin : bk
                        integer a, b; reg [6:0] w;
                        initial begin #1;
                            for (a = 32; a < 64; a = a + 1) begin
                                w = 7'd0;
                                for (b = 0; b < 7; b = b + 1) if (k*7 + b < G) w[b] = beats[(p*N + c*16 + i)*32 + (a - 32)][k*7 + b];
                                dut.cl[c].u.sp[i].u.pp[p].jg[k].u.mem[a] = w;
                            end
                        end
                    end
                end
            end
        end
    end endgenerate
endmodule
