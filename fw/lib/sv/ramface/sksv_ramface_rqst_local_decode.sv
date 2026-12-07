// sksv_ramface_rqst_local_decode.sv
// Replica of the VHDL ramface_rqst_local_decode.vhd
// (fw/lib/vhdl/ramface/ramface_rqst_local_decode.vhd).
//
// Registers the incoming request when its address falls in
// [BASE_ADDR, BASE_ADDR+LOCAL_RAMFACE_DEPTH) and translates it to the local
// (truncated) address space. Latency 1 (see sksv_ramface_pkg).

`default_nettype none

module sksv_ramface_rqst_local_decode
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter int unsigned BASE_ADDR           = 0,
  parameter int unsigned RAMFACE_ADDR_W       = 16,
  parameter int unsigned RAMFACE_DATA_W       = 64,
  parameter int unsigned RAMFACE_WREN_W       = RAMFACE_DATA_W/8,
  parameter int unsigned LOCAL_RAMFACE_DEPTH  = 1,
  parameter int unsigned LOCAL_RAMFACE_ADDR_W = $clog2(LOCAL_RAMFACE_DEPTH)
) (
  input  wire logic clk_i,

  input  wire logic ramface_ce_i,
  input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W,      RAMFACE_WREN_W)::rqst_t ramface_rqst_i,
  output Ramface #(RAMFACE_DATA_W, LOCAL_RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t local_ramface_rqst_o,
  output logic local_ramface_rqst_en_wr_o,
  output logic local_ramface_rqst_en_rd_o
);

  localparam int unsigned ADDR_END = BASE_ADDR + LOCAL_RAMFACE_DEPTH;

  typedef Ramface #(RAMFACE_DATA_W, LOCAL_RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t local_rqst_t;

  local_rqst_t local_rqst      = '0;
  logic        local_rqst_wr   = 1'b0;
  logic        local_rqst_rd   = 1'b0;

  // elaboration check (replica of the VHDL architecture asserts), a final
  // block for the reason explained in sksv_mux_1hot.sv
  final begin
    if ($clog2(BASE_ADDR + LOCAL_RAMFACE_DEPTH) > RAMFACE_ADDR_W) begin
      $fatal(1, "RAMFACE_ADDR_W too small need %0d but only have %0d",
        $clog2(BASE_ADDR + LOCAL_RAMFACE_DEPTH), RAMFACE_ADDR_W);
    end
  end

  always_ff @(posedge clk_i) begin
    if (ramface_ce_i) begin
      logic en_v;
      logic [RAMFACE_ADDR_W-1:0] base_lv = RAMFACE_ADDR_W'(BASE_ADDR);
      logic [RAMFACE_ADDR_W-1:0] end_lv  = RAMFACE_ADDR_W'(ADDR_END);
      logic [RAMFACE_ADDR_W-1:0] addr_diff;

      en_v = ramface_rqst_i.vld
           && (ramface_rqst_i.addr >= base_lv)
           && (ramface_rqst_i.addr <   end_lv);

      addr_diff = ramface_rqst_i.addr - base_lv; // wraps like the VHDL wrap_to_uns

      local_rqst.vld  <= en_v;
      local_rqst.addr <= addr_diff[LOCAL_RAMFACE_ADDR_W-1:0];
      if (en_v) local_rqst.wren <= ramface_rqst_i.wren;
      else      local_rqst.wren <= '0;
      local_rqst.data <= ramface_rqst_i.data;

      local_rqst_wr <= en_v &&  (|ramface_rqst_i.wren);
      local_rqst_rd <= en_v && !(|ramface_rqst_i.wren);
    end
  end

  assign local_ramface_rqst_o       = local_rqst;
  assign local_ramface_rqst_en_wr_o = local_rqst_wr;
  assign local_ramface_rqst_en_rd_o = local_rqst_rd;

endmodule

`default_nettype wire
