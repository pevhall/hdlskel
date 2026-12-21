// sksv_math_moving_adverage.sv
// Moving average of a stream of signed INT_W samples over the sliding window
// of the N = DELAY_FIXED + ctrl_delay_variable_i last ENABLED cycles, built
// on sksv_delay_variable (the delay/ directory): the delay line holds the
// window and hands back the sample which leaves it, so the module needs one
// adder and one subtractor per sample INSTEAD of an N-term adder tree:
//
//   sum(t) = sum(t - 1) + src_int_i(t) - x(t - N),  N = DELAY_FIXED + ctrl_delay_variable_i
//
// and x(t - N) is the tap of the delay line which the sum register clocks
// in. One derivation detail here, the reason the delay line runs with a
// DELAY_FIXED - 1 below: sksv_delay_variable lets the word of a push of the
// posedge t LEAVE on the cycle t + DELAY, so a register on its output
// clocks that word in on the EDGE t + DELAY + 1 - a consumer subtracts the
// word of a push D + 1 enabled cycles after the push when it feeds the
// delay line a DELAY of D. With the delay line of the DELAY_FIXED - 1 the
// subtraction of the edge which takes in the sample x(t) drains the sample
// x(t - N) of exactly N enabled cycles ago, the window is the N =
// DELAY_FIXED + ctrl_delay_variable_i last enabled samples, the newest of
// which is the sample of the edge itself, and the window slides by one
// sample per enabled cycle. The running sum is the exact sum of the N last
// samples once every subtraction drains a pushed word (see the valid
// below).
//
// The division: the average divides the running sum by a power of two, the
// arithmetic shift right by src_shift_i (>>> of agent.md's signed idiom, a
// floor towards minus infinity, no rounding). The module never divides by
// the window length itself: software picks src_shift_i = log2(N) for the
// plain mean of a power-of-two window (a control of 2^k - DELAY_FIXED with
// the shift k); any other shift is a scaled mean. A shift of INT_W or more
// is the >>> saturation of system verilog: the result is the sign extension
// of the sum (zero for a non-negative sum, minus one for a negative one).
//
// The control ctrl_delay_variable_i follows the convention of
// sksv_delay_variable: a stable cycle level, and stable over the delay
// window of a word. Here it is stricter than for the plain delay line: the
// running-sum bookkeeping assumes EVERY subtraction drains the sample which
// entered N enabled cycles ago, so a control which moves mid-stream leaves
// samples in the sum which are never subtracted again (the drain tap jumps
// over them). The control is a configuration value: set it, then pulse
// rst_i; the sum restarts from the clean partial window with it.
//
// The input has no src_vld: samples arrive on EVERY enabled cycle (the
// source stalls by deasserting the shared ce_i, the way the delay line
// counts the ENABLED cycles). The output streams with it: dst_vld_o is 1 on
// every enabled cycle from the moment the window is full on, a value which
// stays presented (valid) on the cycles with ce_i = 0, the hold of
// sksv_delay_variable. The leading enabled cycles after the release of the
// reset carry the PARTIAL window: the delay line presents zero while no push
// reached its read tap, so the sum adds the samples in without subtracting
// anything, and dst_vld_o marks the cycles whose sum holds the FULL window:
// the cycle the delay line presents its first pushed word (dly_vld) is the
// first one which subtracts the sample which leaves the window, and every
// enabled cycle from there on (a sticky flag, the delay line is valid on
// every enabled cycle once it became valid once). dst_int_o is the shifted
// sum of the window ending at the input sample of the same enabled cycle:
// one cycle of latency, the sum register and the average register are the
// same pipeline stage (both are computed from src_int_i of the cycle).
//
// Overflow: the sum of N signed INT_W samples needs
// INT_W + ceil(log2(N)) + 1 bits in the worst case (the signed range
// includes zero, the extra bit makes the bound strict). SUM_W derives from
// the DEEPEST window DELAY_LAST = DELAY_FIXED + 2^DELAY_VARIABLE_W - 1, the
// control can not push the sum out of the register, and the final block
// checks the bound over longint arithmetic (an int product of the check
// itself would overflow for INT_W = 32). dst_int_o truncates the shifted
// sum back to INT_W bits: with src_shift_i >= log2(N) the mean of a legal
// window always fits (the sum of N samples of |x| < 2^(INT_W-1) divided by N
// stays below 2^(INT_W-1)), a smaller shift is the user's scaled mean and
// may wrap, the same way any fixed-point division does.
//
// rst_i clears the sum, the full flag and the output registers; ce_i gates
// the sum, the average and the delay line (the delay line gates its write
// pointer with ce_i itself, so both halves count the same enabled cycles).

