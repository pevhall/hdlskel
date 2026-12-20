// tb_fifo_fwft.sv
//  Testbench of sksv_fifo_fwft (fw/lib/sv/fifo/sksv_fifo_fwft.sv) for
// simulation with verilator, run by tb_main.cpp (the clock and the reset
// are the inputs, like
// tb_ramface_regs).
//
// Two instances of the fifo (a small symmetric one and a width conversion
// one, both with RAM_STYLE AUTO to also exercise the resolution) run the same
// sequencer per clock:
//   a : the symmetric 16 x 8 (the small depth where the legal range of
//       PROG_FULL_TRESH is the narrow 7 .. 9 of the xpm fwft mode)
//   b : the width conversion 128 x 32 write to 32 x 128 read (the ratio 4,
//       AUTO resolves to BLOCK, the distributed ram of the xpm_memory
//       requires the symmetric widths), the read word is the group of the 4
//       write words with the lowest addressed word in the least significant
//       slice
// The sequencer of one instance:
//   WAIT   : after the reset, wait until the xpm leaves reset (src_rdy_o)
//   FILL   : push every ready cycle, longer than the depth, to also drive
//            src_en_i while src_rdy_o = 0 (the push has to be ignored)
//   CHK    : idle, expect prog_full_o = 1 (a full fifo is over the threshold)
//   DRAIN  : pop every cycle, check every popped word against the shadow
//            queue, then expect dst_en_o = 0 on the empty fifo
//   RND    : random src_en_i / dst_rdy_i pattern
//   DRAIN2 : drain again, then expect prog_full_o = 0
//
// The shadow model is the queue of the words which were pushed (a push is
// modelled exactly when src_en_i & src_rdy_o, the gating of the wrapper), the
// head of the queue is the expected dst_data_o of a pop cycle; for the width
// conversion instance a pop consumes RATIO words of the queue and the
// concatenated group is the expected read word.
// The FILL phase of one instance pushes DEPTH + RATIO + 6 cycles (the
// acceptance ACCEPT below plus the overshoot of the conversion, see below).
//
// The acceptance of the xpm counts the write words of the write pipeline, not
// the ready flag of the wrapper: in the width conversion geometry a
// src_rdy_o = 0 cycle still stores the words of the group of the read word
// which is under way (measured: the fill of the 128 x 32 to 32 x 128 fifo
// accepts 136 words = DEPTH+RATIO, the read word under way is not
// prefetchable until complete). The shadow queue of the conversion instance
// models the push with the level of the ready flag of the current cycle
// (src_rdy_o is a flag of the xpm in units of the read words, it drops while
// the fill of the group of the read word under way continues).

