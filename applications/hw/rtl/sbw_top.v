// Block-design wrapper of the Snowball-W core (AXI-Stream in/out, active-low reset). Geometry: G groups, B coupling
// planes per sign, field width HW, XB extra threshold bits (1,536-spin configuration: 96, 1, 13, 1; 688-spin: 43, 6, 18, 7).
// Both configurations have field latency 4 / 5: the core's BCAST_REG 1 and FAR_HUB 1 (the default here).
`timescale 1ns/1ps
module sbw_top #(parameter G = 96, parameter B = 1, parameter HW = 13, parameter XB = 1, parameter FAR_HUB = 1, parameter PRECMP = 1) (
    (* X_INTERFACE_INFO = "xilinx.com:signal:clock:1.0 clk CLK", X_INTERFACE_PARAMETER = "ASSOCIATED_BUSIF s_axis:m_axis, ASSOCIATED_RESET rst_n" *) input wire clk,
    (* X_INTERFACE_INFO = "xilinx.com:signal:reset:1.0 rst_n RST", X_INTERFACE_PARAMETER = "POLARITY ACTIVE_LOW" *) input wire rst_n,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TDATA" *)  input  wire [511:0] s_axis_tdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TKEEP" *)  input  wire [63:0]  s_axis_tkeep,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TSTRB" *)  input  wire [63:0]  s_axis_tstrb,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TLAST" *)  input  wire         s_axis_tlast,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TVALID" *) input  wire         s_axis_tvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 s_axis TREADY" *) output wire         s_axis_tready,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 m_axis TDATA" *)  output wire [511:0] m_axis_tdata,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 m_axis TKEEP" *)  output wire [63:0]  m_axis_tkeep,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 m_axis TSTRB" *)  output wire [63:0]  m_axis_tstrb,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 m_axis TLAST" *)  output wire         m_axis_tlast,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 m_axis TVALID" *) output wire         m_axis_tvalid,
    (* X_INTERFACE_INFO = "xilinx.com:interface:axis:1.0 m_axis TREADY" *) input  wire         m_axis_tready
);
    // registered input stage (skid-free: the core is ready whenever it is not running, and one beat is held here)
    reg rst; always @(posedge clk) rst <= ~rst_n;
    reg [511:0] d; reg v; wire core_ready;
    assign s_axis_tready = !v || core_ready;
    always @(posedge clk) begin
        if (rst) v <= 1'b0;
        else if (s_axis_tready) begin v <= s_axis_tvalid; d <= s_axis_tdata; end
    end
    assign m_axis_tkeep = {64{1'b1}}; assign m_axis_tstrb = {64{1'b1}}; assign m_axis_tlast = 1'b0;
    sbw_core #(.G(G), .B(B), .HW(HW), .XB(XB), .FAR_HUB(FAR_HUB), .PRECMP(PRECMP)) core (.clk(clk), .rst(rst), .s_data(d), .s_valid(v), .s_ready(core_ready),
        .m_data(m_axis_tdata), .m_valid(m_axis_tvalid), .m_ready(m_axis_tready), .busy());
endmodule
