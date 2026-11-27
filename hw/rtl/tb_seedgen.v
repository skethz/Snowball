// Unit test of sbw_seedgen (image e): for every ID of ids.hex, start the generator and compare the NB beats with gseeds.hex and
// the fault flag with gfault.hex; reports mismatching beats, wrong flags and the start-to-first-beat latency.
`timescale 1ns/1ps
module tb_seedgen;
    parameter NID = 1; parameter G = 125;
    localparam N = G * 16, NV = N + G, NB = (NV + 15) / 16;
    reg clk = 0; always #1 clk = ~clk;
    reg [63:0] ids [0:NID-1]; reg [511:0] expv [0:NID*NB-1]; reg [3:0] flt [0:NID-1];
    reg start = 0; reg [63:0] id = 64'd0;
    wire [511:0] data; wire valid, fault;
    sbw_seedgen #(.NV(NV), .NB(NB)) dut (.clk(clk), .start(start), .id(id), .data(data), .valid(valid), .fault(fault));
    integer t = 0, b = 0, bad = 0, badf = 0, nf = 0, cyc = 0, t0 = 0, lat = -1, latmin = 1 << 30, latmax = -1, gap = 0;
    localparam S_GO = 0, S_RX = 1, S_FL = 2;
    reg [1:0] s = S_GO;
    always @(posedge clk) begin
        cyc <= cyc + 1; start <= 1'b0; id <= {$random, $random};          // the ID bus carries other data outside start
        case (s)
        S_GO: if (cyc > 3) begin start <= 1'b1; id <= ids[t]; t0 <= cyc; b <= 0; gap <= 0; s <= S_RX; end
        S_RX: if (valid) begin
                if (data !== expv[t*NB + b]) begin bad = bad + 1; if (bad <= 5) $display("MISMATCH id %016h beat %0d", ids[t], b); end
                if (b == 0) begin lat = cyc - t0; if (lat < latmin) latmin = lat; if (lat > latmax) latmax = lat; end
                if (b == NB - 1) s <= S_FL;
                b <= b + 1;
              end else if (b != 0) begin bad = bad + 1; $display("GAP id %016h after beat %0d", ids[t], b); s <= S_FL; end
        S_FL: begin
                gap <= gap + 1;
                if (gap == 2) begin
                    if (fault !== flt[t][0]) begin badf = badf + 1; $display("FAULT FLAG id %016h got %b expect %0d", ids[t], fault, flt[t]); end
                    nf = nf + flt[t][0];
                    if (t == NID - 1) begin
                        $display("seedgen: %0d IDs, %0d beats compared, %0d beat mismatches, %0d fault-flag errors, %0d IDs with a fault, latency %0d..%0d cycles",
                                 NID, NID*NB, bad, badf, nf, latmin, latmax);
                        if (bad || badf) $display("FAIL"); else $display("PASS");
                        $finish;
                    end
                    t <= t + 1; s <= S_GO;
                end
              end
        endcase
    end
    initial begin $readmemh("ids.hex", ids); $readmemh("gseeds.hex", expv); $readmemh("gfault.hex", flt); end
endmodule
