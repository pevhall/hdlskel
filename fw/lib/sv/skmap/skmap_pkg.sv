// skmap_pkg.sv
// System verilog replica of the VHDL package skmap_pkg (fw/lib/vhdl/skmap/
// skmap_pkg.vhd) limited to the constants and the head/sub image helpers that
// are used by skmap_unit.sv (the VHDL skmap_module).
//
// The name `skmap_pkg` is kept identical to the VHDL package (so the skmap
// namespace is clearly separated from the raminf one); only the skmap_module
// ENTITY is renamed to skmap_unit to avoid the VHDL/SV name clash.
//
// The head image is built by skmap_head_flat, a replica of
// skmap_pkg.to_vec_slv32/to_vec_int (which pack the head record fields with
// misc_pkg.to_flat_rec: field index 0 occupies the least significant slice, the
// fields are stacked towards the msb in the order id, sync, version, reserved,
// checksum, len_kids, len_sub, len_k, len_var). The result is the SKMAP_HEAD_W
// wide flat image, word 0 (32 bits) at the least significant slice.

`default_nettype none

package skmap_pkg;

  // replica of skmap_pkg constants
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

  // sub ids (replica of skmap_pkg sub section)
  localparam logic [7:0] SKMAP_SUB_ID_PAD          = 8'h00;
  localparam logic [7:0] SKMAP_SUB_ID_BYTE_ALIGN   = 8'h1A;
  localparam logic [7:0] SKMAP_SUB_ID_EXTERNAL_MEM = 8'h3B;
  localparam int unsigned SKMAP_SUB_EXTERNAL_MEM_LEN = 3;

  // replica of skmap_pkg.to_skmap_id + to_vec_slv32(head) + to_vec_int(head):
  // returns the SKMAP_HEAD_W wide head image (word 0 at the lsb).
  // `id` is the already ordered id image (skmap_pkg.to_slv(string) places the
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

  // replica of skmap_pkg.make_skmap_sub_byte_align: the byte align sub is only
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

endpackage

`default_nettype wire
