// raminf_regs_k.sv
// Replica of the VHDL ramface_regs_k.vhd (fw/lib/vhdl/ramface/ramface_regs_k.vhd).
// Read only register bank mapped on the raminf bus.
//
// The VHDL generic REGS_K_INT (integer_vector, register i at flat word i) is
// mapped to the packed parameter REGS_K_FLAT: register i occupies
// REGS_K_FLAT[i*REGS_DATA_W +: REGS_DATA_W] (the VHDL to_flat puts element 0
// at the least significant slice).

`default_nettype none

module raminf_regs_k
  import basic_pkg::*;
  import raminf_pkg::*; #(
  parameter int unsigned BASE_ADDR       = 0,
  parameter int unsigned RAMINF_ADDR_W   = 16,
  parameter int unsigned RAMINF_DATA_W   = 64,
  parameter int unsigned RAMINF_WREN_W   = RAMINF_DATA_W/8,
  parameter int unsigned RAMINF_LATENCY  = raminf_pkg::RAMINF_REGS_LATENCY,

  parameter int unsigned REGS_DATA_W     = 32,
  parameter int unsigned REGS_LEN        = 1,
  parameter logic [REGS_LEN*REGS_DATA_W-1:0] REGS_K_FLAT = '0
) (
  input  wire logic clk_i,

  input  wire logic raminf_ce_i,
  input  wire Raminf #(RAMINF_DATA_W, RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t raminf_rqst_i,
  output Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_o
);

  localparam int unsigned LOCAL_RAMINF_DEPTH  = raminf_pkg::raminf_get_local_depth(REGS_LEN, REGS_DATA_W, RAMINF_DATA_W);
  // minimum of 1: a 1 entry bank has ceil_log2(1) = 0 address bits, a zero
  // width packed range is not legal system verilog (the vhdl tolerates the
  // empty range), the single bit of a 1 entry bank carries the address 0
  localparam int unsigned LOCAL_RAMINF_ADDR_W = (basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH) < 1)
                                                ? 1 : basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH);
  localparam int unsigned REG_PER_RAMINF      = RAMINF_DATA_W / REGS_DATA_W;

  typedef Raminf #(RAMINF_DATA_W, LOCAL_RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t local_rqst_t;
  typedef Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_t;

  // elaboration checks (replica of the VHDL architecture asserts), final
  // blocks for the reason explained in mux_sel_1hot.sv
  final begin
    if (REGS_DATA_W > RAMINF_DATA_W)
      $fatal(1, "raminf_regs_k: REGS_DATA_W(%0d) > RAMINF_DATA_W(%0d) not yet implemented", REGS_DATA_W, RAMINF_DATA_W);
    if (RAMINF_LATENCY != raminf_pkg::RAMINF_REGS_LATENCY)
      $fatal(1, "raminf_regs_k: RAMINF_LATENCY(%0d) != %0d not yet implemented", RAMINF_LATENCY, raminf_pkg::RAMINF_REGS_LATENCY);
  end

  // replica of the get_ROM function: register idx_reg = ii*REG_PER_RAMINF+JJ
  logic [RAMINF_DATA_W-1:0] rom [0:LOCAL_RAMINF_DEPTH-1];
  always_comb begin
    for (int ii = 0; ii < LOCAL_RAMINF_DEPTH; ii++) begin
      for (int jj = 0; jj < REG_PER_RAMINF; jj++) begin
        int unsigned idx_reg;
        idx_reg = ii*REG_PER_RAMINF + jj;
        rom[ii][jj*REGS_DATA_W +: REGS_DATA_W] = (idx_reg < REGS_LEN) ? REGS_K_FLAT[idx_reg*REGS_DATA_W +: REGS_DATA_W] : '0;
      end
    end
  end

  local_rqst_t local_raminf_rqst;
  logic        local_raminf_rqst_en_rd;
  logic        local_raminf_rqst_en_wr_unused;
  raminf_rply_t       raminf_rply = '0;

  raminf_rqst_local_decode #(
    .BASE_ADDR          (BASE_ADDR),
    .RAMINF_ADDR_W      (RAMINF_ADDR_W),
    .RAMINF_DATA_W      (RAMINF_DATA_W),
    .RAMINF_WREN_W      (RAMINF_WREN_W),
    .LOCAL_RAMINF_DEPTH (LOCAL_RAMINF_DEPTH),
    .LOCAL_RAMINF_ADDR_W(LOCAL_RAMINF_ADDR_W)
  ) i_raminf_rqst_decode (
    .clk_i                  (clk_i),
    .raminf_ce_i            (raminf_ce_i),
    .raminf_rqst_i          (raminf_rqst_i),
    .local_raminf_rqst_o    (local_raminf_rqst),
    .local_raminf_rqst_en_wr_o (local_raminf_rqst_en_wr_unused),
    .local_raminf_rqst_en_rd_o (local_raminf_rqst_en_rd)
  );

  always_ff @(posedge clk_i) begin
    if (raminf_ce_i) begin
      raminf_rply.vld   <= local_raminf_rqst_en_rd;
      raminf_rply.error <= 1'b0;
      if (local_raminf_rqst_en_rd) begin
        raminf_rply.data <= rom[local_raminf_rqst.addr];
      end
    end
  end

  assign raminf_rply_o = raminf_rply;

endmodule

`default_nettype wire
