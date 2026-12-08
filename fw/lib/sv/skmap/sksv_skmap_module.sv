// sksv_skmap_module.sv
// System verilog replica of the VHDL entity skmap_module
// (fw/lib/vhdl/skmap/skmap_module.vhd). The entity is renamed to sksv_skmap_module so
// that the VHDL and system verilog modules can coexist without a name clash,
// and so the skmap namespace stays clearly separated from the ramface one.
//
// Structure (identical to the VHDL architecture rtl):
//   - a read only register bank (sksv_ramface_regs_k) holding the skmap register
//     image: SKMAP_HEAD ++ SKMAP_KIDS ++ SKMAP_SUB ++ REGS_K_INT,
//   - a read/write register bank (sksv_ramface_regs_rw) holding the REGS_VAR_LEN
//     variable registers (REGS_DATA_W = 32),
//   - one sksv_ramface_map_local per external memory, decoding its region of the
//     EXTERNAL_MEM_BASE_ADDRS chain and driving the vec_ramface_external_mem
//     ports (the local memory itself is outside of this module),
//   - a sksv_ramface_rply_combine merging the worker replies (regs_k, regs_rw and
//     one per external memory) into the master reply, with the worker latencies
//     and the latency padding computed the same way as the VHDL.
//
// Like the VHDL ramface_rqst_w_adapt / ramface_rply_w_adapt, the external
// memory path only supports memories with the data width of the ramface bus
// (LOCAL_RAMFACE_DATA_W = RAMFACE_DATA_W, the width adapters report FAILURE in
// the VHDL too).
//
// VHDL generic -> sv parameter mapping:
//   SKMAP_ID (string)               -> SKMAP_ID (64 bit image, first char at
//                                      the least significant byte, i.e. the
//                                      ordered sksv_skmap_pkg.to_slv(string) result)
//   SKMAP_KIDS (integer_vector)     -> SKMAP_KIDS_LEN + SKMAP_KIDS (int array,
//                                      one address per kid)
//   REGS_K_INT (integer_vector)     -> REGS_K_LEN + REGS_K_FLAT
//   SKMAP_VEC_EXTERNAL_MEM          -> EXT_MEM_LEN + one flat parameter per
//     (record vector)                  record field: EXT_MEM_DEPTH_FLAT,
//                                      EXT_MEM_DATA_W_FLAT (32 bits per mem),
//                                      EXT_MEM_LATENCY_FLAT, EXT_MEM_ACC_FLAT
//                                      (8 bits per mem, sksv_skmap_pkg acc encoding)
//   REGS_VAR_WR_DATA_INIT_VEC_INT   -> REGS_VAR_WR_INIT_FLAT
// The zero length integer_vector generics of the VHDL map to a one element
// dummy of the vec ports: with EXT_MEM_LEN = 0 the vec ports hold a single,
// constantly zero element (the ranges of system verilog cannot be empty).

