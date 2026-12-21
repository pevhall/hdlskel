// sksv_math_shift_serial.sv
// Barrel shift LEFT done SERIALLY: the module caches the number and the
// shift amount of an accepted operation and then shifts the number up by ONE
// bit per enabled cycle, src_shift_i times in total, before it presents the
// result. A barrel shifter pays log2(INT_W) multiplexer stages in one shot;
// this module pays one shift-by-one (a wiring shift) and SHIFT cycles, so a
// shift of s costs s enabled cycles of latency and no shift logic at all.
// The operation truncates: the shift register is INT_W bits wide, the bits
// the shifts push out at the top are gone, exactly like the result of a
// one-shot left barrel shift of the same width.
//
// The handshake (the general purpose modules of the library have no ready
// input at the output side):
//   * src_rdy_o = 1 while the module is idle; a src_vld_i & src_rdy_o &
//     ce_i cycle ACCEPTS the operation and the module goes busy, src_rdy_o
//     low, until the result is registered;
//   * dst_vld_o is a ONE CYCLE pulse on the result (it is held across
//     cycles with ce_i = 0, so a downstream in the ce domain sees exactly
//     one enabled valid cycle). There is no dst_rdy_i: the result is lost
//     if the consumer is not listening, and a new operation can not be
//     accepted before the pulse cycle is over anyway (the module is still
//     busy while the pulse burns).
//
// The shift counter follows the counter idiom of agent.md: it counts DOWN
// and the msb is the flag, no comparison with a value anywhere. The accept
// loads cnt = src_shift_i - 1:
//   * cnt negative (the msb 1) with it, i.e. src_shift_i = 0: nothing is
//     pending, the number passes through and dst_vld_o pulses right away;
//   * cnt non-negative: busy; every enabled cycle shifts once and
//     decrements, and the shift whose NEXT count is negative is the last
//     one (the crossing of zero is the plain two's-complement underflow).
// The counter does not run past the expiry: the busy flag leaves with the
// negative count, so the wrap of a free count down back to a non-negative
// one (the trap of the idiom) never happens.
//
// src_shift_i is SIGNED, SHIFT_W bits: the legal range is the non-negative
// 0 .. 2^(SHIFT_W-1) - 1 and the final block checks that this reaches at
// least INT_W - 1, the largest meaningful shift of an INT_W wide register
// (beyond it the register is zero anyway). The default SHIFT_W =
// $clog2(INT_W) + 1 gives exactly that bound. A negative shift value is
// nonsense and treated as the zero shift (the loaded cnt is negative, the
// pass-through branch); the module does not report it.
//
// rst_i drops a running operation (busy, the registers and dst_vld_o); ce_i
// gates everything, the accept, the shifts and the dst_vld_o pulse, so a
// stalled ce_i stalls the shifter mid-operation and the result comes out
// intact when it resumes.

`default_nettype none

module sksv_math_shift_serial #(
  parameter int INT_W   = 32,
  // signed shift-count width: the msb is the sign, the value range is
  // 0 .. 2^(SHIFT_W-1) - 1 (the header; the final check)
  parameter int SHIFT_W = $clog2(INT_W) + 1
) (
  input  wire logic clk_i,
  input  wire logic rst_i,
  input  wire logic ce_i, // clock enable

  output logic                           src_rdy_o,   // 1 while idle (the header)
  input  wire logic                      src_vld_i,
  input  wire logic signed [SHIFT_W-1:0] src_shift_i, // the shift count, non-negative (the header)
  input  wire logic signed [INT_W-1:0]   src_int_i,

  output logic                           dst_vld_o,   // one enabled cycle pulse with the result (the header)
  output logic signed [INT_W-1:0]        dst_int_o    // src_int_i << src_shift_i, truncated to INT_W
);

  localparam int CNT_MSB = SHIFT_W - 1; // the sign bit of the shift count

  logic busy;
  assign src_rdy_o = ~busy;

  logic signed [INT_W-1:0]   num_q;    // the shift register
  logic        [SHIFT_W-1:0] cnt_q;    // the shift counter, signed, counts DOWN (the header)

  // the msb tests of the two counts (the idiom of agent.md, no comparison
  // with zero anywhere): a negative loaded count means "shift 0, nothing
  // pending", a negative NEXT count means "this shift is the last one"
  logic [SHIFT_W-1:0] cnt_init;
  logic [SHIFT_W-1:0] cnt_next;
  assign cnt_init = src_shift_i - SHIFT_W'(1); // on the accept
  assign cnt_next = cnt_q     - SHIFT_W'(1);   // on every shift
  wire done_init = cnt_init[CNT_MSB]; // the shift == 0 case (a negative loaded count)
  wire done      = cnt_next[CNT_MSB]; // the underflow: this shift completes the operation

  wire accept = src_vld_i & src_rdy_o & ce_i;

  always_ff @(posedge clk_i) begin
    if (rst_i) begin
      busy      <= 1'b0;
      cnt_q     <= '0;
      num_q     <= '0;
      dst_vld_o <= 1'b0;
      dst_int_o <= '0;
    end else begin
      // the dst_vld_o clear is gated by ce_i too: the pulse of a result
      // survives the cycles the run stalls with ce_i = 0 and the consumer
      // in the ce domain still sees it (the header)
      if (ce_i) dst_vld_o <= 1'b0;

      if (busy & ce_i) begin
        num_q <= num_q << 1; // the shift up by one, the top bit falls off (the header)
        cnt_q <= cnt_next;   // the count down THROUGH the zero (the plain overflow to the negative, the idiom)
        if (done) begin
          busy      <= 1'b0;         // the counter stands still with the operation (the idiom's freeze rule)
          dst_int_o <= num_q << 1;   // the result of the last shift
          dst_vld_o <= 1'b1;         // the pulse of the result
        end
      end else if (accept) begin
        num_q <= src_int_i;
        cnt_q <= cnt_init;
        // the src_shift_i = 0 case completes on the accept: the number
        // itself IS the result; a non-negative cnt_init enters the shift
        // loop with src_shift_i >= 1 shifts pending
        dst_int_o <= src_int_i;
        busy      <= ~done_init;
        dst_vld_o <=  done_init;
      end
    end
  end

  // -------------------------------------------------------------------------
  // elaboration checks (a final block, the convention of the library)
  // -------------------------------------------------------------------------
  final begin
    if (INT_W < 1)
      $fatal(1, "sksv_math_shift_serial: INT_W = %0d below 1", INT_W);
    // the signed shift count must reach INT_W - 1, the largest meaningful
    // shift of the register (the header)
    if ((2 ** (SHIFT_W - 1)) - 1 < INT_W - 1)
      $fatal(1, "sksv_math_shift_serial: SHIFT_W = %0d signed reaches only %0d shifts, below the INT_W - 1 = %0d of the number (the default is $clog2(INT_W) + 1)", SHIFT_W, (2 ** (SHIFT_W - 1)) - 1, INT_W - 1);
  end

endmodule

`default_nettype wire
