// sksv_delay_variable.sv
// Circular buffer delay line on top of sksv_ram_2port_simple: the word the
// push of an enabled cycle (ce_i = 1) writes at the posedge t leaves the
// module with dst_vld_o = 1 at the cycle t + DELAY, with
//   DELAY = DELAY_FIXED + ctrl_delay_variable_i
// so ctrl_delay_variable_i selects one delay among the
//   DELAY_FIXED .. DELAY_FIXED + 2^DELAY_VARIABLE_W - 1
// (the reference tb_delay_variable checks the law on the three resolutions
// of the ram, AUTO, DISTRIBUTED-free ULTRA and an explicit DELAY_FIXED).
//
// The geometry (the functions of sksv_ram_2port_simple_ipkg, which the ram
// of the module itself calls, so the module and the ram agree by
// construction):
//   * LATENCY is the read latency the AUTO selection of the ram picks for
//     the geometry (the function behind the RD_LATENCY of the ram);
//   * the read of the posedge p presents its result LATENCY - 1 cycles
//     later (the convention of sksv_ram_2port_simple, reference
//     tb_ram_2port_simple);
//   * the read address of the cycle p is wr_pntr - rd_dist with
//         rd_dist = DELAY_FIXED + ctrl_delay_variable_i - LATENCY + 1
//     The write pointer advances one cell per push, so the read which
//     reaches the cell of the push of the posedge t runs LATENCY - 1 cycles
//     after that push minus... at the posedge t + rd_dist, and its result
//     presents itself rd_dist + LATENCY - 1 = DELAY_FIXED + ctrl cycles
//     after the push: the read pipeline of the ram cancels in rd_dist, the
//     delay of the module is the fixed part plus the control.
//
// Two bounds follow, both verified in the final block below:
//   * rd_dist >= 1, i.e. DELAY_FIXED >= LATENCY: the read of the pushed
//     cell has to run strictly after the write posedge of the push (the
//     read_first of the xpm reads the OLD content on a read of the same
//     posedge as the write, a rd_dist of 0 would present the word of one
//     lap of the buffer ago); the recommendation of delay_fixed_recommend
//     is the smallest legal value, LATENCY;
//   * rd_dist <= DEPTH - 1 on the whole control range: the read never
//     wraps onto the cell the write of the same cycle occupies.
//
// The control: ctrl_delay_variable_i is the address generator of the read,
// a stable cycle level (the read port runs every cycle, see below). With a
// control stable over the delay window of a word the delay of the word is
// DELAY_FIXED + ctrl of the cycle of its push; when the control moves, the
// delay of a word is the one of the cycle which reads it out of the
// buffer.
//
// The geometry of the circular buffer: the ram holds the DELAY_LAST =
// DELAY_FIXED + 2^DELAY_VARIABLE_W - 1 last pushes, the address width
// ADDR_W = DELAY_VARIABLE_W + 4 gives the depth 16 * 2^DELAY_VARIABLE_W,
// one lap above the DELAY_LAST for every legal geometry.
//
// dst_vld_o marks the cycles which present a PUSHED word, dst_data_o is
// zero in the cycles without a valid word. The valid of the ram is not
// enough: the read port runs every cycle from the release of the reset on
// and the first reads reach cells no push wrote yet. The module counts the
// pushes of the run with the counter wr_cnt which counts DOWN from the
// zero, one decrement per push into the negative counts (the count down
// THROUGH the zero with the msb as the flag, the idiom of agent.md, the
// same as the hold counter of the option below), and a read of the posedge
// p sees a pushed word exactly when the pushes reach the read distance of
// that cycle, the NEGATIVE msb test: the msb of the sum rd_dist - 1 with
// wr_cnt is 1 exactly when the pushes reach rd_dist, no magnitude
// comparison (wr_cnt counts the pushes STRICTLY below p, the read_first of
// the xpm does not count the push of the same posedge); the test runs
// LATENCY cycles behind, as the pipeline of the ram, and drives dst_vld_o.
// The count stands still once its sum with the constant RD_DIST_LAST (the
// deepest read distance) turns negative: from that many pushes on the test
// is true for every control and the counter has nothing left to count, the
// stand still which keeps the negative count from the wrap over the most
// negative count back to a non-negative one (a free count down would
// silently drop the guard).
//
// ce_i gates the data path and follows the convention of sksv_delay_fixed:
// the write pointer, the push counter and the write of the ram (the ena of
// the xpm) follow ce_i = 1 only, so the delay counts the ENABLED cycles.
// The read port runs every cycle (its enb ties to 1): between two enabled
// pushes the pointer stands still and the module presents the same word of
// the head of the read pipeline, valid, on every cycle.
//
// The reset clears the valid pipeline and the counters: the first cycles of
// the run after the release present dst_vld_o = 0 (the reads of the cells
// no push wrote yet), the first valid output is the word of the first push
// delayed by DELAY_FIXED + ctrl of its cycle.
//
// The option USE_RD_DATA_RST_LAT (the parameter, the default 0 lets the
// rd_data_rst_i of the ram follow rst_i alone, the behavior of the plain
// reset above): with the option the module holds a counter loaded with
// LATENCY - 1 while rst_i = 1, counting it down on every cycle after the
// release. The count runs THROUGH the zero into the negative counts (the
// plain overflow of a binary count below zero), the msb of the counter is
// the EXPIRY flag of the hold: the hold is active while the msb is 0, the
// non-negative counts LATENCY - 1 .. 0 are the LATENCY cycles of the hold,
// no comparison with zero anywhere. The counter stands still from the
// expiry on (a free count down would wrap over the most negative count
// back to a non-negative one and would start the hold again), the next
// reset loads it. The hold extends the rd_data_rst_i of the ram with it:
// the ram keeps its read data at zero while the counter runs and the reads
// of the held cycles never enter the pipeline of the ram; the valid of a
// read of a held cycle is blocked with it (the data of the ram is zero WITH
// the rd_data_rst_i but the read of such a cycle would still mark a word
// valid once the push counter of the module reaches the read distance). The
// counter counts the cycles, ce_i does not gate it (the read port of the
// ram runs every cycle too). With the option the module presents dst_data_o
// zero and dst_vld_o = 0 on the LATENCY cycles after the release of rst_i
// and on every cycle of a reset of the run.

