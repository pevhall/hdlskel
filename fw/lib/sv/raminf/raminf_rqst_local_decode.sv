// raminf_rqst_local_decode.sv
// Replica of the VHDL ramface_rqst_local_decode.vhd
// (fw/lib/vhdl/ramface/ramface_rqst_local_decode.vhd).
//
// Registers the incoming request when its address falls in
// [BASE_ADDR, BASE_ADDR+LOCAL_RAMINF_DEPTH) and translates it to the local
// (truncated) address space. Latency 1 (see raminf_pkg).

`default_nettype none

module raminf_rqst_local_decode
  import basic_pkg::*;
  import raminf_pkg::*; #(
  parameter int unsigned BASE_ADDR           = 0,
  parameter int unsigned RAMINF_ADDR_W       = 16,
  parameter int unsigned RAMINF_DATA_W       = 64,
  parameter int unsigned RAMINF_WREN_W       = RAMINF_DATA_W/8,
  parameter int unsigned LOCAL_RAMINF_DEPTH  = 1,
  parameter int unsigned LOCAL_RAMINF_ADDR_W = basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH)
) (
  input  wire logic clk_i,

  input  wire logic raminf_ce_i,
  input  wire Raminf #(RAMINF_DATA_W, RAMINF_ADDR_W,      RAMINF_WREN_W)::rqst_t raminf_rqst_i,
  output Raminf #(RAMINF_DATA_W, LOCAL_RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t local_raminf_rqst_o,
  output logic local_raminf_rqst_en_wr_o,
  output logic local_raminf_rqst_en_rd_o
);

  localparam int unsigned ADDR_END = BASE_ADDR + LOCAL_RAMINF_DEPTH;

  typedef Raminf #(RAMINF_DATA_W, LOCAL_RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t local_rqst_t;

  local_rqst_t local_rqst      = '0;
  logic        local_rqst_wr   = 1'b0;
  logic        local_rqst_rd   = 1'b0;

  // elaboration check (replica of the VHDL architecture asserts), a final
  // block for the reason explained in mux_sel_1hot.sv
  final begin
    if (basic_pkg::ceil_log2(BASE_ADDR + LOCAL_RAMINF_DEPTH) > RAMINF_ADDR_W) begin
      $fatal(1, "RAMINF_ADDR_W too small need %0d but only have %0d",
        basic_pkg::ceil_log2(BASE_ADDR + LOCAL_RAMINF_DEPTH), RAMINF_ADDR_W);
    end
  end

  always_ff @(posedge clk_i) begin
    if (raminf_ce_i) begin
      logic en_v;
      logic [RAMINF_ADDR_W-1:0] base_lv = RAMINF_ADDR_W'(BASE_ADDR);
      logic [RAMINF_ADDR_W-1:0] end_lv  = RAMINF_ADDR_W'(ADDR_END);
      logic [RAMINF_ADDR_W-1:0] addr_diff;

      en_v = raminf_rqst_i.vld
           && (raminf_rqst_i.addr >= base_lv)
           && (raminf_rqst_i.addr <   end_lv);

      addr_diff = raminf_rqst_i.addr - base_lv; // wraps like the VHDL wrap_to_uns

      local_rqst.vld  <= en_v;
      local_rqst.addr <= addr_diff[LOCAL_RAMINF_ADDR_W-1:0];
      if (en_v) local_rqst.wren <= raminf_rqst_i.wren;
      else      local_rqst.wren <= '0;
      local_rqst.data <= raminf_rqst_i.data;

      local_rqst_wr <= en_v &&  (|raminf_rqst_i.wren);
      local_rqst_rd <= en_v && !(|raminf_rqst_i.wren);
    end
  end

  assign local_raminf_rqst_o       = local_rqst;
  assign local_raminf_rqst_en_wr_o = local_rqst_wr;
  assign local_raminf_rqst_en_rd_o = local_rqst_rd;

endmodule

`default_nettype wire
