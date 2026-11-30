// skmap_unit.sv
// System verilog replica of the VHDL entity skmap_module
// (fw/lib/vhdl/skmap/skmap_module.vhd). The entity is renamed to skmap_unit so
// that the VHDL and system verilog modules can coexist without a name clash,
// and so the skmap namespace stays clearly separated from the raminf one.
//
// Structure (identical to the VHDL architecture rtl):
//   - a read only register bank (raminf_regs_k) holding the skmap register
//     image: SKMAP_HEAD ++ SKMAP_KIDS ++ SKMAP_SUB ++ REGS_K_INT,
//   - a read/write register bank (raminf_regs_rw) holding the REGS_VAR_LEN
//     variable registers (REGS_DATA_W = 32),
//   - a raminf_rply_combine merging the two worker replies into the master
//     reply, with the latency padding computed the same way as the VHDL.
//
// Scope: this replica implements the configuration that the VHDL reference
// testbench tb_skmap_module_basic exercises, i.e. NO external memory
// (SKMAP_VEC_EXTERNAL_MEM empty) and the register map (head + kids + sub + k).
// The external memory path of the VHDL needs ramface_map_local, which has no
// system verilog port yet; EXT_MEM_LEN is therefore asserted to be 0.
//
// VHDL generic -> sv parameter mapping:
//   SKMAP_ID (string)               -> SKMAP_ID (64 bit image, first char at
//                                      the least significant byte, i.e. the
//                                      ordered skmap_pkg.to_slv(string) result)
//   SKMAP_KIDS (integer_vector)     -> SKMAP_KIDS_LEN + SKMAP_KIDS_FLAT
//   REGS_K_INT (integer_vector)     -> REGS_K_LEN + REGS_K_FLAT
//   SKMAP_VEC_EXTERNAL_MEM          -> EXT_MEM_LEN (only 0 is supported)
//   REGS_VAR_WR_DATA_INIT_VEC_INT   -> REGS_VAR_WR_INIT_FLAT
// The external memory ports of the VHDL entity are omitted (zero length).

