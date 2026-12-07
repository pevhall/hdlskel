// sksv_ramface_regs_rw.sv
// Replica of the VHDL ramface_regs_rw.vhd (fw/lib/vhdl/ramface/ramface_regs_rw.vhd).
// Read/write register bank mapped on the ramface bus.
//
// The VHDL generic REGS_WR_DATA_INIT_VEC_INT (integer_vector, register i at
// flat word i, zeros when the vector is empty or beyond its length) is mapped
// to the packed parameter REGS_WR_INIT_FLAT: register i occupies
// REGS_WR_INIT_FLAT[i*REGS_DATA_W +: REGS_DATA_W] (default '0 replicates the
// empty vector case).

`default_nettype none

module sksv_ramface_regs_rw
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter int unsigned BASE_ADDR       = 0,
  parameter int unsigned RAMFACE_ADDR_W   = 16,
  parameter int unsigned RAMFACE_DATA_W   = 64,
  parameter int unsigned RAMFACE_WREN_W   = RAMFACE_DATA_W/8,

  parameter int unsigned REGS_LEN        = 1,
  parameter int unsigned REGS_DATA_W     = 32,
  parameter int unsigned RAMFACE_LATENCY  = sksv_ramface_pkg::RAMFACE_REGS_LATENCY,
  parameter logic [REGS_LEN*REGS_DATA_W-1:0] REGS_WR_INIT_FLAT = '0
) (
  input  wire logic clk_i,

  input  wire logic ramface_ce_i,
  input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_i,
  output Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_o,

  // register face, flat packed vectors: register ii at bit ii*REGS_DATA_W,
  // byte strobe bb of register ii at bit ii*REGS_WREN_W + bb (the convention
  // of the system verilog library: flat packed arrays on every signal that is
  // not mapped in a memory component)
  output logic [REGS_LEN*REGS_DATA_W*RAMFACE_WREN_W/RAMFACE_DATA_W-1:0] regs_wr_wren_o,
  output logic [REGS_LEN*REGS_DATA_W-1:0] regs_wr_data_o,
  input  wire logic [REGS_LEN*REGS_DATA_W-1:0] regs_rd_data_i
);

  localparam int unsigned WORD_W            = RAMFACE_DATA_W / RAMFACE_WREN_W;
  localparam int unsigned REGS_WREN_W       = REGS_DATA_W / WORD_W;
  localparam int unsigned LOCAL_RAMFACE_DEPTH = sksv_ramface_pkg::ramface_get_local_depth(REGS_LEN, REGS_DATA_W, RAMFACE_DATA_W);
  localparam int unsigned REGS_PAD_LEN      = sksv_ramface_pkg::ramface_get_ram_pad(REGS_LEN, REGS_DATA_W, RAMFACE_DATA_W);
  // minimum of 1: a 1 entry bank has $clog2(1) = 0 address bits, a zero
  // width packed range is not legal system verilog (the vhdl tolerates the
  // empty range), the single bit of a 1 entry bank carries the address 0
  localparam int unsigned LOCAL_RAMFACE_ADDR_W = ($clog2(LOCAL_RAMFACE_DEPTH) < 1)
                                                ? 1 : $clog2(LOCAL_RAMFACE_DEPTH);

  typedef Ramface #(RAMFACE_DATA_W, LOCAL_RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t local_rqst_t;
  typedef Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_t;

  // elaboration checks (replica of the VHDL architecture asserts), final
  // blocks for the reason explained in sksv_mux_1hot.sv (the initial block
  // below is a variable initialization, it stays an initial)
  final begin
    if (REGS_DATA_W > RAMFACE_DATA_W)
      $fatal(1, "sksv_ramface_regs_rw: REGS_DATA_W(%0d) > RAMFACE_DATA_W(%0d) not yet implemented", REGS_DATA_W, RAMFACE_DATA_W);
    if (RAMFACE_LATENCY != sksv_ramface_pkg::RAMFACE_REGS_LATENCY)
      $fatal(1, "sksv_ramface_regs_rw: RAMFACE_LATENCY(%0d) != %0d not yet implemented", RAMFACE_LATENCY, sksv_ramface_pkg::RAMFACE_REGS_LATENCY);
  end

  local_rqst_t local_ramface_rqst;
  logic        local_ramface_rqst_en_wr;
  logic        local_ramface_rqst_en_rd;
  ramface_rply_t       ramface_rply = '0;

  logic [RAMFACE_DATA_W-1:0]  regs_ramface_rd_data [0:LOCAL_RAMFACE_DEPTH-1];
  logic [RAMFACE_DATA_W-1:0]  regs_ramface_wr_data [0:LOCAL_RAMFACE_DEPTH-1]; // := REGS_WR_INIT_FLAT (below)
  logic [RAMFACE_WREN_W-1:0]  regs_ramface_wr_wren [0:LOCAL_RAMFACE_DEPTH-1];

  // replica of `regs_ramface_wr_data := get_REGS_RW_INIT` (zeros beyond the init vector)
  initial begin
    for (int ii = 0; ii < LOCAL_RAMFACE_DEPTH; ii++) begin
      regs_ramface_wr_data[ii] = '0;
      regs_ramface_wr_wren[ii] = '0;
      for (int jj = 0; jj < RAMFACE_DATA_W/REGS_DATA_W; jj++) begin
        int unsigned idx_reg;
        idx_reg = ii*(RAMFACE_DATA_W/REGS_DATA_W) + jj;
        if (idx_reg < REGS_LEN) begin
          regs_ramface_wr_data[ii][jj*REGS_DATA_W +: REGS_DATA_W] = REGS_WR_INIT_FLAT[idx_reg*REGS_DATA_W +: REGS_DATA_W];
        end
      end
    end
  end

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
    .local_ramface_rqst_en_wr_o (local_ramface_rqst_en_wr),
    .local_ramface_rqst_en_rd_o (local_ramface_rqst_en_rd)
  );

  always_ff @(posedge clk_i) begin
    if (ramface_ce_i) begin
      logic [RAMFACE_DATA_W-1:0] wr_data_v;
      // non blocking assignments (VHDL signal assignment semantics): the
      // reply and the write data registers are read by other sequential
      // blocks, they must see the values of the previous cycle
      ramface_rply.vld <= 1'b0;
      if (local_ramface_rqst_en_rd) begin
        ramface_rply.vld  <= 1'b1;
        ramface_rply.data <= regs_ramface_rd_data[local_ramface_rqst.addr];
      end

      for (int ii = 0; ii < LOCAL_RAMFACE_DEPTH; ii++) regs_ramface_wr_wren[ii] <= '0;
      if (local_ramface_rqst_en_wr) begin
        regs_ramface_wr_wren[local_ramface_rqst.addr] <= local_ramface_rqst.wren;
        wr_data_v = regs_ramface_wr_data[local_ramface_rqst.addr];
        for (int ii = 0; ii < RAMFACE_WREN_W; ii++) begin
          if (local_ramface_rqst.wren[ii]) begin
            wr_data_v[ii*WORD_W +: WORD_W] = local_ramface_rqst.data[ii*WORD_W +: WORD_W];
          end
        end
        regs_ramface_wr_data[local_ramface_rqst.addr] <= wr_data_v;
      end
    end
  end

  assign ramface_rply_o = ramface_rply;

  //-----------------------------------------------------------------------------
  // regs_ramface_rd_data <= to_vec_slv(to_flat(regs_rd_data_i & regs_pad), RAMFACE_DATA_W)
  //-----------------------------------------------------------------------------
  logic [LOCAL_RAMFACE_DEPTH*RAMFACE_DATA_W-1:0] rd_flat;

  if (REGS_PAD_LEN == 0) begin : g_no_pad
    if (LOCAL_RAMFACE_DEPTH*RAMFACE_DATA_W == REGS_LEN*REGS_DATA_W) begin : g_equal
      assign rd_flat = regs_rd_data_i;
    end else begin : g_extend
      logic [LOCAL_RAMFACE_DEPTH*RAMFACE_DATA_W-REGS_LEN*REGS_DATA_W-1:0] ext_zero = '0;
      assign rd_flat = {ext_zero, regs_rd_data_i};
    end : g_extend
  end else begin : g_pad
    logic [REGS_PAD_LEN*REGS_DATA_W-1:0] pad_flat = '0;
    assign rd_flat = {pad_flat, regs_rd_data_i};
  end

  for (genvar ii = 0; ii < LOCAL_RAMFACE_DEPTH; ii++) begin : gl_rd_unpack
    assign regs_ramface_rd_data[ii] = rd_flat[ii*RAMFACE_DATA_W +: RAMFACE_DATA_W];
  end : gl_rd_unpack

  //-----------------------------------------------------------------------------
  // regs_wr_data_o / regs_wr_wren_o: the low REGS_LEN register slices of the
  // flat local ramface words (the registers sit contiguously at the start of
  // the flat image, replica of the flat extract loop of the VHDL)
  //-----------------------------------------------------------------------------
  logic [LOCAL_RAMFACE_DEPTH*RAMFACE_DATA_W-1:0] wr_data_flat;
  logic [LOCAL_RAMFACE_DEPTH*RAMFACE_WREN_W-1:0] wr_wren_flat;

  for (genvar ii = 0; ii < LOCAL_RAMFACE_DEPTH; ii++) begin : gl_wr_unpack
    assign wr_data_flat[ii*RAMFACE_DATA_W +: RAMFACE_DATA_W] = regs_ramface_wr_data[ii];
    assign wr_wren_flat[ii*RAMFACE_WREN_W +: RAMFACE_WREN_W] = regs_ramface_wr_wren[ii];
  end : gl_wr_unpack

  assign regs_wr_data_o = wr_data_flat[REGS_LEN*REGS_DATA_W-1:0];
  assign regs_wr_wren_o = wr_wren_flat[REGS_LEN*REGS_WREN_W-1:0];

endmodule

`default_nettype wire
