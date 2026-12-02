// raminf_pkg.sv
// Raminf (RAM INFace) package: system verilog replica of the VHDL `ramface_pkg`
// (fw/lib/vhdl/ramface/ramface_pkg.vhd) and of the helper packages used by the
// ramface modules (basic_pkg / vec_pkg math, and the `*_ipkg` latency models).
//
// Raminf::rqst_t and Raminf::rply_t are the basis of the raminf interface.
// The name `raminf` is used instead of `ramface` so that system verilog and
// vhdl modules can be mixed without name clashes.
//
// Mapping of the VHDL records:
//   ramface_rqst_t.en   -> Raminf::rqst_t.vld
//   ramface_rply_t.en   -> Raminf::rply_t.vld
//   ramface_rply_t.fail -> Raminf::rply_t.error
//
// Modules reference the interface types in their ports as
//   Raminf #(DATA_W, ADDR_W, WREN_W)::rqst_t / Raminf #(DATA_W)::rply_t
// This package does NOT import itself into the compilation unit scope. Every
// module that uses the unqualified symbols of this package declares its own
// module scope import in its header, e.g.:
//   module foo import raminf_pkg::*; #(...) (...);
// so the import is visible to the ports/parameters of that module and does not
// leak into the other files of the compilation unit.

`default_nettype none

package raminf_pkg;

  // Interface type holder: Raminf::rqst_t and Raminf::rply_t
  class Raminf #(
    parameter int DATA_W = 64,
    parameter int ADDR_W = 32-$clog2(DATA_W/8),
    parameter int WREN_W = DATA_W/8
  );

    // replica of VHDL ramface_rqst_t (en -> vld)
    typedef struct packed {
      logic              vld;
      logic [WREN_W-1:0] wren;
      logic [ADDR_W-1:0] addr;
      logic [DATA_W-1:0] data;
    } rqst_t;

    // replica of VHDL ramface_rply_t (en -> vld, fail -> error)
    typedef struct packed {
      logic              vld;
      logic              error;
      logic [DATA_W-1:0] data;
    } rply_t;

    // replica of VHDL ramface_rqst_ro_t (en -> vld), the request of a read
    // only memory (no wren, no data)
    typedef struct packed {
      logic              vld;
      logic [ADDR_W-1:0] addr;
    } rqst_ro_t;
  endclass

  // replica of reduce_bitwise_tree_ipkg.reduce_bitwise_tree_op_t
  typedef enum bit [1:0] { RAMINF_RED_BIT_OR, RAMINF_RED_BIT_AND, RAMINF_RED_BIT_XOR } raminf_reduce_bitwise_op_t;
  // replica of reduce_num_tree_ipkg.reduce_num_tree_op_t
  typedef enum bit [1:0] { RAMINF_RED_NUM_ADD, RAMINF_RED_NUM_MAX, RAMINF_RED_NUM_MIN } raminf_reduce_num_op_t;

  //-----------------------------------------------------------------------------
  // math helpers (replica of the basic_pkg functions)
  //-----------------------------------------------------------------------------

  // replica of basic_pkg.ceil_div
  function automatic int unsigned raminf_ceil_div(input int unsigned num, input int unsigned div);
    return (num + div - 1) / div;
  endfunction

  // replica of basic_pkg.ceil_log_base
  function automatic int unsigned raminf_ceil_log_base(input int unsigned num, input int unsigned base);
    int unsigned power  = 1;
    int unsigned result = 0;
    while (power < num) begin
      power *= base;
      result++;
    end
    return result;
  endfunction

  // replica of basic_pkg.ceil_log2
  function automatic int unsigned raminf_ceil_log2(input int unsigned num);
    return raminf_ceil_log_base(num, 2);
  endfunction

  // replica of basic_pkg.ceil_root (smallest result with result**root >= num)
  function automatic int unsigned raminf_ceil_root(input int unsigned num, input int unsigned root);
    int unsigned lo = 1;
    int unsigned hi = num;
    if (root == 0)   return 0;
    if (num <= 1)    return num;
    while (lo < hi) begin
      int unsigned mid   = lo + (hi - lo) / 2;
      int unsigned power = 1;
      for (int i = 0; i < int'(root); i++) begin
        power *= mid;
        if (power >= num) break;
      end
      if (power >= num) hi = mid;
      else              lo = mid + 1;
    end
    return lo;
  endfunction

  //-----------------------------------------------------------------------------
  // raminf geometry helpers (replica of the ramface_pkg functions)
  //-----------------------------------------------------------------------------

  // replica of ramface_pkg.get_ramface_local_depth
  function automatic int unsigned raminf_get_local_depth(
    input int unsigned regs_len,
    input int unsigned regs_data_w,
    input int unsigned raminf_data_w
  );
    return raminf_ceil_div(regs_len*regs_data_w, raminf_data_w);
  endfunction

  // replica of ramface_pkg.get_ramface_ram_pad
  function automatic int unsigned raminf_get_ram_pad(
    input int unsigned regs_len,
    input int unsigned regs_data_w,
    input int unsigned raminf_data_w
  );
    int unsigned depth = raminf_get_local_depth(regs_len, regs_data_w, raminf_data_w);
    return (depth*raminf_data_w/regs_data_w) - regs_len;
  endfunction

  //-----------------------------------------------------------------------------
  // latency models (replica of the VHDL `*_ipkg` packages)
  //-----------------------------------------------------------------------------

  // replica of ramface_rqst_local_decode_ipkg.LATENCY
  localparam int unsigned RAMINF_RQST_LOCAL_DECODE_LATENCY = 1;
  // replica of ramface_regs_rw_ipkg.RAMFACE_LATENCY / ramface_regs_k_ipkg.RAMFACE_LATENCY
  localparam int unsigned RAMINF_REGS_LATENCY              = 1 + RAMINF_RQST_LOCAL_DECODE_LATENCY;
  // replica of reduce_bitwise_tree_ipkg.DEV_LUT_INPUTS_OPTIMAL
  localparam int unsigned RAMINF_DEV_LUT_INPUTS_OPTIMAL    = 6;

  // replica of reduce_bitwise_tree_ipkg.get_latency
  function automatic int unsigned raminf_reduce_bitwise_tree_get_latency(
    input int unsigned src_len,
    input int unsigned lut_w = RAMINF_DEV_LUT_INPUTS_OPTIMAL
  );
    if (src_len == 1) return 0;
    return raminf_ceil_log_base(src_len, lut_w);
  endfunction

  // replica of reduce_num_tree_ipkg.get_latency
  function automatic int unsigned raminf_reduce_num_tree_get_latency(input int unsigned src_len);
    return raminf_ceil_log2(src_len);
  endfunction

  // replica of mux_1hot_ipkg.get_latency
  function automatic int unsigned raminf_mux_1hot_get_latency(
    input int unsigned src_len,
    input int unsigned lut_w = RAMINF_DEV_LUT_INPUTS_OPTIMAL
  );
    if (src_len == 1)  return 0;
    if (src_len <= 4)  return 1;
    return raminf_reduce_bitwise_tree_get_latency(src_len, lut_w) + 1;
  endfunction

  // replica of ramface_rply_combine_ipkg.get_latency
  function automatic int unsigned raminf_rply_combine_get_latency(
    input int unsigned wrkr_len,
    input int unsigned lut_w = RAMINF_DEV_LUT_INPUTS_OPTIMAL
  );
    return raminf_mux_1hot_get_latency(wrkr_len, lut_w);
  endfunction

  // replica of ramface_rqst_w_adapt_ipkg.get_latency / get_LATENCY, the width
  // adapters are only implemented for equal widths (the VHDL reports FAILURE
  // for different widths, the $fatal below is the equivalent)
  function automatic int unsigned raminf_w_adapt_get_latency(
    input int unsigned src_data_w,
    input int unsigned dst_data_w
  );
    if (src_data_w != dst_data_w) begin
      $fatal(1, "raminf_w_adapt_get_latency: width adapt is not yet implemented, src %0d, dst %0d",
        src_data_w, dst_data_w);
    end
    return 0;
  endfunction

  // replica of ramface_map_local_ipkg.get_LATENCY (equal widths path, the
  // width adapt latency of different widths is reported by the replica of the
  // ramface_map_local latency assert)
  function automatic int unsigned raminf_map_local_get_latency(
    input int unsigned raminf_data_w,
    input int unsigned local_raminf_data_w,
    input int unsigned local_raminf_latency
  );
    return local_raminf_latency + RAMINF_RQST_LOCAL_DECODE_LATENCY
         + raminf_w_adapt_get_latency(raminf_data_w, local_raminf_data_w)
         + raminf_w_adapt_get_latency(raminf_data_w, local_raminf_data_w);
  endfunction

endpackage

`default_nettype wire
