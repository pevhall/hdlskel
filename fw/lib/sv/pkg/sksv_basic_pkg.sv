// sksv_basic_pkg.sv
// System verilog replica of the general purpose helpers of the VHDL
// `sksv_basic_pkg` (fw/lib/vhdl/pkg/sksv_basic_pkg.vhd). These are the maths of the
// elaboration time geometry of the modules (the parameter defaults and the
// localparams of sksv_delay_fixed / sksv_mux_1hot / sksv_reduce_bitwise_tree /
// sksv_reduce_num_tree / ramface_* / skmap_*), nothing of them reaches the logic.
//
// The VHDL package holds 3 more groups which have no replica here, system
// verilog has them natively:
//   * the fixed width integer subtypes (uint8_t / sint16_t ...)  -> int / bit
//   * the std_logic conversions (to_slv / to_sl / to_bool ...)   -> a cast
//   * the flat_vec helpers (from_flat_vec / to_flat_vec)         -> a packed array
// and `zeros` / `resize` / `if_then_else` which are a `'0`, a padding in the
// declaration of the signal and the ternary operator.
//
// Like sksv_ramface_pkg, this package does NOT import itself into the compilation
// unit scope. Every module that uses the unqualified symbols of this package
// declares its own module scope import in its header, e.g.:
//   module foo import sksv_basic_pkg::*; #(...) (...);
// so the import is visible to the ports/parameters of that module and does not
// leak into the other files of the compilation unit. The import is also what
// hdldepends uses to order this file before the modules using it.

`default_nettype none

package sksv_basic_pkg;

  //-----------------------------------------------------------------------------
  // maths (replica of the maths section of sksv_basic_pkg.vhd)
  //-----------------------------------------------------------------------------
  // let max(a,b) = (a > b) ? a : b;
  function automatic int max ( input int a, input int b );
    return (a > b) ? a : b;
  endfunction

  // let min(a,b) = (a < b) ? a : b;
  function automatic int min ( input int a, input int b );
    return (a < b) ? a : b;
  endfunction

  // is x a power of two (1, 2, 4, 8 ...). Zero is not: 0 & (0-1) == 0 would
  // pass the mask test, so it is excluded explicitly. The bit and needs the
  // guard x >= 1 also because a negative int has the mask pattern of a power
  // of two more than once.
  function automatic bit is_pow2(input int x);
    if (x < 1) return 1'b0;
    return ((x & (x-1)) == 0);
  endfunction

  // floor(log2(x)) for x >= 1 (floor_log2(0) is undefined and reported). The
  // width $clog2 gives is ceil(log2(x)) for x > 1 and 0 for x <= 1, so the
  // floor is $clog2 on the powers of two and one below it on every other x.
  function automatic int floor_log2(input int x);
    if (x < 1)
      $fatal(1, "sksv_basic_pkg.floor_log2: x = %0d requires x >= 1", x);
    return $clog2(x) - (is_pow2(x) ? 0 : 1);
  endfunction

  // greatest common divisor, euclid's algorithm. gcd(0, 0) is 0.
  function automatic int unsigned gcd(input int unsigned a, input int unsigned b);
    while (b != 0) begin
      int unsigned remainder = a % b;
      a = b;
      b = remainder;
    end
    return a;
  endfunction

  // derive a seed from a base seed and an index. The golden-ratio constant
  // helps to separate adjacent seeds.
  function automatic int unsigned make_seed(
    input int unsigned base_seed,
    input int unsigned next = 1
  );
    return base_seed ^ (32'h9E37_79B9 * next);
  endfunction

  // replica of sksv_basic_pkg.ceil_div
  function automatic int unsigned ceil_div(input int unsigned num, input int unsigned div);
    return (num + div - 1) / div;
  endfunction

  // replica of sksv_basic_pkg.ceil_multiple
  function automatic int unsigned ceil_multiple(input int unsigned num, input int unsigned multiple);
    return ceil_div(num, multiple) * multiple;
  endfunction

  // replica of sksv_basic_pkg.ceil_log_base (the smallest result with
  // base**result >= num), the VHDL reports FAILURE for a base <= 1
  function automatic int unsigned ceil_log_base(input int unsigned num, input int unsigned base);
    int unsigned power  = 1;
    int unsigned result = 0;
    if (base <= 1)
      $fatal(1, "sksv_basic_pkg.ceil_log_base: base = %0d requires a base > 1", base);
    while (power < num) begin
      power  = power * base;
      result = result + 1;
    end
    return result;
  endfunction

  // NOTE: there is no ceil_log2 here; system verilog has it natively as
  // $clog2, whose value agrees with the VHDL skhd_basic_pkg.ceil_log2 on every
  // input (both give 0 for 0 and 1 and ceil(log2(num)) above it).

  // replica of sksv_basic_pkg.ceil_power_of_2
  function automatic int unsigned ceil_power_of_2(input int unsigned num);
    return 1 << $clog2(num);
  endfunction

  // replica of sksv_basic_pkg.is_power_of_2
  function automatic bit is_power_of_2(input int unsigned num);
    return ceil_power_of_2(num) == num;
  endfunction

  // replica of sksv_basic_pkg.ceil_root (the smallest result with result**root >= num)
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

  // replica of sksv_basic_pkg.promote_to_sw_w, a width to the power of 2 number of
  // bytes which hold it (the width of a software word). The VHDL writes it
  // `2 ** $clog2(ceil_multiple(8, w))`, the two arguments of ceil_multiple
  // the other way round; the two expressions agree for every width: the
  // multiple of 8 which follows w never passes the power of 2 above w.
  function automatic int unsigned promote_to_sw_w(input int unsigned w);
    return 1 << $clog2(ceil_multiple(w, 8));
  endfunction

endpackage

`default_nettype wire
