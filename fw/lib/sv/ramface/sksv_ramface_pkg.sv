// sksv_ramface_pkg.sv
// Ramface (RAM INFace) package: system verilog replica of the VHDL `ramface_pkg`
// (fw/lib/vhdl/ramface/ramface_pkg.vhd) and of the latency models used by the
// ramface modules (the `*_ipkg` packages). The general purpose maths of
// sksv_basic_pkg.vhd is not here, it is in sksv_basic_pkg (fw/lib/sv/pkg/sksv_basic_pkg.sv).
//
// Ramface::rqst_t and Ramface::rply_t are the basis of the ramface interface.
// The name `ramface` is used instead of `ramface` so that system verilog and
// vhdl modules can be mixed without name clashes.
//
// Mapping of the VHDL records:
//   ramface_rqst_t.en   -> Ramface::rqst_t.vld
//   ramface_rply_t.en   -> Ramface::rply_t.vld
//   ramface_rply_t.fail -> Ramface::rply_t.error
//
// Modules reference the interface types in their ports as
//   Ramface #(DATA_W, ADDR_W, WREN_W)::rqst_t / Ramface #(DATA_W)::rply_t
// This package does NOT import itself into the compilation unit scope. Every
// module that uses the unqualified symbols of this package declares its own
// module scope import in its header, e.g.:
//   module foo import sksv_ramface_pkg::*; #(...) (...);
// so the import is visible to the ports/parameters of that module and does not
// leak into the other files of the compilation unit.

`default_nettype none

package sksv_ramface_pkg;

  // the maths of sksv_basic_pkg (a package scope import, it does not leak into the
  // compilation unit), hdldepends orders sksv_basic_pkg.sv before this file over it
  import sksv_basic_pkg::*;

  // Interface type holder: Ramface::rqst_t and Ramface::rply_t
  class Ramface #(
    parameter int DATA_W,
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
  typedef enum bit [1:0] { RAMFACE_RED_BIT_OR, RAMFACE_RED_BIT_AND, RAMFACE_RED_BIT_XOR } ramface_reduce_bitwise_op_t;
  // replica of reduce_num_tree_ipkg.reduce_num_tree_op_t
  typedef enum bit [1:0] { RAMFACE_RED_NUM_ADD, RAMFACE_RED_NUM_MAX, RAMFACE_RED_NUM_MIN } ramface_reduce_num_op_t;

  //-----------------------------------------------------------------------------
  // ramface geometry helpers (replica of the ramface_pkg functions)
  //-----------------------------------------------------------------------------

  // replica of ramface_pkg.get_ramface_local_depth
  function automatic int unsigned ramface_get_local_depth(
    input int unsigned regs_len,
    input int unsigned regs_data_w,
    input int unsigned ramface_data_w
  );
    return ceil_div(regs_len*regs_data_w, ramface_data_w);
  endfunction

  // replica of ramface_pkg.get_ramface_ram_pad
  function automatic int unsigned ramface_get_ram_pad(
    input int unsigned regs_len,
    input int unsigned regs_data_w,
    input int unsigned ramface_data_w
  );
    int unsigned depth = ramface_get_local_depth(regs_len, regs_data_w, ramface_data_w);
    return (depth*ramface_data_w/regs_data_w) - regs_len;
  endfunction

  //-----------------------------------------------------------------------------
  // latency models (replica of the VHDL `*_ipkg` packages)
  //-----------------------------------------------------------------------------

  // replica of ramface_rqst_local_decode_ipkg.LATENCY
  localparam int unsigned RAMFACE_RQST_LOCAL_DECODE_LATENCY = 1;
  // replica of ramface_regs_rw_ipkg.RAMFACE_LATENCY / ramface_regs_k_ipkg.RAMFACE_LATENCY
  localparam int unsigned RAMFACE_REGS_LATENCY              = 1 + RAMFACE_RQST_LOCAL_DECODE_LATENCY;
  // replica of reduce_bitwise_tree_ipkg.DEV_LUT_INPUTS_OPTIMAL
  localparam int unsigned RAMFACE_DEV_LUT_INPUTS_OPTIMAL    = 6;

  // replica of reduce_bitwise_tree_ipkg.get_latency
  function automatic int unsigned ramface_reduce_bitwise_tree_get_latency(
    input int unsigned src_len,
    input int unsigned lut_w = RAMFACE_DEV_LUT_INPUTS_OPTIMAL
  );
    if (src_len == 1) return 0;
    return ceil_log_base(src_len, lut_w);
  endfunction

  // replica of reduce_num_tree_ipkg.get_latency
  function automatic int unsigned ramface_reduce_num_tree_get_latency(input int unsigned src_len);
    return $clog2(src_len);
  endfunction

  // replica of mux_1hot_ipkg.get_latency
  function automatic int unsigned ramface_mux_1hot_get_latency(
    input int unsigned src_len,
    input int unsigned lut_w = RAMFACE_DEV_LUT_INPUTS_OPTIMAL
  );
    if (src_len == 1)  return 0;
    if (src_len <= 4)  return 1;
    return ramface_reduce_bitwise_tree_get_latency(src_len, lut_w) + 1;
  endfunction

  // replica of ramface_rply_combine_ipkg.get_latency
  function automatic int unsigned ramface_rply_combine_get_latency(
    input int unsigned wrkr_len,
    input int unsigned lut_w = RAMFACE_DEV_LUT_INPUTS_OPTIMAL
  );
    return ramface_mux_1hot_get_latency(wrkr_len, lut_w);
  endfunction

  // replica of ramface_rqst_w_adapt_ipkg.get_latency / get_LATENCY, the width
  // adapters are only implemented for equal widths (the VHDL reports FAILURE
  // for different widths, the $fatal below is the equivalent)
  function automatic int unsigned ramface_w_adapt_get_latency(
    input int unsigned src_data_w,
    input int unsigned dst_data_w
  );
    if (src_data_w != dst_data_w) begin
      $fatal(1, "ramface_w_adapt_get_latency: width adapt is not yet implemented, src %0d, dst %0d",
        src_data_w, dst_data_w);
    end
    return 0;
  endfunction

  // replica of ramface_map_local_ipkg.get_LATENCY (equal widths path, the
  // width adapt latency of different widths is reported by the replica of the
  // ramface_map_local latency assert)
  function automatic int unsigned ramface_map_local_get_latency(
    input int unsigned ramface_data_w,
    input int unsigned local_ramface_data_w,
    input int unsigned local_ramface_latency
  );
    return local_ramface_latency + RAMFACE_RQST_LOCAL_DECODE_LATENCY
         + ramface_w_adapt_get_latency(ramface_data_w, local_ramface_data_w)
         + ramface_w_adapt_get_latency(ramface_data_w, local_ramface_data_w);
  endfunction

endpackage

`default_nettype wire
