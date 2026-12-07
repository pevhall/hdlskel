// sksv_ramface_map_local.sv
// System verilog replica of the VHDL entity ramface_map_local
// (fw/lib/vhdl/ramface/ramface_map_local.vhd): a local memory mapped into the
// ramface address space, i.e. the request local decode followed by the request
// width adapt, the local memory (outside of this module, its request/reply
// are the local_* ports) and the reply width adapt.
//
// Like the VHDL, the width adapters are only implemented for equal widths
// (ramface_rqst_w_adapt / ramface_rply_w_adapt report FAILURE for different
// widths, the sksv_ramface_pkg::ramface_w_adapt_get_latency $fatal is the replica).
// The equal widths path makes the two adapters pure pass through, so this
// replica connects the decode directly to the local ports (with the address
// and byte strobe resizes the adapters would do without any delay).
//
// Latency: RAMFACE_LATENCY = LOCAL_RAMFACE_LATENCY + decode(1)
// (sksv_ramface_pkg::ramface_map_local_get_latency, replica of
// ramface_map_local_ipkg.get_LATENCY).

`default_nettype none

module sksv_ramface_map_local
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter int unsigned RAMFACE_ADDR_W  = 16,
  parameter int unsigned RAMFACE_DATA_W  = 32,
  parameter int unsigned RAMFACE_WREN_W  = RAMFACE_DATA_W/8,

  // base address of the memory in the ramface (word) address space
  parameter int unsigned RAMFACE_LOCAL_BASE_ADDR = 0,

  parameter int unsigned LOCAL_RAMFACE_DEPTH     = 1,
  parameter int unsigned LOCAL_RAMFACE_DATA_W    = RAMFACE_DATA_W,
  parameter int unsigned LOCAL_RAMFACE_WREN_W    = LOCAL_RAMFACE_DATA_W/8,
  parameter int unsigned LOCAL_RAMFACE_LATENCY   = 0,
  // number of address bits of the memory (the VHDL ceil_log2, clamped to 1:
  // system verilog needs non empty packed ranges for a one entry memory)
  parameter int unsigned LOCAL_RAMFACE_ADDR_W    = ($clog2(LOCAL_RAMFACE_DEPTH) < 1 ? 1
                                                   : $clog2(LOCAL_RAMFACE_DEPTH)),

  // replica of the ramface_map_local_ipkg.get_LATENCY default of the VHDL
  parameter int unsigned RAMFACE_LATENCY = sksv_ramface_pkg::ramface_map_local_get_latency(
      RAMFACE_DATA_W, LOCAL_RAMFACE_DATA_W, LOCAL_RAMFACE_LATENCY)
) (
  input  wire logic clk_i,

  input  wire logic ramface_ce_i,
  input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_i,

  // local memory face (the request of the memory in its own address space)
  output Ramface #(LOCAL_RAMFACE_DATA_W, LOCAL_RAMFACE_ADDR_W, LOCAL_RAMFACE_WREN_W)::rqst_t local_ramface_rqst_o,
  output logic local_ramface_rqst_en_rd_o,
  output logic local_ramface_rqst_en_wr_o,

  input  wire Ramface #(LOCAL_RAMFACE_DATA_W)::rply_t local_ramface_rply_i,
  output Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_o
);

  typedef Ramface #(LOCAL_RAMFACE_DATA_W, LOCAL_RAMFACE_ADDR_W, LOCAL_RAMFACE_WREN_W)::rqst_t local_rqst_t;

  // the decode runs on the ramface byte strobe width, the number of its local
  // entries follows from the memory size in bytes (replica of
  // RAMFACE_LOCAL_RAMFACE_DEPTH, the VHDL ceil_div of the wren width ratio)
  localparam int unsigned RAMFACE_LOCAL_RAMFACE_DEPTH =
      sksv_basic_pkg::ceil_div(LOCAL_RAMFACE_DEPTH * RAMFACE_WREN_W, LOCAL_RAMFACE_WREN_W);
  localparam int unsigned DECODE_RAMFACE_ADDR_W =
      ($clog2(RAMFACE_LOCAL_RAMFACE_DEPTH) < 1 ? 1
       : $clog2(RAMFACE_LOCAL_RAMFACE_DEPTH));

  typedef Ramface #(RAMFACE_DATA_W, DECODE_RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t decode_rqst_t;

  decode_rqst_t decode_rqst;
  logic         decode_en_rd;
  logic         decode_en_wr;

  // elaboration checks (replica of the VHDL architecture asserts), final
  // blocks for the reason explained in sksv_mux_1hot.sv
  final begin
    if (LOCAL_RAMFACE_DATA_W != RAMFACE_DATA_W)
      $fatal(1, "sksv_ramface_map_local: width adapt is not implemented, ramface %0d bits, local %0d bits",
        RAMFACE_DATA_W, LOCAL_RAMFACE_DATA_W);
    if (RAMFACE_LATENCY != sksv_ramface_pkg::ramface_map_local_get_latency(RAMFACE_DATA_W, LOCAL_RAMFACE_DATA_W, LOCAL_RAMFACE_LATENCY))
      $fatal(1, "sksv_ramface_map_local: misconfigured RAMFACE_LATENCY %0d, expected %0d (local %0d + decode %0d)",
        RAMFACE_LATENCY,
        sksv_ramface_pkg::ramface_map_local_get_latency(RAMFACE_DATA_W, LOCAL_RAMFACE_DATA_W, LOCAL_RAMFACE_LATENCY),
        LOCAL_RAMFACE_LATENCY, sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY);
  end

  sksv_ramface_rqst_local_decode #(
    .BASE_ADDR           (RAMFACE_LOCAL_BASE_ADDR),
    .RAMFACE_ADDR_W       (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W       (RAMFACE_DATA_W),
    .RAMFACE_WREN_W       (RAMFACE_WREN_W),
    .LOCAL_RAMFACE_DEPTH  (RAMFACE_LOCAL_RAMFACE_DEPTH),
    .LOCAL_RAMFACE_ADDR_W (DECODE_RAMFACE_ADDR_W)
  ) i_decode (
    .clk_i                   (clk_i),
    .ramface_ce_i             (ramface_ce_i),
    .ramface_rqst_i           (ramface_rqst_i),
    .local_ramface_rqst_o     (decode_rqst),
    .local_ramface_rqst_en_wr_o (decode_en_wr),
    .local_ramface_rqst_en_rd_o (decode_en_rd)
  );

  // the equal widths width adapters are pass through, only the address and
  // byte strobe widths change (the VHDL resize through the adapters)
  always_comb begin
    local_rqst_t local_rqst;
    local_rqst      = '0;
    local_rqst.vld  = decode_rqst.vld;
    local_rqst.addr = LOCAL_RAMFACE_ADDR_W'(decode_rqst.addr);
    local_rqst.wren = LOCAL_RAMFACE_WREN_W'(decode_rqst.wren);
    local_rqst.data = decode_rqst.data;
    local_ramface_rqst_o = local_rqst;
  end
  assign local_ramface_rqst_en_rd_o = decode_en_rd;
  assign local_ramface_rqst_en_wr_o = decode_en_wr;

  // the reply width adapt of equal widths is a pass through
  always_comb begin
    Ramface #(RAMFACE_DATA_W)::rply_t rply;
    rply       = '0;
    rply.vld   = local_ramface_rply_i.vld;
    rply.error = local_ramface_rply_i.error;
    rply.data  = RAMFACE_DATA_W'(local_ramface_rply_i.data);
    ramface_rply_o = rply;
  end

endmodule

`default_nettype wire
