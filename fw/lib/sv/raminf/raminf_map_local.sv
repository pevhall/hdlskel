// raminf_map_local.sv
// System verilog replica of the VHDL entity ramface_map_local
// (fw/lib/vhdl/ramface/ramface_map_local.vhd): a local memory mapped into the
// raminf address space, i.e. the request local decode followed by the request
// width adapt, the local memory (outside of this module, its request/reply
// are the local_* ports) and the reply width adapt.
//
// Like the VHDL, the width adapters are only implemented for equal widths
// (ramface_rqst_w_adapt / ramface_rply_w_adapt report FAILURE for different
// widths, the raminf_pkg::raminf_w_adapt_get_latency $fatal is the replica).
// The equal widths path makes the two adapters pure pass through, so this
// replica connects the decode directly to the local ports (with the address
// and byte strobe resizes the adapters would do without any delay).
//
// Latency: RAMINF_LATENCY = LOCAL_RAMINF_LATENCY + decode(1)
// (raminf_pkg::raminf_map_local_get_latency, replica of
// ramface_map_local_ipkg.get_LATENCY).

`default_nettype none

module raminf_map_local
  import basic_pkg::*;
  import raminf_pkg::*; #(
  parameter int unsigned RAMINF_ADDR_W  = 16,
  parameter int unsigned RAMINF_DATA_W  = 32,
  parameter int unsigned RAMINF_WREN_W  = RAMINF_DATA_W/8,

  // base address of the memory in the raminf (word) address space
  parameter int unsigned RAMINF_LOCAL_BASE_ADDR = 0,

  parameter int unsigned LOCAL_RAMINF_DEPTH     = 1,
  parameter int unsigned LOCAL_RAMINF_DATA_W    = RAMINF_DATA_W,
  parameter int unsigned LOCAL_RAMINF_WREN_W    = LOCAL_RAMINF_DATA_W/8,
  parameter int unsigned LOCAL_RAMINF_LATENCY   = 0,
  // number of address bits of the memory (the VHDL ceil_log2, clamped to 1:
  // system verilog needs non empty packed ranges for a one entry memory)
  parameter int unsigned LOCAL_RAMINF_ADDR_W    = (basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH) < 1 ? 1
                                                   : basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH)),

  // replica of the ramface_map_local_ipkg.get_LATENCY default of the VHDL
  parameter int unsigned RAMINF_LATENCY = raminf_pkg::raminf_map_local_get_latency(
      RAMINF_DATA_W, LOCAL_RAMINF_DATA_W, LOCAL_RAMINF_LATENCY)
) (
  input  wire logic clk_i,

  input  wire logic raminf_ce_i,
  input  wire Raminf #(RAMINF_DATA_W, RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t raminf_rqst_i,

  // local memory face (the request of the memory in its own address space)
  output Raminf #(LOCAL_RAMINF_DATA_W, LOCAL_RAMINF_ADDR_W, LOCAL_RAMINF_WREN_W)::rqst_t local_raminf_rqst_o,
  output logic local_raminf_rqst_en_rd_o,
  output logic local_raminf_rqst_en_wr_o,

  input  wire Raminf #(LOCAL_RAMINF_DATA_W)::rply_t local_raminf_rply_i,
  output Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_o
);

  typedef Raminf #(LOCAL_RAMINF_DATA_W, LOCAL_RAMINF_ADDR_W, LOCAL_RAMINF_WREN_W)::rqst_t local_rqst_t;

  // the decode runs on the raminf byte strobe width, the number of its local
  // entries follows from the memory size in bytes (replica of
  // RAMFACE_LOCAL_RAMFACE_DEPTH, the VHDL ceil_div of the wren width ratio)
  localparam int unsigned RAMINF_LOCAL_RAMFACE_DEPTH =
      basic_pkg::ceil_div(LOCAL_RAMINF_DEPTH * RAMINF_WREN_W, LOCAL_RAMINF_WREN_W);
  localparam int unsigned DECODE_RAMINF_ADDR_W =
      (basic_pkg::ceil_log2(RAMINF_LOCAL_RAMFACE_DEPTH) < 1 ? 1
       : basic_pkg::ceil_log2(RAMINF_LOCAL_RAMFACE_DEPTH));

  typedef Raminf #(RAMINF_DATA_W, DECODE_RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t decode_rqst_t;

  decode_rqst_t decode_rqst;
  logic         decode_en_rd;
  logic         decode_en_wr;

  // elaboration checks (replica of the VHDL architecture asserts), final
  // blocks for the reason explained in mux_sel_1hot.sv
  final begin
    if (LOCAL_RAMINF_DATA_W != RAMINF_DATA_W)
      $fatal(1, "raminf_map_local: width adapt is not implemented, raminf %0d bits, local %0d bits",
        RAMINF_DATA_W, LOCAL_RAMINF_DATA_W);
    if (RAMINF_LATENCY != raminf_pkg::raminf_map_local_get_latency(RAMINF_DATA_W, LOCAL_RAMINF_DATA_W, LOCAL_RAMINF_LATENCY))
      $fatal(1, "raminf_map_local: misconfigured RAMINF_LATENCY %0d, expected %0d (local %0d + decode %0d)",
        RAMINF_LATENCY,
        raminf_pkg::raminf_map_local_get_latency(RAMINF_DATA_W, LOCAL_RAMINF_DATA_W, LOCAL_RAMINF_LATENCY),
        LOCAL_RAMINF_LATENCY, raminf_pkg::RAMINF_RQST_LOCAL_DECODE_LATENCY);
  end

  raminf_rqst_local_decode #(
    .BASE_ADDR           (RAMINF_LOCAL_BASE_ADDR),
    .RAMINF_ADDR_W       (RAMINF_ADDR_W),
    .RAMINF_DATA_W       (RAMINF_DATA_W),
    .RAMINF_WREN_W       (RAMINF_WREN_W),
    .LOCAL_RAMINF_DEPTH  (RAMINF_LOCAL_RAMFACE_DEPTH),
    .LOCAL_RAMINF_ADDR_W (DECODE_RAMINF_ADDR_W)
  ) i_decode (
    .clk_i                   (clk_i),
    .raminf_ce_i             (raminf_ce_i),
    .raminf_rqst_i           (raminf_rqst_i),
    .local_raminf_rqst_o     (decode_rqst),
    .local_raminf_rqst_en_wr_o (decode_en_wr),
    .local_raminf_rqst_en_rd_o (decode_en_rd)
  );

  // the equal widths width adapters are pass through, only the address and
  // byte strobe widths change (the VHDL resize through the adapters)
  always_comb begin
    local_rqst_t local_rqst;
    local_rqst      = '0;
    local_rqst.vld  = decode_rqst.vld;
    local_rqst.addr = LOCAL_RAMINF_ADDR_W'(decode_rqst.addr);
    local_rqst.wren = LOCAL_RAMINF_WREN_W'(decode_rqst.wren);
    local_rqst.data = decode_rqst.data;
    local_raminf_rqst_o = local_rqst;
  end
  assign local_raminf_rqst_en_rd_o = decode_en_rd;
  assign local_raminf_rqst_en_wr_o = decode_en_wr;

  // the reply width adapt of equal widths is a pass through
  always_comb begin
    Raminf #(RAMINF_DATA_W)::rply_t rply;
    rply       = '0;
    rply.vld   = local_raminf_rply_i.vld;
    rply.error = local_raminf_rply_i.error;
    rply.data  = RAMINF_DATA_W'(local_raminf_rply_i.data);
    raminf_rply_o = rply;
  end

endmodule

`default_nettype wire
