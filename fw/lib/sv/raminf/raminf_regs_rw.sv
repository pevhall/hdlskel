// raminf_regs_rw.sv
// Replica of the VHDL ramface_regs_rw.vhd (fw/lib/vhdl/ramface/ramface_regs_rw.vhd).
// Read/write register bank mapped on the raminf bus.
//
// The VHDL generic REGS_WR_DATA_INIT_VEC_INT (integer_vector, register i at
// flat word i, zeros when the vector is empty or beyond its length) is mapped
// to the packed parameter REGS_WR_INIT_FLAT: register i occupies
// REGS_WR_INIT_FLAT[i*REGS_DATA_W +: REGS_DATA_W] (default '0 replicates the
// empty vector case).

`default_nettype none

module raminf_regs_rw
  import basic_pkg::*;
  import raminf_pkg::*; #(
  parameter int unsigned BASE_ADDR       = 0,
  parameter int unsigned RAMINF_ADDR_W   = 16,
  parameter int unsigned RAMINF_DATA_W   = 64,
  parameter int unsigned RAMINF_WREN_W   = RAMINF_DATA_W/8,

  parameter int unsigned REGS_LEN        = 1,
  parameter int unsigned REGS_DATA_W     = 32,
  parameter int unsigned RAMINF_LATENCY  = raminf_pkg::RAMINF_REGS_LATENCY,
  parameter logic [REGS_LEN*REGS_DATA_W-1:0] REGS_WR_INIT_FLAT = '0
) (
  input  wire logic clk_i,

  input  wire logic raminf_ce_i,
  input  wire Raminf #(RAMINF_DATA_W, RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t raminf_rqst_i,
  output Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_o,

  // register face, flat packed vectors: register ii at bit ii*REGS_DATA_W,
  // byte strobe bb of register ii at bit ii*REGS_WREN_W + bb (the convention
  // of the system verilog library: flat packed arrays on every signal that is
  // not mapped in a memory component)
  output logic [REGS_LEN*REGS_DATA_W*RAMINF_WREN_W/RAMINF_DATA_W-1:0] regs_wr_wren_o,
  output logic [REGS_LEN*REGS_DATA_W-1:0] regs_wr_data_o,
  input  wire logic [REGS_LEN*REGS_DATA_W-1:0] regs_rd_data_i
);

  localparam int unsigned WORD_W            = RAMINF_DATA_W / RAMINF_WREN_W;
  localparam int unsigned REGS_WREN_W       = REGS_DATA_W / WORD_W;
  localparam int unsigned LOCAL_RAMINF_DEPTH = raminf_pkg::raminf_get_local_depth(REGS_LEN, REGS_DATA_W, RAMINF_DATA_W);
  localparam int unsigned REGS_PAD_LEN      = raminf_pkg::raminf_get_ram_pad(REGS_LEN, REGS_DATA_W, RAMINF_DATA_W);
  // minimum of 1: a 1 entry bank has ceil_log2(1) = 0 address bits, a zero
  // width packed range is not legal system verilog (the vhdl tolerates the
  // empty range), the single bit of a 1 entry bank carries the address 0
  localparam int unsigned LOCAL_RAMINF_ADDR_W = (basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH) < 1)
                                                ? 1 : basic_pkg::ceil_log2(LOCAL_RAMINF_DEPTH);

  typedef Raminf #(RAMINF_DATA_W, LOCAL_RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t local_rqst_t;
  typedef Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_t;

  // elaboration checks (replica of the VHDL architecture asserts), final
  // blocks for the reason explained in mux_sel_1hot.sv (the initial block
  // below is a variable initialization, it stays an initial)
  final begin
    if (REGS_DATA_W > RAMINF_DATA_W)
      $fatal(1, "raminf_regs_rw: REGS_DATA_W(%0d) > RAMINF_DATA_W(%0d) not yet implemented", REGS_DATA_W, RAMINF_DATA_W);
    if (RAMINF_LATENCY != raminf_pkg::RAMINF_REGS_LATENCY)
      $fatal(1, "raminf_regs_rw: RAMINF_LATENCY(%0d) != %0d not yet implemented", RAMINF_LATENCY, raminf_pkg::RAMINF_REGS_LATENCY);
  end

  local_rqst_t local_raminf_rqst;
  logic        local_raminf_rqst_en_wr;
  logic        local_raminf_rqst_en_rd;
  raminf_rply_t       raminf_rply = '0;

  logic [RAMINF_DATA_W-1:0]  regs_raminf_rd_data [0:LOCAL_RAMINF_DEPTH-1];
  logic [RAMINF_DATA_W-1:0]  regs_raminf_wr_data [0:LOCAL_RAMINF_DEPTH-1]; // := REGS_WR_INIT_FLAT (below)
  logic [RAMINF_WREN_W-1:0]  regs_raminf_wr_wren [0:LOCAL_RAMINF_DEPTH-1];

  // replica of `regs_ramface_wr_data := get_REGS_RW_INIT` (zeros beyond the init vector)
  initial begin
    for (int ii = 0; ii < LOCAL_RAMINF_DEPTH; ii++) begin
      regs_raminf_wr_data[ii] = '0;
      regs_raminf_wr_wren[ii] = '0;
      for (int jj = 0; jj < RAMINF_DATA_W/REGS_DATA_W; jj++) begin
        int unsigned idx_reg;
        idx_reg = ii*(RAMINF_DATA_W/REGS_DATA_W) + jj;
        if (idx_reg < REGS_LEN) begin
          regs_raminf_wr_data[ii][jj*REGS_DATA_W +: REGS_DATA_W] = REGS_WR_INIT_FLAT[idx_reg*REGS_DATA_W +: REGS_DATA_W];
        end
      end
    end
  end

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
    .local_raminf_rqst_en_wr_o (local_raminf_rqst_en_wr),
    .local_raminf_rqst_en_rd_o (local_raminf_rqst_en_rd)
  );

  always_ff @(posedge clk_i) begin
    if (raminf_ce_i) begin
      logic [RAMINF_DATA_W-1:0] wr_data_v;
      // non blocking assignments (VHDL signal assignment semantics): the
      // reply and the write data registers are read by other sequential
      // blocks, they must see the values of the previous cycle
      raminf_rply.vld <= 1'b0;
      if (local_raminf_rqst_en_rd) begin
        raminf_rply.vld  <= 1'b1;
        raminf_rply.data <= regs_raminf_rd_data[local_raminf_rqst.addr];
      end

      for (int ii = 0; ii < LOCAL_RAMINF_DEPTH; ii++) regs_raminf_wr_wren[ii] <= '0;
      if (local_raminf_rqst_en_wr) begin
        regs_raminf_wr_wren[local_raminf_rqst.addr] <= local_raminf_rqst.wren;
        wr_data_v = regs_raminf_wr_data[local_raminf_rqst.addr];
        for (int ii = 0; ii < RAMINF_WREN_W; ii++) begin
          if (local_raminf_rqst.wren[ii]) begin
            wr_data_v[ii*WORD_W +: WORD_W] = local_raminf_rqst.data[ii*WORD_W +: WORD_W];
          end
        end
        regs_raminf_wr_data[local_raminf_rqst.addr] <= wr_data_v;
      end
    end
  end

  assign raminf_rply_o = raminf_rply;

  //-----------------------------------------------------------------------------
  // regs_ramface_rd_data <= to_vec_slv(to_flat(regs_rd_data_i & regs_pad), RAMINF_DATA_W)
  //-----------------------------------------------------------------------------
  logic [LOCAL_RAMINF_DEPTH*RAMINF_DATA_W-1:0] rd_flat;

  if (REGS_PAD_LEN == 0) begin : g_no_pad
    if (LOCAL_RAMINF_DEPTH*RAMINF_DATA_W == REGS_LEN*REGS_DATA_W) begin : g_equal
      assign rd_flat = regs_rd_data_i;
    end else begin : g_extend
      logic [LOCAL_RAMINF_DEPTH*RAMINF_DATA_W-REGS_LEN*REGS_DATA_W-1:0] ext_zero = '0;
      assign rd_flat = {ext_zero, regs_rd_data_i};
    end : g_extend
  end else begin : g_pad
    logic [REGS_PAD_LEN*REGS_DATA_W-1:0] pad_flat = '0;
    assign rd_flat = {pad_flat, regs_rd_data_i};
  end

  for (genvar ii = 0; ii < LOCAL_RAMINF_DEPTH; ii++) begin : gl_rd_unpack
    assign regs_raminf_rd_data[ii] = rd_flat[ii*RAMINF_DATA_W +: RAMINF_DATA_W];
  end : gl_rd_unpack

  //-----------------------------------------------------------------------------
  // regs_wr_data_o / regs_wr_wren_o: the low REGS_LEN register slices of the
  // flat local ramface words (the registers sit contiguously at the start of
  // the flat image, replica of the flat extract loop of the VHDL)
  //-----------------------------------------------------------------------------
  logic [LOCAL_RAMINF_DEPTH*RAMINF_DATA_W-1:0] wr_data_flat;
  logic [LOCAL_RAMINF_DEPTH*RAMINF_WREN_W-1:0] wr_wren_flat;

  for (genvar ii = 0; ii < LOCAL_RAMINF_DEPTH; ii++) begin : gl_wr_unpack
    assign wr_data_flat[ii*RAMINF_DATA_W +: RAMINF_DATA_W] = regs_raminf_wr_data[ii];
    assign wr_wren_flat[ii*RAMINF_WREN_W +: RAMINF_WREN_W] = regs_raminf_wr_wren[ii];
  end : gl_wr_unpack

  assign regs_wr_data_o = wr_data_flat[REGS_LEN*REGS_DATA_W-1:0];
  assign regs_wr_wren_o = wr_wren_flat[REGS_LEN*REGS_WREN_W-1:0];

endmodule

`default_nettype wire