`default_nettype none

module sksv_skmap_module
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;
  import sksv_skmap_pkg::*; #(
  // skmap head fields
  parameter int unsigned SKMAP_VERSION          = 0,
  parameter int unsigned SKMAP_CHECKSUM         = 0,
  parameter logic [sksv_skmap_pkg::SKMAP_ID_W-1:0] SKMAP_ID = '0,

  // constant register image (skmap register bank)
  parameter int unsigned SKMAP_KIDS_LEN         = 0,
  // the kid base addresses, one integer per kid (the replica of the vhdl
  // integer_vector generic); min size 1: system verilog arrays cannot be empty
  parameter int          SKMAP_KIDS[max(1,SKMAP_KIDS_LEN)] = '{default:0},
  parameter int unsigned REGS_K_LEN             = 0,
  parameter logic [REGS_K_LEN*32==0 ? 31 : REGS_K_LEN*32-1:0]     REGS_K_FLAT     = '0,

  // skmap geometry
  parameter int unsigned SKMAP_BYTE_ALIGN       = 1,
  parameter int unsigned SKMAP_SIZE_RESERVED    = sksv_skmap_pkg::SKMAP_SIZE_RESERVED_DEFAULT,
  parameter int unsigned SKMAP_SIZE_RESERVED_BASE_REGS = sksv_skmap_pkg::SKMAP_SIZE_RESERVED_DEFAULT,

  // external memories (replica of the SKMAP_VEC_EXTERNAL_MEM generic)
  parameter int unsigned EXT_MEM_LEN            = 0,
  parameter logic [EXT_MEM_LEN*32==0 ? 31  : EXT_MEM_LEN*32-1 :0]  EXT_MEM_DEPTH_FLAT   = '0,
  parameter logic [EXT_MEM_LEN*32==0 ? 31  : EXT_MEM_LEN*32-1 :0]  EXT_MEM_DATA_W_FLAT  = '0,
  parameter logic [EXT_MEM_LEN*8 ==0 ? 7   : EXT_MEM_LEN*8 -1 :0]  EXT_MEM_LATENCY_FLAT = '0,
  parameter logic [EXT_MEM_LEN*8 ==0 ? 7   : EXT_MEM_LEN*8 -1 :0]  EXT_MEM_ACC_FLAT     = '0,

  // variable register bank
  parameter int unsigned REGS_VAR_LEN           = 1,
  parameter logic [REGS_VAR_LEN*32==0 ? 31 : REGS_VAR_LEN*32-1:0] REGS_VAR_WR_INIT_FLAT = '0,

  // ramface bus
  parameter int unsigned BASE_ADDR              = 0,
  parameter int unsigned RAMFACE_ADDR_W          = 16,
  parameter int unsigned RAMFACE_DATA_W          = 32,
  parameter int unsigned RAMFACE_WREN_W          = RAMFACE_DATA_W/8,

  // replica of skmap_module_ipkg.get_RAMFACE_LATENCY: the maximum of the regs
  // reply latency and the map_local reply latency of every external memory,
  // plus the reply combine latency of the 2 + EXT_MEM_LEN workers
  parameter int unsigned RAMFACE_LATENCY         =
      ((sksv_ramface_pkg::RAMFACE_REGS_LATENCY
          > sksv_skmap_pkg::skmap_ext_mem_max_rply_latency(EXT_MEM_LEN, 1024'(EXT_MEM_LATENCY_FLAT)))
        ? sksv_ramface_pkg::RAMFACE_REGS_LATENCY
        : sksv_skmap_pkg::skmap_ext_mem_max_rply_latency(EXT_MEM_LEN, 1024'(EXT_MEM_LATENCY_FLAT)))
      + sksv_ramface_pkg::ramface_rply_combine_get_latency(2 + EXT_MEM_LEN)
) (
  input  wire logic clk_i,

  input  wire logic ramface_ce_i,
  input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_i,
  output Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_o,

  // external memories (replica of the vec_ramface_external_mem ports, the
  // maximum widths of the VHDL vec types are the max field parameters)
  output Ramface #(
      sksv_skmap_pkg::skmap_ext_mem_max_data_w(EXT_MEM_LEN, 1024'(EXT_MEM_DATA_W_FLAT), RAMFACE_DATA_W),
      sksv_skmap_pkg::skmap_ext_mem_max_addr_w(EXT_MEM_LEN, 1024'(EXT_MEM_DEPTH_FLAT)),
      sksv_skmap_pkg::skmap_ext_mem_max_data_w(EXT_MEM_LEN, 1024'(EXT_MEM_DATA_W_FLAT), RAMFACE_DATA_W)/8
    )::rqst_t vec_ramface_external_mem_rqst_o [0:(EXT_MEM_LEN > 0 ? EXT_MEM_LEN : 1)-1],
  output logic [(EXT_MEM_LEN > 0 ? EXT_MEM_LEN : 1)-1:0] vec_ramface_external_mem_rqst_en_rd_o,
  output logic [(EXT_MEM_LEN > 0 ? EXT_MEM_LEN : 1)-1:0] vec_ramface_external_mem_rqst_en_wr_o,
  input  wire Ramface #(
      sksv_skmap_pkg::skmap_ext_mem_max_data_w(EXT_MEM_LEN, 1024'(EXT_MEM_DATA_W_FLAT), RAMFACE_DATA_W)
    )::rply_t vec_ramface_external_mem_rply_i [0:(EXT_MEM_LEN > 0 ? EXT_MEM_LEN : 1)-1],

  // variable registers (REGS_DATA_W = 32 wide), flat packed vectors: word ii
  // of the region at bit ii*32, byte strobe bb at bit bb (the convention of
  // the system verilog library: flat packed arrays on every signal that is
  // not mapped in a memory component)
  output logic [REGS_VAR_LEN*32*RAMFACE_WREN_W/RAMFACE_DATA_W-1:0] regs_var_wr_wren_o,
  output logic [REGS_VAR_LEN*32-1:0] regs_var_wr_data_o,
  input  wire logic [REGS_VAR_LEN*32-1:0] regs_var_rd_data_i
);

  // -------------------------------------------------------------------------
  // constants (replica of the VHDL architecture declarations)
  // -------------------------------------------------------------------------
  localparam int unsigned REGS_DATA_W   = 32;

  // the register bank reply latency (replica of skmap_module_ipkg.PRIV_RAMFACE_REGS_LATENCY)
  localparam int unsigned RAMFACE_REG_LATENCY = sksv_ramface_pkg::RAMFACE_REGS_LATENCY;

  // ---- external memory field accessors (replica of SKMAP_VEC_EXTERNAL_MEM,
  // the flats are widened to the sksv_skmap_pkg window width of the helpers) ----
  function automatic int unsigned ext_mem_depth(input int unsigned idx);
    return sksv_skmap_pkg::skmap_ext_mem_field32(1024'(EXT_MEM_DEPTH_FLAT), idx);
  endfunction
  function automatic int unsigned ext_mem_data_w(input int unsigned idx);
    return sksv_skmap_pkg::skmap_ext_mem_field32(1024'(EXT_MEM_DATA_W_FLAT), idx);
  endfunction
  function automatic int unsigned ext_mem_latency(input int unsigned idx);
    return sksv_skmap_pkg::skmap_ext_mem_field8(1024'(EXT_MEM_LATENCY_FLAT), idx);
  endfunction
  function automatic int unsigned ext_mem_acc(input int unsigned idx);
    return sksv_skmap_pkg::skmap_ext_mem_field8(1024'(EXT_MEM_ACC_FLAT), idx);
  endfunction
  // replica of ramface_map_local_ipkg.get_LATENCY (equal widths, asserted)
  function automatic int unsigned ext_mem_rply_latency(input int unsigned idx);
    return ext_mem_latency(idx) + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY;
  endfunction
  // replica of sksv_skmap_pkg.skmap_get_external_mem_size
  function automatic int unsigned ext_mem_size(input int unsigned idx);
    return sksv_skmap_pkg::skmap_ext_mem_size(ext_mem_data_w(idx), ext_mem_depth(idx));
  endfunction

  // ---- MATCH IPKG BEGIN ----
  localparam int unsigned TOTAL_EXTERNAL_MEM = EXT_MEM_LEN;
  localparam int unsigned MAX_RPLY_LATENCY   =
      (RAMFACE_REG_LATENCY > sksv_skmap_pkg::skmap_ext_mem_max_rply_latency(EXT_MEM_LEN, 1024'(EXT_MEM_LATENCY_FLAT)))
        ? RAMFACE_REG_LATENCY
        : sksv_skmap_pkg::skmap_ext_mem_max_rply_latency(EXT_MEM_LEN, 1024'(EXT_MEM_LATENCY_FLAT));
  localparam int unsigned RPLY_TO_COMBINE_LEN = 2 + TOTAL_EXTERNAL_MEM; // regs_k + regs_rw + mem
  // ---- MATCH IPKG END ----

  // reply combine latency (replica of get_RPLY_TO_COMBINE_LATENCY)
  localparam int unsigned NEEDED_RPLY_TO_COMBINE_LATENCY =
      sksv_ramface_pkg::ramface_rply_combine_get_latency(RPLY_TO_COMBINE_LEN);
  localparam int unsigned RPLY_TO_COMBINE_LATENCY = RAMFACE_LATENCY - MAX_RPLY_LATENCY;

  // replica of get_RPLY_TO_COMBINE_WRKR_VEC_LATENCY: regs_k and regs_rw at the
  // regs latency, worker 2+ii at the map_local latency of memory ii (8 bits
  // per worker, the flat parameter of sksv_ramface_rply_combine)
  localparam int unsigned WRKR_FLAT_W = (RPLY_TO_COMBINE_LEN > 0 ? RPLY_TO_COMBINE_LEN : 1) * 8;
  function automatic logic [WRKR_FLAT_W-1:0] build_wrkr_vec_latency_flat();
    logic [WRKR_FLAT_W-1:0] r;
    r = '0;
    r[0*8 +: 8] = 8'(RAMFACE_REG_LATENCY);
    if (RPLY_TO_COMBINE_LEN > 1) r[1*8 +: 8] = 8'(RAMFACE_REG_LATENCY);
    for (int ii = 0; ii < int'(EXT_MEM_LEN); ii++)
      r[(2+ii)*8 +: 8] = 8'(ext_mem_rply_latency(ii));
    return r;
  endfunction
  localparam logic [WRKR_FLAT_W-1:0] WRKR_VEC_LATENCY_FLAT = build_wrkr_vec_latency_flat();

  // ---- MATCH IPKG ABOVE BEGIN: skmap sub / k image geometry ----
  localparam int unsigned SKMAP_SUB_NO_PAD_LEN = sksv_skmap_pkg::skmap_sub_byte_align_len(SKMAP_BYTE_ALIGN)
                                                 + SKMAP_SUB_EXTERNAL_MEM_LEN * TOTAL_EXTERNAL_MEM;
  localparam int unsigned SKMAP_SUBHEAD_PAD_LEN = sksv_ramface_pkg::ramface_get_ram_pad(
      sksv_skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN + REGS_K_LEN + SKMAP_SUB_NO_PAD_LEN,
      REGS_DATA_W, RAMFACE_DATA_W);
  localparam int unsigned SKMAP_SUB_LEN = SKMAP_SUB_NO_PAD_LEN + SKMAP_SUBHEAD_PAD_LEN;
  localparam int unsigned RAMFACE_K_SKMAP_LEN = sksv_skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN
                                                + SKMAP_SUB_LEN + REGS_K_LEN;
  localparam int unsigned RAMFACE_K_DEPTH = sksv_ramface_pkg::ramface_get_local_depth(
      RAMFACE_K_SKMAP_LEN, REGS_DATA_W, RAMFACE_DATA_W);
  // ---- MATCH IPKG ABOVE END ----

  // replica of skmap_module_ipkg.priv_EXTERNAL_MEM_BASE_ADDR_OFF and of the
  // EXTERNAL_MEM_BASE_ADDRS chain
  localparam int unsigned EXT_MEM_BASE_ADDR_OFF = sksv_skmap_pkg::skmap_ext_mem_base_addr_off(
      sksv_skmap_pkg::skmap_ext_mem_max_size(EXT_MEM_LEN, 1024'(EXT_MEM_DATA_W_FLAT), 1024'(EXT_MEM_DEPTH_FLAT)),
      SKMAP_SIZE_RESERVED_BASE_REGS);
  function automatic int unsigned external_mem_base_addr(input int unsigned idx);
    return BASE_ADDR + (idx+1)*EXT_MEM_BASE_ADDR_OFF; // bytes
  endfunction

  localparam int unsigned BASE_ADDR_REGS_K  = BASE_ADDR / RAMFACE_WREN_W;
  localparam int unsigned BASE_ADDR_REGS_RW = BASE_ADDR_REGS_K + RAMFACE_K_DEPTH;

  localparam int unsigned SKMAP_SIZE_BASE_REGS =
      BASE_ADDR_REGS_RW*RAMFACE_WREN_W - BASE_ADDR + REGS_VAR_LEN*sksv_skmap_pkg::SKMAP_WORD_BYTES;
  localparam int unsigned SKMAP_SIZE_TOTAL = (TOTAL_EXTERNAL_MEM+1) * EXT_MEM_BASE_ADDR_OFF;

  // maximum widths of the external memory ports (replica of
  // skmap_get_external_mem_max_addr_w / max_data_w)
  localparam int unsigned EXT_MEM_DATA_W_MAX =
      sksv_skmap_pkg::skmap_ext_mem_max_data_w(EXT_MEM_LEN, 1024'(EXT_MEM_DATA_W_FLAT), RAMFACE_DATA_W);
  localparam int unsigned EXT_MEM_ADDR_W_MAX =
      sksv_skmap_pkg::skmap_ext_mem_max_addr_w(EXT_MEM_LEN, 1024'(EXT_MEM_DEPTH_FLAT));
  localparam int unsigned EXT_MEM_WREN_W_MAX = EXT_MEM_DATA_W_MAX/8;

  // the head image (SKMAP_HEAD_LEN * REGS_DATA_W = 128 bits, word 0 at the lsb)
  localparam logic [sksv_skmap_pkg::SKMAP_HEAD_W-1:0] SKMAP_HEAD_FLAT = sksv_skmap_pkg::skmap_head_flat(
      SKMAP_ID,
      sksv_skmap_pkg::SKMAP_VERSION_W'(SKMAP_VERSION),
      sksv_skmap_pkg::SKMAP_CHECKSUM_W'(SKMAP_CHECKSUM),
      sksv_skmap_pkg::SKMAP_LEN_KIDS_W'(SKMAP_KIDS_LEN),
      sksv_skmap_pkg::SKMAP_LEN_SUB_W'(SKMAP_SUB_LEN),
      sksv_skmap_pkg::SKMAP_LEN_K_W'(REGS_K_LEN),
      sksv_skmap_pkg::SKMAP_LEN_VAR_W'(REGS_VAR_LEN));

  // -------------------------------------------------------------------------
  // RAMFACE_K_REGS_INT := to_vec_int(SKMAP_HEAD) & SKMAP_KIDS & SKMAP_SUB
  //                       & REGS_K_INT   (integer array -> flat, word 0 at lsb)
  // -------------------------------------------------------------------------
  localparam int unsigned K_IMG_WORDS = RAMFACE_K_SKMAP_LEN;
  localparam int unsigned K_IMG_W     = K_IMG_WORDS * REGS_DATA_W;

  function automatic logic [K_IMG_W-1:0] build_k_regs_img();
    logic [K_IMG_W-1:0] r;
    int unsigned        off;
    r = '0;
    // head (SKMAP_HEAD_LEN words)
    for (int w = 0; w < int'(sksv_skmap_pkg::SKMAP_HEAD_LEN); w++)
      r[w*REGS_DATA_W +: REGS_DATA_W] = SKMAP_HEAD_FLAT[w*REGS_DATA_W +: REGS_DATA_W];
    off = sksv_skmap_pkg::SKMAP_HEAD_LEN;
    // kids
    for (int w = 0; w < int'(SKMAP_KIDS_LEN); w++)
      r[(off+w)*REGS_DATA_W +: REGS_DATA_W] = 32'(SKMAP_KIDS[w]);
    off += SKMAP_KIDS_LEN;
    // sub: byte align word (only when byte_align > 1), then 3 words per
    // external memory, then the head pad (zeros, already 0)
    if (SKMAP_SUB_NO_PAD_LEN > 0) begin
      if (skmap_sub_byte_align_len(SKMAP_BYTE_ALIGN) > 0) begin
        r[off*REGS_DATA_W +: REGS_DATA_W] = sksv_skmap_pkg::skmap_sub_byte_align_word(SKMAP_BYTE_ALIGN);
        off += 1;
      end
      for (int ii = 0; ii < int'(EXT_MEM_LEN); ii++) begin
        r[(off+ii*3+0)*REGS_DATA_W +: REGS_DATA_W] = sksv_skmap_pkg::skmap_sub_ext_mem_word0(ext_mem_acc(ii));
        r[(off+ii*3+1)*REGS_DATA_W +: REGS_DATA_W] = REGS_DATA_W'(external_mem_base_addr(ii));
        r[(off+ii*3+2)*REGS_DATA_W +: REGS_DATA_W] = REGS_DATA_W'(ext_mem_size(ii));
      end
      off += SKMAP_SUB_EXTERNAL_MEM_LEN * EXT_MEM_LEN;
    end
    off += SKMAP_SUBHEAD_PAD_LEN;
    // k regs
    for (int w = 0; w < int'(REGS_K_LEN); w++)
      r[(off+w)*REGS_DATA_W +: REGS_DATA_W] = REGS_K_FLAT[w*REGS_DATA_W +: REGS_DATA_W];
    return r;
  endfunction

  localparam logic [K_IMG_W-1:0] RAMFACE_K_REGS_FLAT = build_k_regs_img();

  // -------------------------------------------------------------------------
  // assertions (replica of the VHDL architecture asserts): FINAL blocks, not
  // initial ones, for the reason explained in sksv_mux_1hot.sv (Vivado synthesis
  // ignores initial; the C++ tb_main calls final() right after the
  // construction, so a misconfiguration still stops the run before its first
  // clock edge)
  // -------------------------------------------------------------------------
  final begin
    if (EXT_MEM_LEN > 32)
      $fatal(1, "sksv_skmap_module: EXT_MEM_LEN(%0d) above 32 exceeds the 1024 bit window of the sksv_skmap_pkg external memory helpers", EXT_MEM_LEN);
    if (REGS_VAR_LEN == 0)
      $fatal(1, "sksv_skmap_module: REGS_VAR_LEN must be at least 1, the flat variable register ports need a non empty range");
    if (EXT_MEM_LEN > 0 && RAMFACE_DATA_W == 0)
      $fatal(1, "sksv_skmap_module: misconfigured, external memory with RAMFACE_DATA_W = 0");
    for (int ii = 0; ii < int'(EXT_MEM_LEN); ii++) begin
      if (ext_mem_data_w(ii) != RAMFACE_DATA_W)
        $fatal(1, "sksv_skmap_module: external memory %0d data width %0d differs from the bus width %0d, width adaptation is not implemented",
          ii, ext_mem_data_w(ii), RAMFACE_DATA_W);
    end
    if (BASE_ADDR % sksv_skmap_pkg::SKMAP_ALIGMENT_SIZE_MAX != 0)
      $fatal(1, "sksv_skmap_module: BASE_ADDR(%0d) must be divisible by %0d", BASE_ADDR, sksv_skmap_pkg::SKMAP_ALIGMENT_SIZE_MAX);
    if (((RAMFACE_WREN_W-1) & RAMFACE_WREN_W) != 0)
      $fatal(1, "sksv_skmap_module: RAMFACE_WREN_W(%0d) must be a power of 2", RAMFACE_WREN_W);
    if (RPLY_TO_COMBINE_LATENCY < NEEDED_RPLY_TO_COMBINE_LATENCY)
      $fatal(1, "sksv_skmap_module: need more reply combine latency, DESIRED %0d, NEEDED %0d",
        RPLY_TO_COMBINE_LATENCY, NEEDED_RPLY_TO_COMBINE_LATENCY);
    if (((SKMAP_BYTE_ALIGN-1) & SKMAP_BYTE_ALIGN) != 0)
      $fatal(1, "sksv_skmap_module: SKMAP_BYTE_ALIGN(%0d) must be a power of 2", SKMAP_BYTE_ALIGN);
    // replica of the VHDL base-regs size reservation assert
    if (SKMAP_SIZE_BASE_REGS > SKMAP_SIZE_RESERVED_BASE_REGS)
      $fatal(1, "sksv_skmap_module: not enough skmap size reserved for base regs, needs %0d, reserved %0d",
        SKMAP_SIZE_BASE_REGS, SKMAP_SIZE_RESERVED_BASE_REGS);
    // replica of the VHDL module size assert (external memories included)
    if (SKMAP_SIZE_TOTAL > SKMAP_SIZE_RESERVED)
      $fatal(1, "sksv_skmap_module: not enough skmap size reserved for module (including external mem), needs %0d, reserved %0d",
        SKMAP_SIZE_TOTAL, SKMAP_SIZE_RESERVED);
  end

  // -------------------------------------------------------------------------
  // devices under test (replica of the VHDL instances)
  // -------------------------------------------------------------------------
  typedef Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_t;
  ramface_rply_t rply_to_combine_regs_k;
  ramface_rply_t rply_to_combine_regs_rw;
  ramface_rply_t rply_to_combine_ext [0:(EXT_MEM_LEN > 0 ? EXT_MEM_LEN : 1)-1];

  sksv_ramface_regs_k #(
    .BASE_ADDR      (BASE_ADDR_REGS_K),
    .RAMFACE_ADDR_W  (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W  (RAMFACE_DATA_W),
    .RAMFACE_WREN_W  (RAMFACE_WREN_W),
    .RAMFACE_LATENCY (RAMFACE_REG_LATENCY),
    .REGS_DATA_W    (REGS_DATA_W),
    .REGS_LEN       (K_IMG_WORDS),
    .REGS_K_FLAT    (RAMFACE_K_REGS_FLAT)
  ) i_ramface_regs_k (
    .clk_i          (clk_i),
    .ramface_ce_i    (ramface_ce_i),
    .ramface_rqst_i  (ramface_rqst_i),
    .ramface_rply_o  (rply_to_combine_regs_k)
  );

  sksv_ramface_regs_rw #(
    .BASE_ADDR          (BASE_ADDR_REGS_RW),
    .RAMFACE_ADDR_W      (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W      (RAMFACE_DATA_W),
    .RAMFACE_WREN_W      (RAMFACE_WREN_W),
    .REGS_LEN           (REGS_VAR_LEN),
    .REGS_DATA_W        (REGS_DATA_W),
    .RAMFACE_LATENCY     (RAMFACE_REG_LATENCY),
    .REGS_WR_INIT_FLAT  (REGS_VAR_WR_INIT_FLAT)
  ) i_ramface_regs_rw (
    .clk_i          (clk_i),
    .ramface_ce_i    (ramface_ce_i),
    .ramface_rqst_i  (ramface_rqst_i),
    .ramface_rply_o  (rply_to_combine_regs_rw),
    .regs_wr_wren_o (regs_var_wr_wren_o),
    .regs_wr_data_o (regs_var_wr_data_o),
    .regs_rd_data_i (regs_var_rd_data_i)
  );

  // ---- replica of the gl_external_ram generate loop ----
  if (EXT_MEM_LEN > 0) begin : g_ext_mem
    for (genvar ii = 0; ii < int'(EXT_MEM_LEN); ii++) begin : gl_mem
      localparam int unsigned MEM_DEPTH    = ext_mem_depth(ii);
      localparam int unsigned MEM_ADDR_W   = ($clog2(MEM_DEPTH) < 1 ? 1 : $clog2(MEM_DEPTH));
      localparam int unsigned MEM_LATENCY  = ext_mem_latency(ii);
      localparam int unsigned MEM_BASE_WORD = external_mem_base_addr(ii)/RAMFACE_WREN_W;

      Ramface #(RAMFACE_DATA_W, MEM_ADDR_W, RAMFACE_WREN_W)::rqst_t mem_rqst;
      logic mem_en_rd;
      logic mem_en_wr;

      sksv_ramface_map_local #(
        .RAMFACE_ADDR_W            (RAMFACE_ADDR_W),
        .RAMFACE_DATA_W            (RAMFACE_DATA_W),
        .RAMFACE_WREN_W            (RAMFACE_WREN_W),
        .RAMFACE_LOCAL_BASE_ADDR   (MEM_BASE_WORD),
        .LOCAL_RAMFACE_DEPTH       (MEM_DEPTH),
        .LOCAL_RAMFACE_DATA_W      (RAMFACE_DATA_W), // equal widths, asserted
        .LOCAL_RAMFACE_WREN_W      (RAMFACE_WREN_W),
        .LOCAL_RAMFACE_LATENCY     (MEM_LATENCY),
        .RAMFACE_LATENCY           (ext_mem_rply_latency(ii))
      ) i_map_local (
        .clk_i                    (clk_i),
        .ramface_ce_i              (ramface_ce_i),
        .ramface_rqst_i            (ramface_rqst_i),
        .local_ramface_rqst_o      (mem_rqst),
        .local_ramface_rqst_en_rd_o(mem_en_rd),
        .local_ramface_rqst_en_wr_o(mem_en_wr),
        .local_ramface_rply_i      (vec_ramface_external_mem_rply_i[ii]),
        .ramface_rply_o            (rply_to_combine_ext[ii])
      );

      assign vec_ramface_external_mem_rqst_en_rd_o[ii] = mem_en_rd;
      assign vec_ramface_external_mem_rqst_en_wr_o[ii] = mem_en_wr;

      // resize of the local request to the maximum widths (the VHDL
      // external_mem_rqst signal)
      assign vec_ramface_external_mem_rqst_o[ii].vld  = mem_rqst.vld;
      assign vec_ramface_external_mem_rqst_o[ii].addr = EXT_MEM_ADDR_W_MAX'(mem_rqst.addr);
      assign vec_ramface_external_mem_rqst_o[ii].wren = EXT_MEM_WREN_W_MAX'(mem_rqst.wren);
      assign vec_ramface_external_mem_rqst_o[ii].data = EXT_MEM_DATA_W_MAX'(mem_rqst.data);
    end : gl_mem
  end else begin : g_ext_mem_none
    // the one element dummy of the empty vec ports of the VHDL
    assign vec_ramface_external_mem_rqst_en_rd_o = '0;
    assign vec_ramface_external_mem_rqst_en_wr_o = '0;
    for (genvar ii_dummy = 0; ii_dummy < 1; ii_dummy++) begin : gl_dummy
      assign vec_ramface_external_mem_rqst_o[ii_dummy] = '0;
      // the dummy memory never replies
      assign rply_to_combine_ext[ii_dummy] = '0;
    end : gl_dummy
  end

  // replica of the rply_to_combine process: index 0 = regs_k, index 1 =
  // regs_rw, index 2+ii = external memory ii
  ramface_rply_t wrkr_rply [0:RPLY_TO_COMBINE_LEN-1];
  always_comb begin
    wrkr_rply[0] = rply_to_combine_regs_k;
    wrkr_rply[1] = rply_to_combine_regs_rw;
    for (int ii = 0; ii < int'(EXT_MEM_LEN); ii++) wrkr_rply[2+ii] = rply_to_combine_ext[ii];
  end

  sksv_ramface_rply_combine #(
    .RAMFACE_DATA_W         (RAMFACE_DATA_W),
    .WRKR_LEN              (RPLY_TO_COMBINE_LEN),
    .LATENCY               (RPLY_TO_COMBINE_LATENCY),
    .WRKR_VEC_LATENCY_EN   (EXT_MEM_LEN > 0),
    .WRKR_VEC_LATENCY_FLAT (WRKR_VEC_LATENCY_FLAT)
  ) i_ramface_rply_combine (
    .clk_i         (clk_i),
    .ce_i          (ramface_ce_i),
    .wrkr_rply_i   (wrkr_rply),
    .mstr_rply_o   (ramface_rply_o)
  );

endmodule

`default_nettype wire
