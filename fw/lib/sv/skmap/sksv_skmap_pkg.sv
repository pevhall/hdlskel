// sksv_skmap_pkg.sv
// System verilog replica of the VHDL package sksv_skmap_pkg (fw/lib/vhdl/skmap/
// sksv_skmap_pkg.vhd) limited to the constants and the head/sub image helpers that
// are used by sksv_skmap_module.sv (the VHDL skmap_module).
//
// The name `sksv_skmap_pkg` is kept identical to the VHDL package (so the skmap
// namespace is clearly separated from the ramface one); only the skmap_module
// ENTITY is renamed to sksv_skmap_module to avoid the VHDL/SV name clash.
//
// The head image is built by skmap_head_flat, a replica of
// sksv_skmap_pkg.to_vec_slv32/to_vec_int (which pack the head record fields with
// misc_pkg.to_flat_rec: field index 0 occupies the least significant slice, the
// fields are stacked towards the msb in the order id, sync, version, reserved,
// checksum, len_kids, len_sub, len_k, len_var). The result is the SKMAP_HEAD_W
// wide flat image, word 0 (32 bits) at the least significant slice.

`default_nettype none

package sksv_skmap_pkg;

  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;

  // replica of sksv_skmap_pkg constants
  localparam int unsigned SKMAP_HEAD_LEN      = 4;
  localparam int unsigned SKMAP_WORD_BYTES    = 4;
  localparam int unsigned SKMAP_WORD_W        = SKMAP_WORD_BYTES * 8; // 32
  localparam int unsigned SKMAP_HEAD_W        = SKMAP_HEAD_LEN * SKMAP_WORD_W; // 128

  localparam int unsigned SKMAP_ALIGMENT_SIZE_MAX = 16;

  // replica of skmap_module_ipkg.SKMAP_SIZE_RESERVED_DEFAULT (the default of
  // the SKMAP_SIZE_RESERVED and SKMAP_SIZE_RESERVED_BASE_REGS generics)
  localparam int unsigned SKMAP_SIZE_RESERVED_DEFAULT = 32'h100;

  // head field widths (replica of SKMAP_HEAD_WS, stacked lsb -> msb)
  localparam int unsigned SKMAP_ID_BYTES      = 8;
  localparam int unsigned SKMAP_ID_W          = SKMAP_ID_BYTES * 8; // 64
  localparam int unsigned SKMAP_SYNC_W        = 8;
  localparam int unsigned SKMAP_VERSION_W     = 4;
  localparam int unsigned SKMAP_RESERVED_W    = 4;
  localparam int unsigned SKMAP_CHECKSUM_W    = 16;
  localparam int unsigned SKMAP_LEN_KIDS_W    = 8;
  localparam int unsigned SKMAP_LEN_SUB_W     = 8;
  localparam int unsigned SKMAP_LEN_K_W       = 8;
  localparam int unsigned SKMAP_LEN_VAR_W     = 8;

  localparam logic [SKMAP_SYNC_W-1:0] SKMAP_SYNC = 8'hD8;

  // sub ids (replica of sksv_skmap_pkg sub section)
  localparam logic [7:0] SKMAP_SUB_ID_PAD          = 8'h00;
  localparam logic [7:0] SKMAP_SUB_ID_BYTE_ALIGN   = 8'h1A;
  localparam logic [7:0] SKMAP_SUB_ID_EXTERNAL_MEM = 8'h3B;
  localparam int unsigned SKMAP_SUB_EXTERNAL_MEM_LEN = 3;

  // replica of sksv_skmap_pkg.to_skmap_id + to_vec_slv32(head) + to_vec_int(head):
  // returns the SKMAP_HEAD_W wide head image (word 0 at the lsb).
  // `id` is the already ordered id image (sksv_skmap_pkg.to_slv(string) places the
  // first character of the string at the least significant byte).
  function automatic logic [SKMAP_HEAD_W-1:0] skmap_head_flat(
    input logic [SKMAP_ID_W-1:0]       id,
    input logic [SKMAP_VERSION_W-1:0]  version,
    input logic [SKMAP_CHECKSUM_W-1:0] checksum,
    input logic [SKMAP_LEN_KIDS_W-1:0] len_kids,
    input logic [SKMAP_LEN_SUB_W-1:0]  len_sub,
    input logic [SKMAP_LEN_K_W-1:0]    len_k,
    input logic [SKMAP_LEN_VAR_W-1:0]  len_var
  );
    logic [SKMAP_HEAD_W-1:0] r;
    int unsigned             off;
    r   = '0;
    off = 0;
    r[off +: SKMAP_ID_W]       = id;               off += SKMAP_ID_W;
    r[off +: SKMAP_SYNC_W]     = SKMAP_SYNC;       off += SKMAP_SYNC_W;
    r[off +: SKMAP_VERSION_W]  = version;          off += SKMAP_VERSION_W;
    r[off +: SKMAP_RESERVED_W] = '0;               off += SKMAP_RESERVED_W;
    r[off +: SKMAP_CHECKSUM_W] = checksum;         off += SKMAP_CHECKSUM_W;
    r[off +: SKMAP_LEN_KIDS_W] = len_kids;         off += SKMAP_LEN_KIDS_W;
    r[off +: SKMAP_LEN_SUB_W]  = len_sub;          off += SKMAP_LEN_SUB_W;
    r[off +: SKMAP_LEN_K_W]    = len_k;            off += SKMAP_LEN_K_W;
    r[off +: SKMAP_LEN_VAR_W]  = len_var;          off += SKMAP_LEN_VAR_W;
    return r;
  endfunction

  // replica of sksv_skmap_pkg.make_skmap_sub_byte_align: the byte align sub is only
  // emitted when byte_align > 1 (0 and 1 produce an empty sub)
  function automatic int unsigned skmap_sub_byte_align_len(input int unsigned byte_align);
    if (byte_align == 0 || byte_align == 1) return 0;
    return 1;
  endfunction

  // replica of the single byte align sub word:
  // skmap_sub_id_byte_align + 2**8 * byte_align
  // the sub word is 32 bits wide (SKMAP_WORD_W); the byte align id is the low
  // byte, byte_align follows in the next byte (the sub is only used when
  // byte_align > 1, which never happens for the byte_align 0/1 replica path)
  function automatic logic [SKMAP_WORD_W-1:0] skmap_sub_byte_align_word(input int unsigned byte_align);
    logic [SKMAP_WORD_W-1:0] r;
    r = '0;
    r[7:0]   = SKMAP_SUB_ID_BYTE_ALIGN;
    r[15:8]  = byte_align[7:0];
    return r;
  endfunction

  //---------------------------------------------------------------------------
  // external memory helpers (replica of the sksv_skmap_pkg / skmap_module_ipkg
  // external memory section)
  //
  // The skmap_external_mem_t record vector of the VHDL travels through the
  // flat packed parameters of the system verilog replica (one field per
  // memory). The helpers below take such a flat as a fixed width window
  // (EXT_MEM_FLAT_W bits, a narrower flat is zero extended by the argument
  // assignment), field ii of a field_w wide flat at ii*field_w.
  //---------------------------------------------------------------------------

  localparam int unsigned EXT_MEM_FLAT_W = 1024; // window of the flat parameter arguments

  // replica of the skmap_acc_t -> integer encoding (priv_acc_to_int):
  // na = 0, k = 1, ro = 2, rc = 3, rw = 4, wt = 5
  localparam int unsigned SKMAP_ACC_INT_NA = 0;
  localparam int unsigned SKMAP_ACC_INT_K  = 1;
  localparam int unsigned SKMAP_ACC_INT_RO = 2;
  localparam int unsigned SKMAP_ACC_INT_RC = 3;
  localparam int unsigned SKMAP_ACC_INT_RW = 4;
  localparam int unsigned SKMAP_ACC_INT_WT = 5;

  // field idx of a flat, 32 bits per field / 8 bits per field (the width of a
  // part select must be a constant, so the two field widths have their own
  // accessor)
  function automatic int unsigned skmap_ext_mem_field32(
    input logic [EXT_MEM_FLAT_W-1:0] flat,
    input int unsigned idx
  );
    return int'(flat[idx*32 +: 32]);
  endfunction

  function automatic int unsigned skmap_ext_mem_field8(
    input logic [EXT_MEM_FLAT_W-1:0] flat,
    input int unsigned idx
  );
    return int'(flat[idx*8 +: 8]);
  endfunction

  // maximum of a flat (8 bits per field) over len entries (0 when len is 0)
  function automatic int unsigned skmap_ext_mem_max_field8(
    input int unsigned len,
    input logic [EXT_MEM_FLAT_W-1:0] flat
  );
    int unsigned m = 0;
    for (int ii = 0; ii < int'(len); ii++) begin
      int unsigned v = skmap_ext_mem_field8(flat, ii);
      if (v > m) m = v;
    end
    return m;
  endfunction

  // maximum of a flat (32 bits per field) over len entries (0 when len is 0)
  function automatic int unsigned skmap_ext_mem_max_field32(
    input int unsigned len,
    input logic [EXT_MEM_FLAT_W-1:0] flat
  );
    int unsigned m = 0;
    for (int ii = 0; ii < int'(len); ii++) begin
      int unsigned v = skmap_ext_mem_field32(flat, ii);
      if (v > m) m = v;
    end
    return m;
  endfunction

  // replica of sksv_skmap_pkg.skmap_get_external_mem_size (bytes of one memory)
  function automatic int unsigned skmap_ext_mem_size(
    input int unsigned data_w,
    input int unsigned depth
  );
    return data_w/8 * depth;
  endfunction

  // replica of sksv_skmap_pkg.skmap_get_external_mem_max_size (maximum bytes over
  // the memories, data_w field 32 bits, depth field 32 bits)
  function automatic int unsigned skmap_ext_mem_max_size(
    input int unsigned len,
    input logic [EXT_MEM_FLAT_W-1:0] data_w_flat,
    input logic [EXT_MEM_FLAT_W-1:0] depth_flat
  );
    int unsigned m = 0;
    for (int ii = 0; ii < int'(len); ii++) begin
      int unsigned s = skmap_ext_mem_size(
          skmap_ext_mem_field32(data_w_flat, ii),
          skmap_ext_mem_field32(depth_flat,  ii));
      if (s > m) m = s;
    end
    return m;
  endfunction

  // replica of sksv_skmap_pkg.skmap_get_external_mem_max_addr_w: the maximum of
  // $clog2(depth) over the memories. Always at least 1: a one entry memory
  // has no address bit in the VHDL, system verilog needs a non empty packed
  // range for the port type
  function automatic int unsigned skmap_ext_mem_max_addr_w(
    input int unsigned len,
    input logic [EXT_MEM_FLAT_W-1:0] depth_flat
  );
    int unsigned m = 1;
    for (int ii = 0; ii < int'(len); ii++) begin
      int unsigned w = $clog2(skmap_ext_mem_field32(depth_flat, ii));
      if (w > m) m = w;
    end
    return m;
  endfunction

  // replica of sksv_skmap_pkg.skmap_get_external_mem_max_data_w: the maximum data
  // width over the memories, default_w when the vector is empty (the dummy
  // element the zero length VHDL vec maps to)
  function automatic int unsigned skmap_ext_mem_max_data_w(
    input int unsigned len,
    input logic [EXT_MEM_FLAT_W-1:0] data_w_flat,
    input int unsigned default_w
  );
    int unsigned m = skmap_ext_mem_max_field32(len, data_w_flat);
    if (m == 0) return default_w;
    return m;
  endfunction

  // replica of the worker reply latency of a memory in skmap_module (the
  // map_local latency, equal widths): skmap_module_ipkg is replicated in
  // sksv_skmap_module, this helper only computes the maximum over the memories
  function automatic int unsigned skmap_ext_mem_max_rply_latency(
    input int unsigned len,
    input logic [EXT_MEM_FLAT_W-1:0] latency_flat
  );
    int unsigned m = 0;
    for (int ii = 0; ii < int'(len); ii++) begin
      int unsigned l = skmap_ext_mem_field8(latency_flat, ii) + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY;
      if (l > m) m = l;
    end
    return m;
  endfunction

  // replica of skmap_module_ipkg.priv_EXTERNAL_MEM_BASE_ADDR_OFF: the base
  // address offset between two external memory regions (and of the first
  // region from the module base address)
  function automatic int unsigned skmap_ext_mem_base_addr_off(
    input int unsigned ext_mem_max_size,
    input int unsigned skmap_size_reserved_base_regs
  );
    int unsigned m = ext_mem_max_size;
    if (skmap_size_reserved_base_regs > m) m = skmap_size_reserved_base_regs;
    return 1 << $clog2(m);
  endfunction

  // replica of sksv_skmap_pkg.make_skmap_sub_external_mem, the 3 sub words:
  // word 0: skmap_sub_id_external_mem + 2**8*acc_int
  // word 1: base address (bytes), word 2: size (bytes), filled by the caller
  function automatic logic [SKMAP_WORD_W-1:0] skmap_sub_ext_mem_word0(input int unsigned acc_int);
    logic [SKMAP_WORD_W-1:0] r;
    r = '0;
    r[7:0]  = SKMAP_SUB_ID_EXTERNAL_MEM;
    r[15:8] = acc_int[7:0];
    return r;
  endfunction

endpackage

`default_nettype wire
