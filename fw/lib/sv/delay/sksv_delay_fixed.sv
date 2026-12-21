// sksv_delay_fixed.sv
// Replica of the VHDL delay_fixed.vhd (fw/lib/vhdl/delay_fixed.vhd).
// DELAY register stages (gated by ce_i) of a DATA_W wide word.
//
// A general purpose module (it knows nothing about the ramface protocol), so it
// lives in the general library under fw/lib/sv/delay, not in fw/lib/sv/ramface.

`default_nettype none

module sksv_delay_fixed #(
  parameter int unsigned DELAY  = 0,
  parameter int unsigned DATA_W = 1
) (
  input  wire logic              clk_i,
  input  wire logic              ce_i,

  input  wire logic [DATA_W-1:0] src_data_i,
  output logic  [DATA_W-1:0]     dst_data_o
);

  if (DELAY == 0) begin : g_pass
    assign dst_data_o = src_data_i;
  end else begin : g_pipe
    logic [DATA_W-1:0] z_data [0:DELAY-1] = '{default: '0};
    always_ff @(posedge clk_i) begin
      if (ce_i) begin
        // blocking, every entry written once from the inputs (verilator does
        // not allow delayed assignments to arrays inside for loops)
        for (int ii = int'(DELAY)-1; ii > 0; ii--) z_data[ii] = z_data[ii-1];
        z_data[0] = src_data_i;
      end
    end
    assign dst_data_o = z_data[DELAY-1];
  end : g_pipe

endmodule

`default_nettype wire