`default_nettype none

module skmap_unit
  import raminf_pkg::*;
  import skmap_pkg::*; #(
  // skmap head fields
  parameter int unsigned SKMAP_VERSION          = 0,
  parameter int unsigned SKMAP_CHECKSUM         = 0,
  parameter logic [skmap_pkg::SKMAP_ID_W-1:0] SKMAP_ID = '0,

  // constant register image (skmap register bank)
  parameter int unsigned SKMAP_KIDS_LEN         = 0,
  parameter logic [SKMAP_KIDS_LEN*32==0 ? 31 : SKMAP_KIDS_LEN*32-1:0] SKMAP_KIDS_FLAT = '0,
  parameter int unsigned REGS_K_LEN             = 0,
  parameter logic [REGS_K_LEN*32==0 ? 31 : REGS_K_LEN*32-1:0]     REGS_K_FLAT     = '0,

  // skmap geometry
  parameter int unsigned SKMAP_BYTE_ALIGN       = 1,
  parameter int unsigned EXT_MEM_LEN            = 0,

  // variable register bank
  parameter int unsigned REGS_VAR_LEN           = 0,
  parameter logic [REGS_VAR_LEN*32-1:0]   REGS_VAR_WR_INIT_FLAT = '0,

  // raminf bus
  parameter int unsigned BASE_ADDR              = 0,
  parameter int unsigned RAMINF_ADDR_W          = 16,
  parameter int unsigned RAMINF_DATA_W          = 32,
  parameter int unsigned RAMINF_WREN_W          = RAMINF_DATA_W/8,

  // replica of skmap_module_ipkg.get_RAMFACE_LATENCY: with no external memory
  // it is the regs latency (2) plus the reply combine latency of 2 workers (1)
  parameter int unsigned RAMINF_LATENCY         = raminf_pkg::RAMINF_REGS_LATENCY
                                                    + raminf_pkg::raminf_rply_combine_get_latency(2)
) (
  input  logic clk_i,

  input  logic raminf_ce_i,
  input  Raminf #(RAMINF_DATA_W, RAMINF_ADDR_W, RAMINF_WREN_W)::rqst_t raminf_rqst_i,
  output Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_o,

  // variable registers (REGS_DATA_W = 32 wide)
  output logic [32*RAMINF_WREN_W/RAMINF_DATA_W-1:0] regs_var_wr_wren_o [0:REGS_VAR_LEN-1],
  output logic [31:0] regs_var_wr_data_o [0:REGS_VAR_LEN-1],
  input  logic [31:0] regs_var_rd_data_i [0:REGS_VAR_LEN-1]
);

  // -------------------------------------------------------------------------
  // constants (replica of the VHDL architecture declarations)
  // -------------------------------------------------------------------------
  localparam int unsigned REGS_DATA_W   = 32;

  // the register bank reply latency (replica of skmap_module_ipkg.PRIV_RAMFACE_REGS_LATENCY)
  localparam int unsigned RAMFACE_REG_LATENCY = raminf_pkg::RAMINF_REGS_LATENCY;

  // ---- MATCH IPKG BEGIN ----
  localparam int unsigned TOTAL_EXTERNAL_MEM = EXT_MEM_LEN;                 // no external memory
  localparam int unsigned MAX_RPLY_LATENCY   = RAMFACE_REG_LATENCY;         // maximum over (regs, no mem)
  localparam int unsigned RPLY_TO_COMBINE_LEN = 2 + TOTAL_EXTERNAL_MEM;      // regs_k + regs_rw + mem
  // ---- MATCH IPKG END ----

  // reply combine latency (replica of get_RPLY_TO_COMBINE_LATENCY)
  localparam int unsigned NEEDED_RPLY_TO_COMBINE_LATENCY =
      raminf_pkg::raminf_rply_combine_get_latency(RPLY_TO_COMBINE_LEN);
  localparam int unsigned RPLY_TO_COMBINE_LATENCY = RAMINF_LATENCY - MAX_RPLY_LATENCY;

  // ---- MATCH IPKG ABOVE BEGIN: skmap sub / k image geometry ----
  localparam int unsigned SKMAP_SUB_NO_PAD_LEN = skmap_pkg::skmap_sub_byte_align_len(SKMAP_BYTE_ALIGN)
                                                 + SKMAP_SUB_EXTERNAL_MEM_LEN * TOTAL_EXTERNAL_MEM;
  localparam int unsigned SKMAP_SUBHEAD_PAD_LEN = raminf_pkg::raminf_get_ram_pad(
      skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN + REGS_K_LEN + SKMAP_SUB_NO_PAD_LEN,
      REGS_DATA_W, RAMINF_DATA_W);
  localparam int unsigned SKMAP_SUB_LEN = SKMAP_SUB_NO_PAD_LEN + SKMAP_SUBHEAD_PAD_LEN;
  localparam int unsigned RAMFACE_K_SKMAP_LEN = skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN
                                                + SKMAP_SUB_LEN + REGS_K_LEN;
  localparam int unsigned RAMFACE_K_DEPTH = raminf_pkg::raminf_get_local_depth(
      RAMFACE_K_SKMAP_LEN, REGS_DATA_W, RAMINF_DATA_W);
  // ---- MATCH IPKG ABOVE END ----

  localparam int unsigned BASE_ADDR_REGS_K  = BASE_ADDR / RAMINF_WREN_W;
  localparam int unsigned BASE_ADDR_REGS_RW = BASE_ADDR_REGS_K + RAMFACE_K_DEPTH;

  // the head image (SKMAP_HEAD_LEN * REGS_DATA_W = 128 bits, word 0 at the lsb)
  localparam logic [skmap_pkg::SKMAP_HEAD_W-1:0] SKMAP_HEAD_FLAT = skmap_pkg::skmap_head_flat(
      SKMAP_ID,
      skmap_pkg::SKMAP_VERSION_W'(SKMAP_VERSION),
      skmap_pkg::SKMAP_CHECKSUM_W'(SKMAP_CHECKSUM),
      skmap_pkg::SKMAP_LEN_KIDS_W'(SKMAP_KIDS_LEN),
      skmap_pkg::SKMAP_LEN_SUB_W'(SKMAP_SUB_LEN),
      skmap_pkg::SKMAP_LEN_K_W'(REGS_K_LEN),
      skmap_pkg::SKMAP_LEN_VAR_W'(REGS_VAR_LEN));

  // -------------------------------------------------------------------------
  // RAMFACE_K_REGS_INT := to_vec_int(SKMAP_HEAD) & SKMAP_KIDS & SKMAP_SUB
  //                       & REGS_K_INT   (integer_vector -> flat, word 0 at lsb)
  // -------------------------------------------------------------------------
  localparam int unsigned K_IMG_WORDS = RAMFACE_K_SKMAP_LEN;
  localparam int unsigned K_IMG_W     = K_IMG_WORDS * REGS_DATA_W;

  function automatic logic [K_IMG_W-1:0] build_k_regs_img();
    logic [K_IMG_W-1:0] r;
    int unsigned        off;
    r = '0;
    // head (SKMAP_HEAD_LEN words)
    for (int w = 0; w < int'(skmap_pkg::SKMAP_HEAD_LEN); w++)
      r[w*REGS_DATA_W +: REGS_DATA_W] = SKMAP_HEAD_FLAT[w*REGS_DATA_W +: REGS_DATA_W];
    off = skmap_pkg::SKMAP_HEAD_LEN;
    // kids
    for (int w = 0; w < int'(SKMAP_KIDS_LEN); w++)
      r[(off+w)*REGS_DATA_W +: REGS_DATA_W] = SKMAP_KIDS_FLAT[w*REGS_DATA_W +: REGS_DATA_W];
    off += SKMAP_KIDS_LEN;
    // sub: byte align word (only when byte_align > 1), then the external mem
    // subs (none, EXT_MEM_LEN asserted 0), then the head pad (zeros, already 0)
    if (SKMAP_SUB_NO_PAD_LEN > 0) begin
      r[off*REGS_DATA_W +: REGS_DATA_W] = skmap_pkg::skmap_sub_byte_align_word(SKMAP_BYTE_ALIGN);
      off += 1;
    end
    off += SKMAP_SUBHEAD_PAD_LEN;
    // k regs
    for (int w = 0; w < int'(REGS_K_LEN); w++)
      r[(off+w)*REGS_DATA_W +: REGS_DATA_W] = REGS_K_FLAT[w*REGS_DATA_W +: REGS_DATA_W];
    return r;
  endfunction

  localparam logic [K_IMG_W-1:0] RAMFACE_K_REGS_FLAT = build_k_regs_img();

  // -------------------------------------------------------------------------
  // assertions (replica of the VHDL architecture asserts)
  // -------------------------------------------------------------------------
  initial begin
    if (EXT_MEM_LEN != 0)
      $fatal(1, "skmap_unit: external memory (EXT_MEM_LEN=%0d) is not implemented yet, only EXT_MEM_LEN=0", EXT_MEM_LEN);
    if (BASE_ADDR % skmap_pkg::SKMAP_ALIGMENT_SIZE_MAX != 0)
      $fatal(1, "skmap_unit: BASE_ADDR(%0d) must be divisible by %0d", BASE_ADDR, skmap_pkg::SKMAP_ALIGMENT_SIZE_MAX);
    if (((RAMINF_WREN_W-1) & RAMINF_WREN_W) != 0)
      $fatal(1, "skmap_unit: RAMINF_WREN_W(%0d) must be a power of 2", RAMINF_WREN_W);
    if (RPLY_TO_COMBINE_LATENCY < NEEDED_RPLY_TO_COMBINE_LATENCY)
      $fatal(1, "skmap_unit: need more reply combine latency, DESIRED %0d, NEEDED %0d",
        RPLY_TO_COMBINE_LATENCY, NEEDED_RPLY_TO_COMBINE_LATENCY);
    if (((SKMAP_BYTE_ALIGN-1) & SKMAP_BYTE_ALIGN) != 0)
      $fatal(1, "skmap_unit: SKMAP_BYTE_ALIGN(%0d) must be a power of 2", SKMAP_BYTE_ALIGN);
    // replica of the VHDL base-regs size reservation assert: the regs_rw
    // region (BASE_ADDR_REGS_RW plus the REGS_VAR_LEN variable registers) must
    // fit within the reserved region. The VHDL SKMAP_SIZE_RESERVED_BASE_REGS
    // generic defaults to SKMAP_SIZE_RESERVED_DEFAULT (0x100) and is only
    // reduced when external memory is present, which is asserted 0 here.
    if ((BASE_ADDR_REGS_RW*RAMINF_WREN_W - BASE_ADDR + REGS_VAR_LEN*skmap_pkg::SKMAP_WORD_BYTES)
        > skmap_pkg::SKMAP_SIZE_RESERVED_DEFAULT)
      $fatal(1, "skmap_unit: not enough skmap size reserved for base regs, needs %0d, reserved %0d",
        BASE_ADDR_REGS_RW*RAMINF_WREN_W - BASE_ADDR + REGS_VAR_LEN*skmap_pkg::SKMAP_WORD_BYTES,
        skmap_pkg::SKMAP_SIZE_RESERVED_DEFAULT);
    // NOTE: the VHDL also asserts SKMAP_SIZE_TOTAL <= SKMAP_SIZE_RESERVED
    // (module size including external memory). SKMAP_SIZE_TOTAL is
    // (TOTAL_EXTERNAL_MEM+1)*EXTERNAL_MEM_BASE_ADDR_OFF which, with the
    // external memory asserted to 0 and the default reservations (both
    // SKMAP_SIZE_RESERVED and SKMAP_SIZE_RESERVED_BASE_REGS default to
    // SKMAP_SIZE_RESERVED_DEFAULT), is always <= SKMAP_SIZE_RESERVED, so the
    // check is not replicated here together with the external memory path.
  end

  // -------------------------------------------------------------------------
  // devices under test (replica of the VHDL instances)
  // -------------------------------------------------------------------------
  typedef Raminf #(RAMINF_DATA_W)::rply_t raminf_rply_t;
  raminf_rply_t rply_to_combine_regs_k;
  raminf_rply_t rply_to_combine_regs_rw;

  raminf_regs_k #(
    .BASE_ADDR      (BASE_ADDR_REGS_K),
    .RAMINF_ADDR_W  (RAMINF_ADDR_W),
    .RAMINF_DATA_W  (RAMINF_DATA_W),
    .RAMINF_WREN_W  (RAMINF_WREN_W),
    .RAMINF_LATENCY (RAMFACE_REG_LATENCY),
    .REGS_DATA_W    (REGS_DATA_W),
    .REGS_LEN       (K_IMG_WORDS),
    .REGS_K_FLAT    (RAMFACE_K_REGS_FLAT)
  ) i_raminf_regs_k (
    .clk_i          (clk_i),
    .raminf_ce_i    (raminf_ce_i),
    .raminf_rqst_i  (raminf_rqst_i),
    .raminf_rply_o  (rply_to_combine_regs_k)
  );

  raminf_regs_rw #(
    .BASE_ADDR          (BASE_ADDR_REGS_RW),
    .RAMINF_ADDR_W      (RAMINF_ADDR_W),
    .RAMINF_DATA_W      (RAMINF_DATA_W),
    .RAMINF_WREN_W      (RAMINF_WREN_W),
    .REGS_LEN           (REGS_VAR_LEN),
    .REGS_DATA_W        (REGS_DATA_W),
    .RAMINF_LATENCY     (RAMFACE_REG_LATENCY),
    .REGS_WR_INIT_FLAT  (REGS_VAR_WR_INIT_FLAT)
  ) i_raminf_regs_rw (
    .clk_i          (clk_i),
    .raminf_ce_i    (raminf_ce_i),
    .raminf_rqst_i  (raminf_rqst_i),
    .raminf_rply_o  (rply_to_combine_regs_rw),
    .regs_wr_wren_o (regs_var_wr_wren_o),
    .regs_wr_data_o (regs_var_wr_data_o),
    .regs_rd_data_i (regs_var_rd_data_i)
  );

  // both workers have the same reply latency (RAMFACE_REG_LATENCY), so the
  // WRKR_VEC_LATENCY alignment the VHDL passes (RAMFACE_REG_LATENCY,
  // RAMFACE_REG_LATENCY) is the identity: the pass through combine is used
  raminf_rply_t wrkr_rply [0:RPLY_TO_COMBINE_LEN-1];
  // index 0 = regs_k, index 1 = regs_rw (replica of the rply_to_combine process)
  assign wrkr_rply[0] = rply_to_combine_regs_k;
  assign wrkr_rply[1] = rply_to_combine_regs_rw;

  raminf_rply_combine #(
    .RAMINF_DATA_W (RAMINF_DATA_W),
    .WRKR_LEN      (RPLY_TO_COMBINE_LEN),
    .LATENCY       (RPLY_TO_COMBINE_LATENCY)
  ) i_raminf_rply_combine (
    .clk_i         (clk_i),
    .ce_i          (raminf_ce_i),
    .wrkr_rply_i   (wrkr_rply),
    .mstr_rply_o   (raminf_rply_o)
  );

endmodule

`default_nettype wire