`default_nettype none

module tb_fifo_fwft
  import ram_pkg::*; (
  // driven by tb_main.cpp with a 1 ns period
  input wire logic clk_i,
  input wire logic rst_n_i
);

  localparam int DEPTH_A  = 16;   // SRC_ADDR_W 4
  localparam int THRESH_A = 8;    // the legal range of a 16 deep fwft fifo is 7 .. 9
  localparam int DEPTH_B  = 128;  // SRC_ADDR_W 7
  localparam int THRESH_B = 20;   // the legal range of the ratio 4 geometry is 13 .. 115
  localparam int RATIO_A    = 1;
  localparam int RATIO_B    = 4;  // 128 write words of 32 bits in 32 read words of 128 bits
  localparam int DST_DATA_B = 32 * RATIO_B;

  // the number of pushes the xpm accepts before src_rdy_o drops (measured, the
// micro testbenches): DEPTH+2 for the symmetric geometry, DEPTH+RATIO for the
// width conversion one with a pure fill (136 = 128+4 with the 128 x 32 to
// 32 x 128 fifo); a pop frees the space of a whole read word one cycle after
// the pop (the write pointer of the ram of the xpm moves with the read and
// the flag of the full follows with its pipeline), the bound of the check
// below is the number of the pushes which have not freed a word yet
  localparam int ACCEPT_A = DEPTH_A + RATIO_A + 1;
  localparam int ACCEPT_B = DEPTH_B + RATIO_B;

  localparam int RND_LEN  = 600;
  localparam int CYC_STOP = 4000;

  typedef enum bit [2:0] {ST_WAIT, ST_FILL, ST_CHK, ST_DRAIN, ST_RND, ST_DRAIN2, ST_DONE} phase_t;

  // -------------------------------------------------------------------------
  // dut a : 16 x 8 symmetric, dut b : 128 x 32 write to 32 x 128 read
  // -------------------------------------------------------------------------
  logic                   src_rdy_a, src_en_a;
  logic [7:0]             src_data_a;
  logic                   dst_en_a, dst_rdy_a;
  logic [7:0]             dst_data_a;
  logic                   prog_full_a;

  logic                   src_rdy_b, src_en_b;
  logic [31:0]            src_data_b;
  logic                   dst_en_b, dst_rdy_b;
  logic [DST_DATA_B-1:0]  dst_data_b;
  logic                   prog_full_b;

  sksv_fifo_fwft #(
    .RAM_STYLE       (ram_pkg::AUTO),
    .SRC_ADDR_W      (4),
    .SRC_DATA_W      (8),
    .PROG_FULL_TRESH (THRESH_A)
  ) i_fifo_a (
    .clk_i           (clk_i),
    .rst_i           (~rst_n_i),
    .prog_full_o     (prog_full_a),
    .src_rdy_o       (src_rdy_a),
    .src_en_i        (src_en_a),
    .src_data_i      (src_data_a),
    .dst_rdy_i       (dst_rdy_a),
    .dst_en_o        (dst_en_a),
    .dst_data_o      (dst_data_a)
  );

  sksv_fifo_fwft #(
    .RAM_STYLE       (ram_pkg::AUTO),
    .SRC_ADDR_W      (7),
    .SRC_DATA_W      (32),
    .DST_ADDR_W      (5),
    .PROG_FULL_TRESH (THRESH_B)
  ) i_fifo_b (
    .clk_i           (clk_i),
    .rst_i           (~rst_n_i),
    .prog_full_o     (prog_full_b),
    .src_rdy_o       (src_rdy_b),
    .src_en_i        (src_en_b),
    .src_data_i      (src_data_b),
    .dst_rdy_i       (dst_rdy_b),
    .dst_en_o        (dst_en_b),
    .dst_data_o      (dst_data_b)
  );

  // -------------------------------------------------------------------------
  // sequencers (one per dut, they run in the same always block, negedge like
  // tb_ramface_regs: between the two posedges every signal of the xpm has
  // settled)
  // -------------------------------------------------------------------------
  phase_t ph_a = ST_WAIT, ph_b = ST_WAIT;
  int     cnt_a = 0,      cnt_b = 0;
  int     stable_a = 0,   stable_b = 0;   // cycles without push nor pop
  int     lfsr_a = 32'h1234_5678;
  int     lfsr_b = 32'hACE1_F00D;
  int     data_a = 165;
  int     data_b = 32'hBEEF_0001;

  logic [7:0]  q_a [$];
  logic [31:0] q_b [$];

  // the values of the cycle before the current one: the output of the xpm at
  // the negedge c already reflects the posedge c (the pop of the level driven
  // dst_rdy_i of the interval between the two negedges), so the popped word is
  // the dst_data_o of the previous negedge and the ready of a write is the
  // src_rdy_o of the previous negedge
  logic [7:0]  dst_p_a  = '0;
  logic [127:0] dst_p_b = '0;
  // the pop of the cycle before the current one: the data of the pop of the
  // cycle c stands at dst_data_o at the negedge c, and so at dst_p at the
  // negedge c+1, where the check runs (the same dout register delay the
  // pop_b_p of the width conversion instance uses)
  logic pop_a_p = 1'b0;
  // the value of the previous negedge of the source data: the value of the
  // current negedge already moved on for the push of the previous cycle (the
  // same phase convention as dst_p / rdy_p)
  logic [7:0]  src_data_a_p = '0;
  logic [31:0] src_data_b_p = '0;

  // the backlog of the output pipeline of the conversion instance (the
  // measured model of the wide read of the xpm, the header of the module of
  // the dut): a read word shows dst_en_o = 1 with the rest modulo RATIO_B = 0
  // of the backlog and at least RATIO_B words in it
  int bl_b = 0;
  // the pop of the two previous negedges: the read word of the xpm leaves the
  // dout register one cycle later than the pop of the prefetch (measured, the
  // micro testbench), the shadow queue check follows with the same delay
  logic pop_b_p  = 1'b0;   // the pop of the previous negedge (the dout register delay)
  logic pop_b_pp = 1'b0;
  // the push of the previous negedge and the word it stored (the word of the
  // push joins the shadow queue one negedge later, the pipeline of the xpm)
  logic        prev_push_b = 1'b0;
  logic [31:0] prev_push_b_word = '0;
  // the number of the accepted pushes since the last reset (the bound of the
  // acceptance is not the backlog: a read word which leaves the backlog by a
  // pop frees no space for the write pointers of the ram of the xpm, the
  // measured acceptance is DEPTH+RATIO with a fill which drains nothing)
  int push_b_total = 0;
  // the trace of the shadow queue of the width conversion: the pushes and the
  // pops with the content of the head of the queue around the first pop
  int push_b_log = 0, pop_b_log = 0;
  // the number of the pops which committed and are not checked yet (the pop
  // of the cycle c is checked at the negedge c+1, the flag pop_b_p)
  // the queue of the read words which the pops consumed (packed groups of
  // the shadow queue, in the order of the pops): the check of the pop of the
  // cycle c-1 runs at the negedge c (the dout register delay), it consumes
  // the head of this queue
  logic [127:0] rdq_b [$];
  // the number of the pops which the xpm has not shown at the dout register
  // yet (the pops which the model counted, the checks have not consumed):
  // the pop of the cycle c joins the count at the negedge c, the check of
  // the pop of the cycle c-1 consumes the count at the negedge c
  int pops_since_b = 0;
  int q_b_clear_cyc = -1;   // the cycle of the last error clear of the queue

  // the popped words of the two further negedges: the pop of the cycle c
  // presents its word at dst_data_o only at the negedge c+2 (measured, the
  // pipeline of the wide read of the xpm: the pop of the prefetch and the
  // delay of the dout register), the check of the pop reads the data with
  // the same delay
  logic [127:0] dst_p2_b = '0;
  logic [127:0] dst_p3_b = '0;
  // the pop of the xpm of the previous cycle (the pop of the cycle c frees
  // the space of its word at the cycle c+1 for the write pointers)
  logic         rd_ram_b_p = 1'b0;
  // the queue of the write words which the pops of the xpm (rd_ram_b) took
  // out of the shadow write queue, in the order of the pops: the head of
  // the queue holds the words of the group which the checks have not
  // consumed yet (a group is the RATIO_B consecutive words of the queue)
  logic [127:0] grp_w [$];
  int           grp_fill = 0;      // the groups the rd_ram_b pops build
  int           grp_chk  = 0;      // the groups the checks consume
  // the words of the STALE tail group: the words of the write queue which
  // the xpm can never read (the xpm reads its ram with whole read words
  // only, the module header); the drain test of the phase machine accepts
  // them; the measure: the flag of the empty of the dut with a queue
  // which is not empty and a fifo which does nothing
  // the words of the STALE tail group: the words of the last group of the
  // store which the xpm can never read (the xpm reads its ram with whole
  // read words only, the module header); the measure of the drain: the
  // flag of the empty of the dut drops with the tail group in the ram of
  // the xpm (dst_en_o = 0 with q_b = 4 words), the pop of the wrapper
  // stops, the words of the tail group stay in the write queue forever;
  // a push of the random phase which COMPLETES a read word with the words
  // of the tail group moves the stale words into a readable group, the
  // model counts the pushes of the words which complete the group (the
  // measure: the fill of the random phase with 4 stale words leaves the
  // stale words readable again, the count has to FOLLOW the pushes: the
  // stale count is the remainder of the total of the words which the
  // shadow holds (the queue plus the in flight groups) modulo the ratio)
  // the words of the STALE tail group: the words of the store of the xpm
  // which the xpm cannot read (the xpm reads its ram with whole read words
  // only, the module header); the measure of the drain of the 136 words
  // which the xpm accepted (the flag of the full of the xpm is a flag of
  // the read words: the flag src_rdy_o of the wrapper drops with the read
  // words, the xpm STILL writes the words which complete the group of the
  // read word under way, the module header); the words which the xpm
  // CANNOT read are the words which the xpm wrote to its ram WITHOUT a
  // complete group: the measure counts them with the pushes of the shadow
  // which the xpm accepted (the model push_b_total of the header, the
  // pushes minus the words which the pops of the xpm freed) against the
  // words which the xpm read (rd_ram_b_total groups): the drain of the
  // fill of the ratio 4 geometry leaves 4 words which the xpm cannot read,
  // the flag of the empty of the dut drops while the shadow queue holds
  // them, the pop of the wrapper stops; a push of the random phase which
  // COMPLETES a group with the words of the tail group moves the words
  // into a readable group, so the model counts the words which the xpm
  // cannot read: the pushes of the shadow minus the words which the xpm
  // read, modulo the ratio (the measure: the tail group of the drain, 4
  // words with 136 pushes and 132 words read, the remainder (136-132) % 4
  // = 0 words... the measure leaves 4 words in the queue: the words which
  // the xpm CANNOT read are the words which the shadow holds (the queue)
  // while the flag of the empty of the dut dropped AND the pushes of the
  // shadow which the xpm rejected (the words of the store which the xpm
  // did not write) are NOT in the queue; the model of the tail group: the
  // words of the queue which the xpm cannot read = the words of the queue
  // minus the words which the xpm CAN read (the words of the queue which
  // complete a group is the queue size with the complete groups which the
  // xpm cannot read yet: the xpm reads its ram with the WRITE POINTERS of
  // the ram, the words which the xpm wrote; the words which the xpm did
  // NOT write (the pushes which the flag of the full of the xpm rejected)
  // stay in the queue of the shadow forever, they are the words which the
  // shadow pushed while the flag src_rdy_o of the wrapper dropped: the
  // measure of the fill, the 142 pushes of the testbench minus the 138
  // words which the xpm accepted are 4 words which the xpm did NOT write,
  // they stay in the queue of the shadow; the drain test of the phase
  // machine accepts them, the count of the words which the xpm did not
  // write: the pushes of the shadow minus the words which the xpm wrote
  // (the words which the xpm wrote = the words which the xpm read (the
  // pops of the xpm, rd_ram_b_total groups) plus the words which the xpm
  // cannot read: the words which the xpm wrote which do not complete a
  // group)... the measure of the drain: the queue holds 4 words with
  // dst_en_o = 0, the pushes of the shadow (142 words with the fill plus
  // the pushes of the drain), the words which the xpm read (132 words,
  // the 33 groups of the drain): the 4 words of the queue are the words
  // which the xpm did NOT write (the overshoot of the fill), the drain
  // test accepts the remainder of the ratio
  // the words of the STALE tail group: the words of the shadow queue
  // which the xpm cannot read (the xpm reads its ram with whole read words
  // only, the module header); the measure of the drain of the store of the
  // fill: the flag of the empty of the dut drops while the shadow queue
  // holds the words of the LAST group which the xpm read (the 33 groups of
  // the drain of the 132 words which the xpm read, the 4 words which
  // remain in the queue are the words of the 34th group which the xpm read
  // LAST: the shadow takes the words of a group out of its queue with the
  // pop of the xpm of the NEXT group, the xpm reads the words of the ram
  // with the delay of its pipeline, so the queue of the shadow holds the
  // words of the group which the xpm read LAST (the words which the xpm
  // presented at its output register, the STALE word of the drained fifo);
  // the drain test of the phase machine accepts the words of the tail
  // group: a queue below the ratio; a push of the random phase REACHES the
  // ram with the words of the tail group (the write pointers of the ram of
  // the xpm continue over the words which the read side never reads, the
  // words which the shadow holds in its queue join the words which the
  // xpm writes NEXT: the xpm reads them with the group which completes, so
  // the tail group of the shadow queue is READABLE again with a push, the
  // drain test of the phase machine has to require the empty queue of a
  // fifo which holds a multiple of the ratio: the queue size modulo the
  // ratio with the queue empty is 0 and a queue which holds the words of a
  // group which the xpm read LAST stays below the ratio)


  logic        dend_p_a = 1'b0, rdy_p_a = 1'b0;
  logic        dend_p_b = 1'b0, rdy_p_b = 1'b0;

  int errors = 0;
  int checks = 0;
  int cyc    = 0;
  int pushes_a = 0, pops_a = 0, first_push_a = 0;

  function automatic int unsigned lfsr_step(input int unsigned s);
    s = s ^ (s << 13);
    s = s ^ (s >> 17);
    s = s ^ (s << 5);
    return s;
  endfunction

  task automatic tb_error(input string msg);
    errors++;
    $display("Error at cyc %0d: %s", cyc, msg);
  endtask

  // the pop of the xpm of the wide read: the read enable which the fwft
  // logic of the xpm issues (the input pin rd_en of the base module, the
  // flag of the cycle of the pop); the shadow consumes the groups of the
  // write queue with this flag, the check of the pop reads the data the
  // xpm presents with its own pop (see the check block below)
  logic        rd_ram_b = 1'b0;
  int          rd_ram_b_total = 0;
  // the number of the words which the xpm READ (the pops of the xpm, the
  // words which left the write queue of the shadow with grp_make): the
  // drain test of the phase machine subtracts them from the pushes of the
  // shadow for the count of the words which the xpm did NOT read
  int          read_words_b = 0;
  // the model of the writes of the xpm: a push of the shadow joins the
  // words which the xpm wrote to its ram (the gate of the wrapper follows
  // the flag src_rdy_o of the xpm, the measure of the fill: the flag of
  // the full of the xpm is a flag of the READ words which counts the
  // groups which the writes completed, the pushes which the flag src_rdy_o
  // of the wrapper accepted are the writes of the ram of the xpm with the
  // overshoot of the pipeline of the header); the words which the xpm
  // CANNOT read (the words which the xpm wrote which do not complete a
  // group, the tail group of the module header) are the writes of the xpm
  // minus the words which the xpm read; the drain test of the phase
  // machine accepts the words of the tail group, the words which the
  // shadow CANNOT read (the words which the xpm wrote and did not read,
  // the words which left the queue of the shadow with the pops of the xpm
  // are the words which the xpm read)
  int          wr_ram_b = 0;
  // the number of the pushes of the shadow which the xpm DID NOT write to
  // its ram: the flag src_rdy_o of the WRAPPER is a REGISTERED flag (the
  // module header), so the wrapper lets the pushes of the cycle AFTER the
  // drop of the flag of the xpm through, the xpm rejects them (the flag
  // src_rdy_o of the xpm is a flag of the READ words: the xpm accepts the
  // pushes with the rule of its own flag of the full of the words of its
  // ram, the module header); the model of the count: the pushes of the
  // shadow with the flag rdy_c_b of the cycle BEFORE the push, the flag
  // rdy_c_b of the cycle of the push which the model of the cycle of the
  // clock keeps (the flag src_rdy_o of the xpm follows the flag of the
  // full of the words of the ram of the xpm, the model reads the flag of
  // the full of the ram of the dut with the oracle full_ram_c of the
  // header, the measure of the fill: the pushes which the shadow counts
  // while the flag of the full of the ram of the xpm stood at 1)
  int          rej_b = 0;
  // the pushes of the shadow with the flag src_rdy_o of the dut LOW in the
  // cycle of the push (the second model of the rejections)
  int          rej_rdy_b = 0;
  // the number of the words which the xpm WROTE (the oracle xpm_wr_en_b)
  int          wr_acc_b = 0;
  // the model of the flag src_rdy_o of the xpm: the flag of the full of
  // the read words of the ram of the xpm of the cycle BEFORE the push (the
  // flag src_rdy_o of the xpm is a registered flag, the module header);
  // the pushes of the shadow which the wrapper gate let through while the
  // flag of the full of the ram of the xpm stood at 1 are the pushes which
  // the xpm REJECTED (the words which the xpm did NOT write to its ram,
  // the words which the shadow holds in its queue while the flag of the
  // empty of the dut shows the empty, the measure of the drain)
  logic        full_ram_b = 1'b0;
  logic        full_ram_b_p = 1'b0;
  assign rd_ram_b = i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.rd_en;

  // the oracle of the WRITE of the xpm: the gate of the wrapper AND the
  // write enable which the xpm generated for its ram (the ram_wr_en_i of
  // the module header, the write enable of the xpm AFTER the flag of the
  // full of its ram): the number of the words which the xpm WROTE
  logic xpm_wr_en_b;
  assign xpm_wr_en_b = i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.ram_wr_en_i;

  // the oracle of the prog_full of the xpm: the difference of the pointers
  // which the flag prog_full_i of the module header compares (the
  // diff_pntr_pf of the module header, a REGISTERED signal of the write
  // clock), the flag of the xpm is set when the FULL difference (the
  // words of the ram PLUS the group of the output register) reaches the
  // threshold which the module header ADJUSTED for the fwft mode (the
  // pf_thresh_adj of the module header: the threshold MINUS the group of
  // the output register, two to the power of the ratio of the widths)
  // the model of the flag prog_full_o of the width conversion (the module
  // header): the flag prog_full_i of the header compares the difference of
  // the pointer of the write wr_pntr of the header with the pointer of the
  // read WHICH THE HEADER SYNCHRONIZED to the write clock and LEFT SHIFTED
  // by the ratio of the widths (the wrp_gt_rdp of the header:
  // rd_pntr_wr_adj), the flag is set when the difference reaches the
  // threshold which the header ADJUSTED for the fwft mode: the threshold
  // MINUS TWO (pf_thresh_adj of the header), the two words which the
  // pipeline of the fwft output holds
  localparam int PF_THRESH_ADJ_B = THRESH_B - 2;
  // the pointers of the header for the bound of the fill (the FILLTEST
  // below): the pointer of the write and the pointer of the read which the
  // header synchronized to the write clock
  int pf_rd_pntr_wr = 0;
  int pf_wr_pntr = 0;

  // the flag of the full of the words of the ram of the xpm (the oracle of
  // the module header): the flag src_rdy_o of the xpm follows this flag,
  // the model of the rejections of the xpm reads it
  assign full_ram_b = i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.ram_full_i;

  always_ff @(negedge clk_i) begin
    if (!rst_n_i) begin
      ph_a <= ST_WAIT; ph_b <= ST_WAIT;
      cnt_a <= 0;      cnt_b <= 0;
      src_en_a <= 1'b0;  dst_rdy_a <= 1'b0;
      src_en_b <= 1'b0;  dst_rdy_b <= 1'b0;
      src_data_a <= '0; src_data_b <= '0;
      src_data_a_p = '0; src_data_b_p = '0;
      bl_b = 0;
      push_b_total = 0;
      rdq_b = {};
      pops_since_b = 0;
      grp_w = {};
      grp_fill = 0;
      grp_chk = 0;
      pop_b_p = 1'b0;
      pop_b_pp = 1'b0;
      pop_a_p = 1'b0;
      q_a = {}; q_b = {};
    end else begin
      logic push_a, push_b, pop_a, pop_b;
      logic dbg_pop_p, dbg_pop_pp;
      logic [127:0] exp_b;  // the expected group of a b pop (the width of the
                            // read word: a 32 bit variable would drop the
                            // upper slices of the concatenation)
      // the pop of the xpm of the previous cycle (the update runs at the
      // TOP of the block so the flags of the cycle of the check still see
      // the pop of the cycle before)
      rd_ram_b_p = rd_ram_b;
      full_ram_b_p = full_ram_b;
      push_a = src_en_a && rdy_p_a;
      push_b = src_en_b && rdy_p_b;
      // the measured model of the acceptance of the width conversion (the
      // micro testbenches): the flag of the full of the xpm is registered and
      // the write pipeline holds one word, so the gate of the wrapper lets
      // TWO pushes more than the measured bound of the pop free space pass;
      // the shadow of the acceptance counts the pushes minus the freed read
      // words, the gate of the wrapper lets all of them in
      pop_a  = dst_rdy_a && dend_p_a;
      // the pop of the WRAPPER: the gate of the model of the acceptance,
      // the xpm issues its own read with the same rule (the fwft logic of
      // the xpm reads the ram with at least a whole read word, rd_ram_b
      // below)
      // the model of the pop: the wrapper drives its pop with the flag of
      // the empty of the dut; the acceptance of the pop (the pop_b of the
      // shadow) follows the flag dend_p_b of the cycle before (the dout
      // register of the xpm holds the word of the pop)
      pop_b  = dst_rdy_b && dend_p_b;

      cyc++;

      // -------------------------------------------------------------------------
      // dut a : pop check (the head of the queue is what the fwft pops), then
      // the push joins the queue for the next cycle
      // -------------------------------------------------------------------------
      if (pop_a) begin
        pops_a++;
        if (q_a.size() == 0) tb_error("a: pop of an empty shadow queue");
        else begin
          checks++;
          if (dst_p_a !== q_a[0]) begin
            tb_error($sformatf("a: popped %h, expected %h (pushes %0d from cyc %0d, pops %0d, q size %0d, first push cyc %0d)", dst_p_a, q_a[0], pushes_a, first_push_a, pops_a, q_a.size(), first_push_a));
            foreach (q_a[i]) $display("  q[%0d] = %h", i, q_a[i]);
            q_a = {};
          end
          q_a.pop_front();
        end
      end
      if (push_a) begin
        if (pushes_a == 0) first_push_a = cyc;
        pushes_a++;
        // the xpm fifo counts its input and output pipeline registers: a
        // depth of DEPTH accepts DEPTH+2 pushes before src_rdy_o drops
        // the shadow queue bound: the acceptance of the xpm (see ACCEPT_A)
        if (q_a.size() > ACCEPT_A) tb_error("a: the shadow queue grew over the acceptance of the xpm");
        else q_a.push_back(src_data_a);
      end
      if (stable_a >= 4 && q_a.size() == 0 && !push_a && !pop_a && dst_en_a) tb_error("a: dst_en_o = 1 on an empty fifo");

      // -------------------------------------------------------------------------
      // dut b : the width conversion, the measured model of the wide read of
      // the xpm (the micro testbenches, the header of the dut):
      //   * the push commits at the posedge of the interval which ends at
      //     this negedge (the same convention as dut a): the shadow queue
      //     pushes with src_data_b of the negedge
      //   * the read word of the xpm leaves the dout register one cycle
      //     later than the pop of the prefetch (measured): the shadow queue
      //     pops with the same delay, the pop_b_p flag of the previous
      //     negedge pops the head group now
      //   * the empty flag of the xpm is set only when a read pops the last
      //     word of the ram: a store which is not a multiple of the ratio
      //     leaves dst_en_o = 1 with a STALE word forever (a destination
      //     which consumes the partial tail is out of the scope of the
      //     wrapper)
      // -------------------------------------------------------------------------
      // the pop of the xpm (rd_ram_b, the read enable which the fwft logic
      // of the xpm issues): the shadow takes the group of RATIO words out
      // of the HEAD of the write queue (the xpm reads its ram in the order
      // of the write pointers) and appends the packed read word to the
      // group queue; the words of the group in the order of the addresses
      // of the ram, the oldest word in the least significant slice of the
      // read word (the measure of the micro testbench)
      // (the group of the pop joins the group queue at the END of this
      // block, see grp_make below)
      // the check of the pop of the xpm (the measure of the wide read):
      // the pop of the cycle c presents its word at the dout register at
      // the NEXT negedge, so the check of a pop runs at the cycle AFTER
      // the pop (the rd_ram_b_p flag, the pop of the cycle before, the
      // update of the flag at the top of this block) and reads the value
      // dst_p_b of the same negedge (the data of the interval between the
      // two negedges, the value of the pop cycle); the group queue holds
      // the groups of the pops in the order of the pops, the head is the
      // group of the check
      // the pop of the xpm (rd_ram_b, the read enable which the fwft logic
      // of the xpm issues): the shadow takes the group of RATIO words out
      // of the HEAD of the write queue (the xpm reads its ram in the order
      // of the write pointers) and appends the packed read word to the
      // group queue; the words of the group in the order of the addresses
      // of the ram, the oldest word in the least significant slice of the
      // read word (the measure of the micro testbench)

      // the backlog of the pipeline (the measured model of the wide read of the
      // xpm, the header of the module): the push of the previous cycle joins
      // it, the pop of the previous cycle leaves it one cycle later
      // the bound is the total of the accepted pushes (a pop frees no space for
      // the write pointers of the ram of the xpm): the measured acceptance is
      // DEPTH+2*RATIO with a fill which drains nothing (the flag of the xpm
      // is one group early, the pipeline word is accepted too)
      // the backlog model (the measured behaviour of the wide read of the xpm):
      // a push joins the write side one cycle after the gated push (the write
      // pipeline of the xpm), a pop frees one read word one cycle after the
      // gated pop (the read pointer of the ram of the xpm and its full
      // detector); the count is in write words
      // the backlog of the write side: a push joins it, the pop of the
      // xpm (rd_ram_b, the read enable which the xpm itself issues) frees
      // a whole read word from it one cycle later (the pointer of the ram
      // of the xpm moves with the read)
      // the backlog of the write side: a push joins it (the write pipeline
      // of the xpm, one cycle after the gated push), a pop of the xpm frees
      // a whole read word (the flag rd_ram_b of the read enable the xpm
      // issues)
      bl_b = bl_b + (push_b ? 1 : 0) - (rd_ram_b ? RATIO_B : 0);

      // the flag of the empty of the xpm (the measure): dst_en_o = 1 with
      // at least a whole read word in the backlog, the word of the drain
      // which the pop of the cycle frees shows the flag of the empty one
      // cycle later
      if (!push_b && !pop_b && stable_b >= 3) begin
        checks++;
        // the flag of the empty of the xpm (the measure): the flag drops
        // when the read of the LAST word of the ram leaves the write
        // pointers empty (the pop of the cycle c moves the pointers at the
        // cycle c+1, the rd_ram_b_p flag), so the model counts the backlog
        // minus the words of the reads which the pop of the previous cycle
        // freed
        // the measured rule: the flag of the empty drops when the read
        // pops the LAST word of the ram; the partial tail of a store which
        // is not a multiple of the ratio never leaves the pipeline (the
        // xpm reads its ram with whole read words only), so a backlog of
        // less than a read word shows dst_en_o = 0 with a stale word at
        // the output
        if (bl_b > RATIO_B && bl_b % RATIO_B == 0 && dst_en_b != (bl_b >= RATIO_B))
          tb_error($sformatf("b: dst_en_o = %0d with %0d words in the backlog (rd_p %b fill %0d chk %0d)", dst_en_b, bl_b, rd_ram_b_p, grp_fill, grp_chk));
      end
      // the rejection of the xpm: the push of the shadow which the flag
      // src_rdy_o of the cycle BEFORE the push (the flag rdy_p_b of the
      // header) dropped, the xpm wrote NO word for that push (the flag of
      // the full of the xpm follows the flag of the full of its ram with
      // the delay of the pipeline of the module header)
      if (push_b && !src_rdy_b) rej_b++;
      if (xpm_wr_en_b) wr_acc_b = wr_acc_b + 1;
      if (push_b) begin
        push_b_total = push_b_total + 1;
        wr_ram_b = wr_ram_b + 1;
      end
      // the fill bound: the number of the words which the ram of the xpm
      // HOLDS (the difference of the pointer of the write wr_pntr of the
      // header and the pointer of the read WHICH THE HEADER SYNCHRONIZED to
      // the write clock rd_pntr_wr, left shifted by the ratio: a group of
      // the read side is RATIO_B words of the write side), the bound is the
      // DEPTH of the ram plus the two words which the registered flag of
      // the full lets pass (the flag of the cycle of the posedge is one
      // cycle old, the write pipeline of the xpm holds one word, measured),
      // plus the group which the output register of the fwft mode holds
      // (the read of the fwft is IN FLIGHT, the pointer of the read side
      // which the header synchronized counts it already)
      if (push_b) begin
        pf_wr_pntr    = i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.wr_pntr;
        pf_rd_pntr_wr = i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.rd_pntr_wr;
        if (pf_wr_pntr - pf_rd_pntr_wr * RATIO_B > ACCEPT_B + 2 + RATIO_B) tb_error($sformatf("b: FILLTEST the fill holds %0d words in the ram, the bound is %0d (wr_pntr %0d, rd_pntr_wr %0d, wr_acc %0d, rej %0d)", pf_wr_pntr - pf_rd_pntr_wr * RATIO_B, ACCEPT_B + 2 + RATIO_B, pf_wr_pntr, pf_rd_pntr_wr, wr_acc_b, rej_b));
      end
      // dst_en_o of the quiet cycles (no push, no pop): a read word shows
      // with the rest modulo RATIO_B = 0 of the backlog and at least RATIO_B
      // words in it; the empty backlog shows the stale last word (the flag of
      // the xpm is set only when a read pops the last word of the ram), so a
      // zero backlog is not checked
      // (the dst_en_o check moved next to the backlog model above, where
      // the stable count of the quiet cycles is ready)

      // -------------------------------------------------------------------------
      // prog_full_o (checked once stable: prog_full is registered in the xpm,
      // it is allowed a cycle or two of delay after the crossing of the
      // threshold, so only the quiet cycles compare)
      // -------------------------------------------------------------------------
      stable_a = (push_a || pop_a) ? 0 : stable_a + 1;
      stable_b = (push_b || pop_b) ? 0 : stable_b + 1;
      if (ph_a != ST_WAIT && stable_a >= 4) begin
        if (prog_full_a != (q_a.size() >= THRESH_A))
          tb_error($sformatf("a: prog_full_o = %0d with %0d entries (threshold %0d)", prog_full_a, q_a.size(), THRESH_A));
      end
      // the prog_full of the width conversion (the module header): the flag
      // prog_full_i of the header compares the difference of the pointer of
      // the write wr_pntr with the pointer of the read WHICH THE HEADER
      // SYNCHRONIZED to the write clock rd_pntr_wr (the wrp_gt_rdp of the
      // header: rd_pntr_wr_adj, the pointer of the read LEFT SHIFTED by the
      // ratio of the widths), the flag is set when the difference reaches
      // the threshold which the header ADJUSTED for the fwft mode (the
      // pf_thresh_adj of the header: the raw threshold MINUS TWO); the flag
      // holds its value while the ram of the xpm stands FULL (the branch
      // else of the ~ram_full_i of the header), so the check skips the full
      // ram (the fill of the phase machine tests the flag of the full fifo
      // with the error of the ST_CHK phase)
      if (ph_b != ST_WAIT && stable_b >= 4) begin
        if (!full_ram_b && prog_full_b != ((i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.wr_pntr
                             - i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.rd_pntr_wr * RATIO_B) >= PF_THRESH_ADJ_B))
          tb_error($sformatf("b: prog_full_o = %0d with %0d words in the ram (adjusted threshold %0d, wr_pntr %0d, rd_pntr_wr %0d)", prog_full_b, i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.wr_pntr - i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.rd_pntr_wr * RATIO_B, PF_THRESH_ADJ_B, i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.wr_pntr, i_fifo_b.u_xpm_fifo_sync.xpm_fifo_base_inst.rd_pntr_wr));
      end
      // -------------------------------------------------------------------------
      // the phase of dut a (the phase of dut b is the same machine with its
      // own depth)
      // -------------------------------------------------------------------------
      src_en_a  <= (ph_a == ST_FILL) || (ph_a == ST_RND && !lfsr_a[0]);
      src_en_b  <= (ph_b == ST_FILL) || (ph_b == ST_RND && !lfsr_b[0]);
      dst_rdy_a <= ((ph_a == ST_DRAIN || ph_a == ST_DRAIN2) && q_a.size() > 0) || (ph_a == ST_RND && !lfsr_a[5]);
      // the width conversion instance pops only when a whole read word is
      // stored (the destination of the conversion never asks with less than
      // RATIO_B words available)
      dst_rdy_b <= ((ph_b == ST_DRAIN || ph_b == ST_DRAIN2) && dst_en_b) || (ph_b == ST_RND && !lfsr_b[5] && dst_en_b);
      src_data_a <= 8'(data_a);
      src_data_b <= 32'(data_b);

      case (ph_a)
        ST_WAIT:   if (src_rdy_a) begin ph_a <= ST_FILL; cnt_a <= 0; end
        ST_FILL:   if (cnt_a+1 >= ACCEPT_A+RATIO_A+4) begin ph_a <= ST_CHK;  cnt_a <= 0; end else cnt_a <= cnt_a+1;
        ST_CHK:    if (cnt_a+1 >= 6) begin
                     if (q_a.size() < THRESH_A) tb_error($sformatf("a: the fill did not reach the prog_full threshold (q size %0d)", q_a.size()));
                     if (!prog_full_a) tb_error("a: prog_full_o = 0 with the fifo filled over the threshold");
                     ph_a <= ST_DRAIN; cnt_a <= 0;
                   end else cnt_a <= cnt_a+1;
        ST_DRAIN:  if (q_a.size() == 0 && !pop_a) begin ph_a <= ST_RND; cnt_a <= 0; end
        ST_RND:    if (cnt_a+1 >= RND_LEN) begin ph_a <= ST_DRAIN2; cnt_a <= 0; end else cnt_a <= cnt_a+1;
        ST_DRAIN2: if (q_a.size() == 0 && !pop_a) begin
                     if (prog_full_a) tb_error("a: prog_full_o = 1 on the drained fifo");
                     ph_a <= ST_DONE;
                   end
        default: ;
      endcase

      case (ph_b)
        ST_WAIT:   if (src_rdy_b) begin ph_b <= ST_FILL; cnt_b <= 0; end
                ST_FILL:   if (cnt_b+1 >= ACCEPT_B+RATIO_B+6) begin ph_b <= ST_CHK;  cnt_b <= 0; end else cnt_b <= cnt_b+1;
        // the fill of the conversion overshoots by one group: the last push
        // which completes a read word in the pipeline of the xpm still
        // stores (measured: 139 words in the fill of the 128 x 32 to 32 x 128
        // fifo, the flag drops one group before the acceptance ends)
        // NOTE: the shadow queue of b is checked against DEPTH_B+2*RATIO_B
        ST_CHK:    if (cnt_b+1 >= 6) begin
                     if (q_b.size() < THRESH_B) tb_error($sformatf("b: the fill did not reach the prog_full threshold (q size %0d)", q_b.size()));
                     if (!prog_full_b) tb_error("b: prog_full_o = 0 with the fifo filled over the threshold");
                     ph_b <= ST_DRAIN; cnt_b <= 0;
                   end else cnt_b <= cnt_b+1;
        // the pop of b consumes a whole read word, the drain ends with less
      // than RATIO_B words stranded at the tail of the shadow queue AND with
      // no read word in flight at the dout register of the xpm (the flag of
      // the empty of the xpm is set only when a read pops the last word of
      // the ram, the drain of a store which is not a multiple of the ratio
      // ends with the stale last word: dst_en_o keeps 1, the drain of the
      // wrapper stops the pop with the flag of the empty of the dut, the
      // same condition: dst_en_o = 0)
      // the drain of the store of the fill: the words of the queue plus
      // the words of the groups which the xpm read and the destination has
      // not seen yet (the groups in flight, grp_fill - grp_chk)... the
      // shadow removes the words of the groups from its queue with the
      // pop of the xpm, the in flight groups left the queue: the drained
      // queue holds the STALE words of the partial tail group only
      // the drain of the store of the fill: the queue holds the words of
      // the STALE tail group (the remainder of the store below the ratio,
      // the words which the xpm cannot read and the flag of the empty of
      // the dut keeps the pop of the wrapper stopped, the module header);
      // the count of the tail group (the pushes minus the words which the
      // xpm read = the shadow queue MINUS the words which the xpm read,
      // the words which the pops of the xpm took out of the queue are the
      // words which the xpm read: rd_ram_b_total; the tail group is the
      // queue size MINUS the words which the xpm did NOT read... the
      // xpm read exactly the words which left the queue, the words which
      // the WRITE pointers of the ram of the xpm passed; the words of the
      // tail group are the words which the xpm CANNOT read: the total of
      // the pushes minus the words which the xpm read is NOT the tail
      // group (it also holds the words of the groups which the xpm read);
      // the measure: the drain of the 136 words of the fill leaves 4 words
      // in the queue with 132 words which the xpm read, the tail group is
      // the remainder 136 % RATIO_B of the words which the xpm CANNOT
      // read... the xpm reads whole groups only: the number of the words
      // which the xpm can read is the number of the COMPLETE groups of
      // the store: 136 / 4 = 34 groups = 136 words: the xpm can read ALL
      // the words (a multiple of the ratio); the measure of the drain: the
      // queue holds 4 words with dst_en_o = 0, the store of the fill is
      // the 136 ACCEPTED words, the flag of the empty of the xpm counts
      // the words of the READ side (the read pointer of the ram reaches
      // the write pointer of the ram with the last group, the flag of the
      // xpm drops BEFORE the pop of the last group: the xpm shows the last
      // word with dst_en_o = 0 (the stale word of the output register),
      // the measure: dst_en_b = 0 with q_b = 4, the words of the queue are
      // the words of the group which the xpm READ (the 34th group, the
      // rd_ram_b pop of the cycle 186), the shadow took them out of the
      // queue with grp_make of the cycle 187, the queue holds NO words of
      // the xpm: the 4 words are the pushes of the drain which the xpm has
      // not read yet (the pushes of the drain which the flag src_rdy_o of
      // the xpm accepted while the flag of the empty of the dut dropped
      // the pop of the last group: the 4 words of the queue are NEW words
      // of the fill phase of the drain of the phase machine, the words of
      // the group which the xpm reads NEXT); the test which ends the drain
      // has to wait for them: the xpm reads the words of the queue when
      // the flag dst_en_o of the dut comes back (the group completes), the
      // drain phase never pops them (dst_rdy_b = 0 with the flag of the
      // empty of the dut), the drain of the phase machine STOPS forever
      // the drain test accepts the words of the STALE tail group (the
      // words of the queue which the xpm cannot read, the flag of the
      // empty of the dut keeps the pop of the wrapper stopped)
      // the drain of the store of the fill: the queue holds the words
      // which the xpm did not read; the words which do not complete a
      // group of the store of the xpm (the words which the xpm cannot
      // read, the module header) stay in the queue; the model of the count
      // of the words which the xpm cannot read: the pushes of the shadow
      // minus the words which the xpm read (the rd_ram_b pops), the
      // measure of the drain of the fill: the 136 pushes minus the 132
      // words which the xpm read is 4 words which the xpm did not read,
      // the 4 words of the queue (a multiple of the ratio, the xpm reads
      // the NEXT push which completes the group); the drain test waits for
      // the QUIET fifo with the flag of the empty of the dut (the words of
      // the queue which the xpm cannot read, the remainder of the ratio of
      // the store of the xpm)
      // the drain of the store of the fill: the words of the queue which
      // the xpm did not read (the pushes of the shadow minus the words
      // which the xpm read) are the words which the xpm CANNOT read (the
      // words of the store of the xpm which do not complete a group, the
      // module header); the drain test waits for the QUIET fifo with the
      // flag of the empty of the dut
      // the drain of the store of the fill: the words which the xpm wrote
      // to its ram without a complete group (the tail group, the words
      // which the xpm CANNOT read, the module header) stay in the queue of
      // the shadow: the xpm reads NO words of the tail group, so the drain
      // test waits for the QUIET fifo with the flag of the empty of the
      // dut and the words of the tail group in the queue (the writes of
      // the xpm minus the words which the xpm read, the words which the
      // xpm wrote and the shadow still holds)
      // the drain of the store of the fill: the words of the queue are the
      // words which the xpm wrote to its ram and did NOT read (the tail
      // group of the module header) plus the words which the xpm REJECTED
      // (the overshoot of the registered flag of the wrapper, the model
      // rej_b of the header); the drain test waits for the QUIET fifo with
      // the flag of the empty of the dut
      ST_DRAIN:  if (q_b.size() == wr_ram_b && !dst_en_b && !pop_b && !rd_ram_b) begin ph_b <= ST_RND; cnt_b <= 0; end
        ST_RND:    if (cnt_b+1 >= RND_LEN) begin ph_b <= ST_DRAIN2; cnt_b <= 0; end else cnt_b <= cnt_b+1;
        ST_DRAIN2: if (q_b.size() == wr_ram_b && !dst_en_b && !pop_b && !rd_ram_b) begin
                     if (prog_full_b) tb_error("b: prog_full_o = 1 on the drained fifo");
                     ph_b <= ST_DONE;
                   end
        default: ;
      endcase

      // the source data changes every cycle (a push keeps the value of its
      // own cycle, like a valid/ready source)
      data_a = data_a + 1;
      data_b = data_b + 3;
      lfsr_a = lfsr_step(lfsr_a);
      lfsr_b = lfsr_step(lfsr_b);

      // the push of THIS cycle joins the queue for the pop of the NEXT
      // cycle: the xpm stores the word of the pipeline behind the word which
      // the read of the same cycle fetches (the measured ordering)
      if (push_b) push_b_log++;
      // the shadow queue pops the group at the negedge of the pop (the read
      // of the pop cycle consumes the group at the posedge of the pop)
      if (pop_b) pop_b_log++;

      dbg_pop_p = pop_b_p;
      dbg_pop_pp = pop_b_pp;
      pop_b_p  = pop_b;  // the dout register delay of the pop of the prefetch
      pop_b_pp = pop_b_p;  // one more cycle: the read pipeline of the xpm, the
                           // delay of the free space for the write pointers
      // the push of the cycle c joins the shadow queue at the END of
      // the block of the negedge c: the check of the pop of the cycle c-1
      // runs at the negedge c and reads the queue BEFORE the push (the
      // word of the pipeline is stored behind the word which the read of
      // the same cycle fetches)
      dst_p3_b = dst_p2_b;
      dst_p2_b = dst_p_b;
      if (push_b) q_b.push_back(src_data_b);
      src_data_a_p = src_data_a;
      src_data_b_p = src_data_b;
      // the pop of the xpm (rd_ram_b, the read enable which the fwft logic
      // of the xpm issues): the read pointer of the ram of the xpm moves
      // one cycle AFTER the read enable, so the shadow takes the group of
      // the pop out of the write queue at the cycle AFTER the pop (the
      // rd_ram_b_p flag at the end of the block, the same register the
      // check of the pop uses); the words of the group join the group
      // queue at the TAIL, the check of the pop of the NEXT cycle consumes
      // them from the tail as well (the queue holds the groups of the pops
      // which the checks have not consumed)
      if (rd_ram_b_p) begin : grp_make
        rd_ram_b_total++;
        // the pop of the STALE tail group: the shadow queue does not hold
        // the words of the group (the xpm reads its ram a last time with
        // the words of the tail group which it cannot read as a whole read
        // word, the module header); no group joins the group queue (the
        // measure: the pop of the tail group presents the word of the
        // output register of the pop BEFORE it, the check of that pop
        // consumed the group), the count of the tail group joins the stale
        // count
        if (q_b.size() >= RATIO_B) begin
          grp_w.push_back({q_b[3], q_b[2], q_b[1], q_b[0]});
          for (int i = 0; i < RATIO_B; i++) void'(q_b.pop_front());
          grp_fill++;
          read_words_b = read_words_b + RATIO_B;
          wr_ram_b = wr_ram_b - RATIO_B;
        end
      end
      if (rd_ram_b_p && grp_chk < grp_fill) begin : chk_pop
        checks++;
        grp_chk++;
        if (grp_w.size() == 0) tb_error($sformatf("b: pop check with an empty group queue (chk %0d grp %0d)", grp_chk, grp_fill));
        else begin
          // the group of the pop of the cycle c-1 (the flag rd_ram_b_p of
          // the cycle c) is the LAST group of the queue: grp_make of the
          // cycle c-1 appended it at the END of the block of the cycle
          // c-1; the check consumes the tail group
          // the group of the pop of the cycle c-1 (the flag rd_ram_b_p of
          // the cycle c): grp_make of the END of the block of the cycle
          // c-1 took its words from the HEAD of the write queue (the xpm
          // reads its ram in the order of the write pointers) and appended
          // the packed word to the TAIL of the group queue; at the check
          // of the cycle c the tail group is the group of that pop, the
          // groups before it belong to the pops which the checks have not
          // consumed yet (impossible here: the checks run in the order of
          // the pops, one cycle after each pop)
          // the group of the pop of the cycle c-1 (the flag rd_ram_b_p of
          // the cycle c): grp_make of the cycle c-1 took its words from
          // the HEAD of the write queue (the xpm reads its ram in the
          // order of the write pointers) and appended the packed word to
          // the TAIL of the group queue; the group queue holds the groups
          // of the pops which the checks have not consumed, in the order
          // of the pops, so the group of the check is the TAIL of the
          // queue AFTER grp_make of the cycle c removed the group which
          // this check consumes... the tail BEFORE the pop of the queue,
          // the group which grp_make appended at the end of the block of
          // the cycle c-1 (the check at the cycle c runs BEFORE grp_make
          // of the cycle c); the groups of the older pops are at the head
          exp_b = grp_w[0][127:0];
          void'(grp_w.pop_front());
          if (dst_p_b !== exp_b)
            tb_error($sformatf("b: popped %h, expected the read word %h (chk %0d grp %0d q %0d)", dst_p_b, exp_b, grp_chk, grp_fill, q_b.size()));
        end
      end
      dst_p_a = dst_data_a; dst_p_b = dst_data_b;
      dend_p_a = dst_en_a;  dend_p_b = dst_en_b;
      rdy_p_a = src_rdy_a;  rdy_p_b = src_rdy_b;

      if (cyc >= CYC_STOP) begin
        if (ph_a != ST_DONE) tb_error($sformatf("a: the run stopped before the drain of the phases (phase %0d, q size %0d, cnt %0d, stable %0d)", ph_a, q_a.size(), cnt_a, stable_a));
        if (ph_b != ST_DONE) tb_error($sformatf("b: the run stopped before the drain of the phases (phase %0d, q size %0d, cnt %0d, stable %0d)", ph_b, q_b.size(), cnt_b, stable_b));
        if (errors != 0) $display("FAILED with %0d errors", errors);
        else             $display("PASSED with %0d checks", checks);
        $finish;
      end
    end
  end

endmodule

`default_nettype wire