`default_nettype none

package sksv_delay_variable_ipkg;

  import sksv_basic_pkg::*;
  import ram_pkg::*;
  import sksv_ram_2port_simple_ipkg::*;

  // The DELAY_FIXED value which recommends itself for the geometry of the
  // ram of a delay line of ADDR_W address bits and DATA_W data words (the
  // same arguments the ram of the module receives): the read latency which
  // the AUTO selection of the ram picks for the geometry (the latency_auto
  // function behind the RD_LATENCY of sksv_ram_2port_simple). LATENCY is
  // the SMALLEST legal DELAY_FIXED: the ram presents the result of a read
  // LATENCY - 1 cycles after the read posedge and the read of the pushed
  // cell runs at least one cycle after the push posedge, so the shortest
  // reachable delay is the latency itself (see the header of the module).
  function automatic int delay_fixed_recommend(
    input int ADDR_W,
    input int DATA_W
  );
    return latency_auto(ADDR_W, ram_style_auto(ADDR_W, DATA_W, ADDR_W, DATA_W, ram_pkg::AUTO), sksv_ram_2port_simple_ipkg::LATENCY_AUTO);
  endfunction

endpackage

`default_nettype wire
`default_nettype none

module sksv_delay_variable
  import sksv_basic_pkg::*;
  import ram_pkg::*;
  import sksv_ram_2port_simple_ipkg::*;
  import sksv_delay_variable_ipkg::*; #(
  parameter ram_style_e RAM_STYLE        = ram_pkg::AUTO,
  parameter int         DATA_W           = 32,
  parameter int         DELAY_VARIABLE_W = 4,
  // the smallest legal value for the geometry of the ram (the recommendation
  // delay_fixed_recommend, the header: the read latency of the ram)
  parameter int         DELAY_FIXED      = sksv_delay_variable_ipkg::delay_fixed_recommend(DELAY_VARIABLE_W + 4, DATA_W),
  // the option of the reset hold (the header): the counter counting down
  // LATENCY after the release keeps the rd_data_rst_i of the ram asserted
  // and blocks the valid with it, zero data and dst_vld_o = 0 on the cycles
  // of the hold
  parameter bit         USE_RD_DATA_RST_LAT = 0
) (
  input  wire logic clk_i,
  input  wire logic rst_i,
  input  wire logic ce_i, // clock enable

  input  wire logic [DELAY_VARIABLE_W-1:0] ctrl_delay_variable_i,
  input  wire logic [DATA_W-1:0]           src_data_i,

  output logic                             dst_vld_o,
  output logic [DATA_W-1:0]                dst_data_o
);

  // -------------------------------------------------------------------------
  // the geometry of the circular buffer (the header)
  // -------------------------------------------------------------------------
  localparam int ADDR_W       = DELAY_VARIABLE_W + 4;             // the address width
  localparam int DEPTH        = 1 << ADDR_W;                      // the depth
  localparam int LATENCY      = latency_auto(ADDR_W, ram_style_auto(ADDR_W, DATA_W, ADDR_W, DATA_W, RAM_STYLE), sksv_ram_2port_simple_ipkg::LATENCY_AUTO);
  localparam int DELAY_LAST   = DELAY_FIXED + (1 << DELAY_VARIABLE_W) - 1; // the longest delay (ctrl all ones)
  localparam int RD_DIST_LAST = DELAY_LAST - LATENCY + 1;         // the deepest read distance (ctrl all ones)

  // the width of the signed push counter and its sums: the most negative
  // count is -(RD_DIST_LAST + 1) and the headroom check below keeps
  // RD_DIST_LAST + 1 <= DEPTH = 2^ADDR_W, so ADDR_W + 1 bits hold the
  // signed range [-DEPTH, DEPTH - 1] which covers every count and every
  // guard sum of the module
  localparam int CNT_W        = (RD_DIST_LAST >= DEPTH) ? ADDR_W + 2 : ADDR_W + 1;

  // -------------------------------------------------------------------------
  // the reset hold of the data path (the option USE_RD_DATA_RST_LAT, the
  // header: the counter loaded with LATENCY - 1 counting down THROUGH the
  // zero, the msb the expiry flag of the hold, no comparison with zero;
  // the rd_data_rst_i of the ram holds with it, the reads of the held
  // cycles never reach the output pipeline)
  // -------------------------------------------------------------------------
  wire rd_data_rst;
  if (USE_RD_DATA_RST_LAT) begin : g_rst_hold
    // the width of the signed count: the msb the sign, the other bits carry
    // the value LATENCY - 1 ($clog2(LATENCY) bits for the count itself)
    localparam int RCNT_W = $clog2(LATENCY) + 1;
    logic [RCNT_W-1:0] rst_cnt;
    always_ff @(posedge clk_i) begin
      if (rst_i)                   rst_cnt <= RCNT_W'(LATENCY - 1); // the signed LATENCY - 1, the msb 0
      else if (!rst_cnt[RCNT_W-1]) rst_cnt <= rst_cnt - RCNT_W'(1); // count down while non-negative; the count of 0 runs over the plain binary overflow to the -1 (the msb 1), the expiry; the stand still from there on (the header: a free count down would wrap back to a non-negative count and would restart the hold)
    end
    assign rd_data_rst = rst_i | ~rst_cnt[RCNT_W-1]; // the hold while the count is non-negative, the msb the expiry flag
  end else begin : g_rst_hold_off
    assign rd_data_rst = rst_i;
  end

  // -------------------------------------------------------------------------
  // the write pointer and the push counter (both follow ce_i, the header).
  // the push counter counts DOWN from the zero, one decrement per push into
  // the negative counts, the msb of its sum with a constant the flag, no
  // comparison with a value anywhere (the idiom of agent.md, the same as
  // the hold counter of the option below)
  // -------------------------------------------------------------------------
  logic [ADDR_W-1:0] wr_pntr;
  logic [CNT_W-1:0]  wr_cnt;

  // the sum with the constant RD_DIST_LAST: its msb is 0 while the pushes
  // stay below RD_DIST_LAST + 1, from that many pushes on the valid test
  // below holds for EVERY control (the read distance never exceeds
  // RD_DIST_LAST, the elaboration check below) and the count has nothing
  // left to count; the count stands still with the negative sum, the wrap
  // over the most negative count back to a non-negative one would silently
  // drop the valid guard of a long run (the header)
  wire [CNT_W-1:0] cnt_last_sum;
  assign cnt_last_sum = wr_cnt + CNT_W'(RD_DIST_LAST);

  always_ff @(posedge clk_i) begin
    if (rst_i) begin
      wr_pntr <= ADDR_W'(DELAY_LAST + 1); // the offset which keeps the first
                                          // reads below the first pushes
      wr_cnt  <= '0;
    end else begin
      if (ce_i) begin
        wr_pntr <= wr_pntr + ADDR_W'(1);
        if (!cnt_last_sum[CNT_W-1]) wr_cnt <= wr_cnt - CNT_W'(1); // the count down THROUGH the zero (the plain overflow below it), standing still on the negative sum (the header)
      end
    end
  end

  // -------------------------------------------------------------------------
  // the read address (the header: rd_dist = DELAY_FIXED + ctrl - LATENCY + 1,
  // the read which reaches the cell of the push of the posedge t runs the
  // rd_dist enabled cycles later, the result presents itself LATENCY - 1
  // cycles after that read)
  // -------------------------------------------------------------------------
  wire [ADDR_W-1:0] rd_dist;
  assign rd_dist = ADDR_W'(DELAY_FIXED - LATENCY + 1) + ADDR_W'(ctrl_delay_variable_i);
  wire [ADDR_W-1:0] rd_addr;
  assign rd_addr = wr_pntr - rd_dist; // the wrap of the circular buffer, the headroom of the final check below

  // -------------------------------------------------------------------------
  // the valid of the output (the header: the read of the posedge p sees a
  // pushed cell exactly when the pushes strictly below p reach rd_dist of
  // that cycle; wr_cnt is the number of pushes NEGATED, so the test is the
  // sign of the sum wr_cnt + rd_dist - 1, negative exactly when the pushes
  // pass rd_dist - 1, the msb the flag of the count down idiom (agent.md);
  // the pipeline of the ram presents the result LATENCY - 1 cycles later,
  // the test runs behind with it)
  // -------------------------------------------------------------------------
  wire [CNT_W-1:0] vld_sum;
  assign vld_sum = wr_cnt + (CNT_W'(rd_dist) - CNT_W'(1)); // the signed range [-DEPTH, DEPTH - 1] covers it (the CNT_W comment)

  logic vld_read;
  assign vld_read = !rd_data_rst && vld_sum[CNT_W-1]; // the msb the sign of the sum: the negative sum the pushed word (the header); the read of a cycle the ram holds in reset never reaches the output (the option USE_RD_DATA_RST_LAT, the header)

  logic [LATENCY-1:0] vld_q;
  if (LATENCY == 1) begin : g_vld_l1
    always_ff @(posedge clk_i) begin
      if (rst_i) vld_q <= '0;
      else       vld_q[0] <= vld_read;
    end
  end else begin : g_vld_lgt1
    always_ff @(posedge clk_i) begin
      if (rst_i) vld_q <= '0;
      else       vld_q <= {vld_q[LATENCY-2:0], vld_read};
    end
  end

  // -------------------------------------------------------------------------
  // the ram (the read port runs every cycle, the write port with ce_i)
  // -------------------------------------------------------------------------
  logic [DATA_W-1:0] ram_data;

  sksv_ram_2port_simple #(
    .WR_ADDR_W      (ADDR_W),
    .WR_DATA_W      (DATA_W),
    .RD_ADDR_W      (ADDR_W),
    .RD_DATA_W      (DATA_W),
    .USE_RD_DATA_CE (0),
    .RD_LATENCY     (sksv_ram_2port_simple_ipkg::LATENCY_AUTO),
    .RAM_STYLE      (RAM_STYLE)
  ) i_ram (
    .wr_clk_i       (clk_i),
    .wr_en_i        (ce_i),
    .wr_addr_i      (wr_pntr),
    .wr_wren_i      ('1),
    .wr_data_i      (src_data_i),

    .rd_clk_i       (clk_i),
    .rd_en_i        (1'b1),
    .rd_addr_i      (rd_addr),
    .rd_data_rst_i  (rd_data_rst),
    .rd_data_ce_i   (1'b1),
    .rd_data_vld_o  (), // unused (the valid of the module is the count of the pushes, the header: the valid of the ram knows nothing about the CONTENTS of the memory)
    .rd_data_o      (ram_data)
  );

  // the output (the data zero without a valid word, the header)
  assign dst_vld_o  = vld_q[LATENCY-1];
  assign dst_data_o = dst_vld_o ? ram_data : '0;

  // -------------------------------------------------------------------------
  // elaboration checks (a final block, the convention of the library)
  // -------------------------------------------------------------------------
  final begin
    if (DELAY_FIXED < LATENCY)
      $fatal(1, "sksv_delay_variable: DELAY_FIXED = %0d below the read latency %0d of the ram of the geometry, the shortest reachable delay is the latency itself (a read of the cell of a push has to run after the push posedge, the read_first of the xpm)", DELAY_FIXED, LATENCY);
    if (RD_DIST_LAST > DEPTH - 1)
      $fatal(1, "sksv_delay_variable: the oldest read of the circular buffer (the read distance %0d, DELAY_FIXED = %0d with DELAY_VARIABLE_W = %0d) would reach the cell the write of the same cycle occupies (the depth %0d of the address width %0d)", RD_DIST_LAST, DELAY_FIXED, DELAY_VARIABLE_W, DEPTH, ADDR_W);
  end

endmodule

`default_nettype wire
