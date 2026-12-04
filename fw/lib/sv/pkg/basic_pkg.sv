// basic_pkg.sv
// System verilog replica of the general purpose helpers of the VHDL
// `basic_pkg` (fw/lib/vhdl/pkg/basic_pkg.vhd). These are the maths of the
// elaboration time geometry of the modules (the parameter defaults and the
// localparams of delay_const / mux_sel_1hot / reduce_tree_bitwise /
// reduce_tree_num / raminf_* / skmap_*), nothing of them reaches the logic.
//
// The VHDL package holds 3 more groups which have no replica here, system
// verilog has them natively:
//   * the fixed width integer subtypes (uint8_t / sint16_t ...)  -> int / bit
//   * the std_logic conversions (to_slv / to_sl / to_bool ...)   -> a cast
//   * the flat_vec helpers (from_flat_vec / to_flat_vec)         -> a packed array
// and `zeros` / `resize` / `if_then_else` which are a `'0`, a padding in the
// declaration of the signal and the ternary operator.
//
// Like raminf_pkg, this package does NOT import itself into the compilation
// unit scope. Every module that uses the unqualified symbols of this package
// declares its own module scope import in its header, e.g.:
//   module foo import basic_pkg::*; #(...) (...);
// so the import is visible to the ports/parameters of that module and does not
// leak into the other files of the compilation unit. The import is also what
// hdldepends uses to order this file before the modules using it.

`default_nettype none

package basic_pkg;

  //-----------------------------------------------------------------------------
  // maths (replica of the maths section of basic_pkg.vhd)
  //-----------------------------------------------------------------------------

  // replica of basic_pkg.ceil_div
  function automatic int unsigned ceil_div(input int unsigned num, input int unsigned div);
    return (num + div - 1) / div;
  endfunction

  // replica of basic_pkg.ceil_multiple
  function automatic int unsigned ceil_multiple(input int unsigned num, input int unsigned multiple);
    return ceil_div(num, multiple) * multiple;
  endfunction

  // replica of basic_pkg.ceil_log_base (the smallest result with
  // base**result >= num), the VHDL reports FAILURE for a base <= 1
  function automatic int unsigned ceil_log_base(input int unsigned num, input int unsigned base);
    int unsigned power  = 1;
    int unsigned result = 0;
    if (base <= 1)
      $fatal(1, "basic_pkg.ceil_log_base: base = %0d requires a base > 1", base);
    while (power < num) begin
      power  = power * base;
      result = result + 1;
    end
    return result;
  endfunction

  // replica of basic_pkg.ceil_log2
  function automatic int unsigned ceil_log2(input int unsigned num);
    return ceil_log_base(num, 2);
  endfunction

  // replica of basic_pkg.ceil_power_of_2
  function automatic int unsigned ceil_power_of_2(input int unsigned num);
    return 1 << ceil_log2(num);
  endfunction

  // replica of basic_pkg.is_power_of_2
  function automatic bit is_power_of_2(input int unsigned num);
    return ceil_power_of_2(num) == num;
  endfunction

  // replica of basic_pkg.ceil_root (the smallest result with result**root >= num)
  function automatic int unsigned ceil_root(input int unsigned num, input int unsigned root);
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

  // replica of basic_pkg.promote_to_sw_w, a width to the power of 2 number of
  // bytes which hold it (the width of a software word). The VHDL writes it
  // `2 ** ceil_log2(ceil_multiple(8, w))`, the two arguments of ceil_multiple
  // the other way round; the two expressions agree for every width: the
  // multiple of 8 which follows w never passes the power of 2 above w.
  function automatic int unsigned promote_to_sw_w(input int unsigned w);
    return 1 << ceil_log2(ceil_multiple(w, 8));
  endfunction

endpackage

`default_nettype wire