`default_nettype none

module sksv_math_moving_adverage
  import ram_pkg::*;
  import sksv_delay_variable_ipkg::*; #(
  parameter ram_style_e RAM_STYLE        = ram_pkg::AUTO,
  parameter int         INT_W            = 32,
  parameter int         DELAY_VARIABLE_W = 4,
  // the window length is DELAY_FIXED + ctrl_delay_variable_i enabled cycles,
  // the newest of them the sample of the edge itself (the header); the
  // default is one above the smallest legal DELAY_FIXED of the ram geometry
  // of the delay line, because the delay line runs with the minus one
  parameter int         DELAY_FIXED      = sksv_delay_variable_ipkg::delay_fixed_recommend(DELAY_VARIABLE_W + 4, INT_W) + 1,
  // width of the division shift (values >= INT_W are the >>> saturation, the
  // header)
  parameter int         SHIFT_W          = $clog2(INT_W) + 1
) (
  input  wire logic clk_i,
  input  wire logic rst_i,
  input  wire logic ce_i, // clock enable

  input  wire logic [DELAY_VARIABLE_W-1:0] ctrl_delay_variable_i, // the window control of the delay line (stable, configuration, the header)
  input  wire logic [SHIFT_W-1:0]          src_shift_i,           // the sum divides by 2^src_shift_i
  input  wire logic signed [INT_W-1:0]     src_int_i,             // one sample per enabled cycle (no src_vld, the header)

  output logic                             dst_vld_o,              // 1 on the enabled cycles with a full window (the header)
  output logic signed [INT_W-1:0]          dst_int_o               // the window sum >>> src_shift_i
);

  // -------------------------------------------------------------------------
  // the geometry (the header; the delay line of the DELAY_FIXED - 1 checks
  // its own bounds, DELAY_FIXED - 1 >= the ram latency and the circular
  // buffer headroom)
  // -------------------------------------------------------------------------
  localparam int DELAY_LAST = DELAY_FIXED + (1 << DELAY_VARIABLE_W) - 1; // the deepest window (ctrl all ones)
  localparam int SUM_W      = INT_W + $clog2(DELAY_LAST + 1) + 1;        // the running sum width (the header)

  // -------------------------------------------------------------------------
  // the window: the delay line holding the last pushes, the read tap
  // presenting the sample which leaves the window of the control; the minus
  // one of the DELAY_FIXED is the consumer edge of the tap (the header)
  // -------------------------------------------------------------------------
  logic                  dly_vld;
  logic [INT_W-1:0]      dly_data; // the raw word, $signed() where it is used

  sksv_delay_variable #(
    .RAM_STYLE               (RAM_STYLE),
    .DATA_W                  (INT_W),
    .DELAY_VARIABLE_W        (DELAY_VARIABLE_W),
    .DELAY_FIXED             (DELAY_FIXED - 1) // the sum register clocks the leaving word in one edge after it leaves (the header)
  ) i_delay (
    .clk_i                   (clk_i),
    .rst_i                   (rst_i),
    .ce_i                    (ce_i),
    .ctrl_delay_variable_i   (ctrl_delay_variable_i),
    .src_data_i              (src_int_i),
    .dst_vld_o               (dly_vld),
    .dst_data_o              (dly_data) // zero without a valid word (the delay line's convention)
  );

  // -------------------------------------------------------------------------
  // the running sum (the header): + the sample of the cycle, - the sample
  // which leaves the window; the widening of both operands keeps every
  // intermediate inside SUM_W bits (the final check below)
  // -------------------------------------------------------------------------
  logic signed [SUM_W-1:0] sum_q;
  logic                    full_q; // sticky: the drain tap has drained its first pushed word

  // the sign extension into the sum width (a widening context of a signed
  // operand, so a plain assignment extends)
  logic signed [SUM_W-1:0] src_ext;
  logic signed [SUM_W-1:0] dly_ext;
  assign src_ext = src_int_i;
  assign dly_ext = $signed(dly_data);

  logic signed [SUM_W-1:0] sum_next;
  assign sum_next = sum_q + src_ext - dly_ext; // dly_ext is zero while the window is not full (the delay line presents zero, the header)

  always_ff @(posedge clk_i) begin
    if (rst_i) begin
      sum_q  <= '0;
      full_q <= 1'b0;
    end else if (ce_i) begin
      sum_q <= sum_next;
      if (dly_vld) full_q <= 1'b1; // the first drained sample: from this window on every enabled cycle holds the full N samples (the header; the delay line is valid on every enabled cycle once it became valid once)
    end
  end

  // -------------------------------------------------------------------------
  // the average: the division by 2^src_shift_i is the arithmetic shift right
  // of the NEW sum (sum_next already holds the sample of the cycle, so
  // dst_int_o and dst_vld_o are the same pipeline stage as the sum register,
  // one cycle after the input sample of the window's last entry, the header)
  // -------------------------------------------------------------------------
  logic signed [SUM_W-1:0] avg_next;
  assign avg_next = sum_next >>> src_shift_i; // signed operand: the arithmetic shift, a floor to minus infinity (the header)

  always_ff @(posedge clk_i) begin
    if (rst_i) begin
      dst_vld_o <= 1'b0;
      dst_int_o <= '0;
    end else if (ce_i) begin
      dst_vld_o <= full_q | dly_vld; // dly_vld of THIS cycle already completes the first full window (the header)
      dst_int_o <= INT_W'(avg_next); // the truncation of the scaled mean (the header)
    end
  end

  // -------------------------------------------------------------------------
  // elaboration checks (a final block, the convention of the library)
  // -------------------------------------------------------------------------
  final begin
    if (INT_W < 2)
      $fatal(1, "sksv_math_moving_adverage: INT_W = %0d below 2, the signed sample needs a sign bit and a value bit", INT_W);
    // the delay line of the DELAY_FIXED - 1 needs a DELAY_FIXED of 2 at
    // least (its own final check reports the ram latency bound on the
    // DELAY_FIXED - 1)
    if (DELAY_FIXED < 2)
      $fatal(1, "sksv_math_moving_adverage: DELAY_FIXED = %0d below 2, the delay line runs with DELAY_FIXED - 1 and needs at least 1 (the default is the ram latency + 1)", DELAY_FIXED);
    // the worst-case sum |sum| <= DELAY_LAST * 2^(INT_W-1) strictly inside
    // the signed SUM_W range [-2^(SUM_W-1), 2^(SUM_W-1)-1]; longint
    // arithmetic, an int product of the check itself would overflow at
    // INT_W = 32 (the header)
    if (longint'(DELAY_LAST) * (longint'(1) << (INT_W - 1)) >= (longint'(1) << (SUM_W - 1)))
      $fatal(1, "sksv_math_moving_adverage: the worst-case window sum (%0d samples of INT_W = %0d) does not fit the running-sum register of SUM_W = %0d signed bits", DELAY_LAST, INT_W, SUM_W);
  end

endmodule

`default_nettype wire
