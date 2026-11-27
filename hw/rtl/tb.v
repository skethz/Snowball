// Compares the core with the reference vectors. BACKDOOR = 1 preloads the coupling cells instead of sending the J beats.
// Image e: the last result beat of a trial is the summary beat (flips, seed fault, H, trial ID, command), compared in full;
// LEGACY = 1 compares only its low 32 bits (the flip word of image d, for running the image-d core on the same vectors).
// Every received beat is written to got.hex; per trial the bench prints the cycles from the accepted run command to the
// accepted summary beat (core only: no HBM, no mover) minus K.
`timescale 1ns/1ps
module tb;
    parameter G = 125; parameter NB = 64300; parameter NT = 2; parameter BC = 1; parameter FH = 0; parameter BACKDOOR = 0; parameter STALL = 0; parameter PC = 1; parameter CH = 25;
    parameter LEGACY = 0; parameter K = 0;
    localparam N = G * 16; localparam RB = (N + 511) / 512 + 1; localparam NJ = N * 32;
    reg clk = 0, rst = 1; always #1 clk = ~clk;
    reg [511:0] beats [0:NB-1]; reg [511:0] expv [0:NT*RB-1];
    reg [511:0] s_data; reg s_valid = 0; wire s_ready; wire [511:0] m_data; wire m_valid; wire busy; reg m_ready = 1;
    sbw_core #(.G(G), .CH(CH), .BCAST_REG(BC), .FAR_HUB(FH), .PRECMP(PC)) dut (.clk(clk), .rst(rst), .s_data(s_data), .s_valid(s_valid), .s_ready(s_ready),
        .m_data(m_data), .m_valid(m_valid), .m_ready(m_ready), .busy(busy));
    integer bi, ri = 0, bad = 0, badsum = 0, cyc = 0, tcmd = 0, ovmin = 1 << 30, ovmax = -1, fd;
    wire [511:0] cmpmask = (LEGACY && ri % RB == RB - 1) ? {{480{1'b0}}, {32{1'b1}}} : {512{1'b1}};
    initial bi = BACKDOOR ? NJ : 0;
    always @(posedge clk) begin
        cyc <= cyc + 1;
        if (STALL) m_ready <= ($random & 3) != 0;
        if (!rst) begin
            if (s_valid && s_ready) begin
                if (dut.st == 0 && (s_data[511:504] == 8'd6 || s_data[511:504] == 8'd7)) tcmd = cyc;   // run command (idle state; not a seed word)
                bi = bi + 1;
            end
            if (bi < NB && !(STALL && ($random & 7) == 0)) begin s_data <= beats[bi]; s_valid <= 1; end else s_valid <= 0;
            if (m_valid && m_ready) begin
                $fdisplay(fd, "%0128h", m_data);
                if ((m_data & cmpmask) !== (expv[ri] & cmpmask)) begin
                    bad = bad + 1; if (ri % RB == RB - 1) badsum = badsum + 1;
                    $display("MISMATCH beat %0d%s", ri, ri % RB == RB - 1 ? " (summary)" : "");
                end
                ri = ri + 1;
                if (ri % RB == 0) begin
                    $display("trial %0d done at cycle %0d, cmd %0d, flips %0d (expect %0d), H %0d (expect %0d), fault %0d, id %0d, cmd->summary %0d cycles = K + %0d",
                             ri/RB - 1, cyc, m_data[135:128], m_data[30:0], expv[ri-1][30:0], $signed(m_data[63:32]), $signed(expv[ri-1][63:32]), m_data[31],
                             m_data[127:64], cyc - tcmd, cyc - tcmd - K);
                    if (cyc - tcmd - K < ovmin) ovmin = cyc - tcmd - K; if (cyc - tcmd - K > ovmax) ovmax = cyc - tcmd - K;
                end
                if (ri == NT*RB) begin
                    $display("result beats %0d, mismatches %0d (summary beats %0d), core overhead K + %0d..%0d cycles%s", ri, bad, badsum, ovmin, ovmax, LEGACY ? " (legacy compare)" : "");
                    if (bad) $display("FAIL %0d", bad); else $display("PASS");
                    $fclose(fd); $finish;
                end
            end
        end
    end
    initial begin fd = $fopen("got.hex", "w"); $readmemh("beats.hex", beats); $readmemh("expect.hex", expv); repeat (4) @(posedge clk); rst <= 0; end
    genvar c, i, k;
    generate if (BACKDOOR) begin : bd
        for (c = 0; c < G; c = c + 1) begin : bc
            for (i = 0; i < 16; i = i + 1) begin : bs
                for (k = 0; k < (G + 6) / 7; k = k + 1) begin : bk
                    integer a, b; reg [6:0] w;
                    initial begin #1;
                        for (a = 32; a < 64; a = a + 1) begin
                            w = 7'd0;
                            for (b = 0; b < 7; b = b + 1) if (k*7 + b < G) w[b] = beats[(c*16 + i)*32 + (a - 32)][k*7 + b];
                            dut.cl[c].u.sp[i].u.jg[k].u.mem[a] = w;
                        end
                    end
                end
            end
        end
    end endgenerate
endmodule
