// sksv_ramface_regs_k.sv
// Replica of the VHDL ramface_regs_k.vhd (fw/lib/vhdl/ramface/ramface_regs_k.vhd).
// Read only register bank mapped on the ramface bus.
//
// The VHDL generic REGS_K_INT (integer_vector, register i at flat word i) is
// mapped to the packed parameter REGS_K_FLAT: register i occupies
// REGS_K_FLAT[i*REGS_DATA_W +: REGS_DATA_W] (the VHDL to_flat puts element 0
// at the least significant slice).

`default_nettype none

module sksv_ramface_regs_k
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter int unsigned BASE_ADDR       = 0,
  parameter int unsigned RAMFACE_ADDR_W   = 16,
  parameter int unsigned RAMFACE_DATA_W   = 64,
  parameter int unsigned RAMFACE_WREN_W   = RAMFACE_DATA_W/8,
  parameter int unsigned RAMFACE_LATENCY  = sksv_ramface_pkg::RAMFACE_REGS_LATENCY,

  parameter int unsigned REGS_DATA_W     = 32,
  parameter int unsigned REGS_LEN        = 1,
  parameter logic [REGS_LEN*REGS_DATA_W-1:0] REGS_K_FLAT = '0
) (
  input  wire logic clk_i,

  input  wire logic ramface_ce_i,
  input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_i,
  output Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_o
);

  localparam int unsigned LOCAL_RAMFACE_DEPTH  = sksv_ramface_pkg::ramface_get_local_depth(REGS_LEN, REGS_DATA_W, RAMFACE_DATA_W);
  // minimum of 1: a 1 entry bank has $clog2(1) = 0 address bits, a zero
  // width packed range is not legal system verilog (the vhdl tolerates the
  // empty range), the single bit of a 1 entry bank carries the address 0
  localparam int unsigned LOCAL_RAMFACE_ADDR_W = ($clog2(LOCAL_RAMFACE_DEPTH) < 1)
                                                ? 1 : $clog2(LOCAL_RAMFACE_DEPTH);
  localparam int unsigned REG_PER_RAMFACE      = RAMFACE_DATA_W / REGS_DATA_W;

  typedef Ramface #(RAMFACE_DATA_W, LOCAL_RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t local_rqst_t;
  typedef Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_t;

  // elaboration checks (replica of the VHDL architecture asserts), final
  // blocks for the reason explained in sksv_mux_1hot.sv
  final begin
    if (REGS_DATA_W > RAMFACE_DATA_W)
      $fatal(1, "sksv_ramface_regs_k: REGS_DATA_W(%0d) > RAMFACE_DATA_W(%0d) not yet implemented", REGS_DATA_W, RAMFACE_DATA_W);
    if (RAMFACE_LATENCY != sksv_ramface_pkg::RAMFACE_REGS_LATENCY)
      $fatal(1, "sksv_ramface_regs_k: RAMFACE_LATENCY(%0d) != %0d not yet implemented", RAMFACE_LATENCY, sksv_ramface_pkg::RAMFACE_REGS_LATENCY);
  end

  // replica of the get_ROM function: register idx_reg = ii*REG_PER_RAMFACE+JJ
  logic [RAMFACE_DATA_W-1:0] rom [0:LOCAL_RAMFACE_DEPTH-1];
  always_comb begin
    for (int ii = 0; ii < LOCAL_RAMFACE_DEPTH; ii++) begin
      for (int jj = 0; jj < REG_PER_RAMFACE; jj++) begin
        int unsigned idx_reg;
        idx_reg = ii*REG_PER_RAMFACE + jj;
        rom[ii][jj*REGS_DATA_W +: REGS_DATA_W] = (idx_reg < REGS_LEN) ? REGS_K_FLAT[idx_reg*REGS_DATA_W +: REGS_DATA_W] : '0;
      end
    end
  end

  local_rqst_t local_ramface_rqst;
  logic        local_ramface_rqst_en_rd;
  logic        local_ramface_rqst_en_wr_unused;
  ramface_rply_t       ramface_rply = '0;

  sksv_ramface_rqst_local_decode #(
    .BASE_ADDR          (BASE_ADDR),
    .RAMFACE_ADDR_W      (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W      (RAMFACE_DATA_W),
    .RAMFACE_WREN_W      (RAMFACE_WREN_W),
    .LOCAL_RAMFACE_DEPTH (LOCAL_RAMFACE_DEPTH),
    .LOCAL_RAMFACE_ADDR_W(LOCAL_RAMFACE_ADDR_W)
  ) i_ramface_rqst_decode (
    .clk_i                  (clk_i),
    .ramface_ce_i            (ramface_ce_i),
    .ramface_rqst_i          (ramface_rqst_i),
    .local_ramface_rqst_o    (local_ramface_rqst),
    .local_ramface_rqst_en_wr_o (local_ramface_rqst_en_wr_unused),
    .local_ramface_rqst_en_rd_o (local_ramface_rqst_en_rd)
  );

  always_ff @(posedge clk_i) begin
    if (ramface_ce_i) begin
      ramface_rply.vld   <= local_ramface_rqst_en_rd;
      ramface_rply.error <= 1'b0;
      if (local_ramface_rqst_en_rd) begin
        ramface_rply.data <= rom[local_ramface_rqst.addr];
      end
    end
  end

  assign ramface_rply_o = ramface_rply;

endmodule

`default_nettype wire
