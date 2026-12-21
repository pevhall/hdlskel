// tb_delay_variable.sv
// Testbench of sksv_delay_variable (fw/lib/sv/delay/sksv_delay_variable.sv).
//
// Three instances cover the resolution matrix and the delay law
// (DELAY = DELAY_FIXED + ctrl, the module header):
//   * dut a : DELAY_VARIABLE_W 4, DATA_W 32, the AUTO ram style (the BLOCK
//     resolution, the latency 2, the recommended DELAY_FIXED) WITH the
//     reset hold option USE_RD_DATA_RST_LAT, ce_i tied 1, the control walks
//     the whole range 0 .. 15 TWICE, 40 cycles per value; the testbench
//     pulses the reset of this dut in the MIDDLE of the run (the re-reset
//     of the full circular buffer in the ctrl = 0 phase of the second lap,
//     the hold of the option after the release and the fresh nonzero push
//     words of the guard restart);
//   * dut b : DELAY_VARIABLE_W 2, DATA_W 16, RAM_STYLE ULTRA (the latency 2
//     resolution) with an EXPLICIT DELAY_FIXED 3, the control and ce_i
//     random (the lfsr);
//   * dut c : DELAY_VARIABLE_W 3, DATA_W 64, the AUTO ram style (the BLOCK
//     resolution), ce_i tied 1, the control constant at its maximum (the
//     oldest word of the circular buffer).
//
// THE MODEL. The harness of tb_main.cpp numbers the edges: the eval clk=1
// of the half period is the posedge, the eval clk=0 the negedge ABOVE the
// next posedge; the reset holds 8 full periods and the release stands
// above the negedge 8, so the posedge 9 is the first posedge the module
// performs out of reset. The model runs on the negedge c and knows the
// state BELOW the posedge c (its end-of-block state of the negedge c-1 is
// the state after the push of the posedge c-1) and the inputs of the cycle,
// the levels the posedge c consumes. The three steps of the negedge c:
//   1. the READ EVENT of the posedge c: the read of the module runs every
//      cycle with the address wr_pntr - rd_dist BELOW the posedge, so the
//      expected result is mem[ptr - rd_dist] with rd_dist = DELAY_FIXED +
//      ctrl - LATENCY + 1 of the cycle, valid when the push counter BELOW
//      the posedge reaches rd_dist (the read_first of the xpm does not
//      count the push of the same posedge);
//   2. the CHECK of the outputs BELOW the negedge c against the LATENCY
//      deep event pipeline: the ram presents the result of the read of the
//      posedge p at the cycle p + LATENCY - 1 (the convention of
//      sksv_ram_2port_simple, reference tb_ram_2port_simple), so the head
//      of the pipeline is the event of the posedge c - LATENCY + 1; a read
//      of a cycle the ram holds in reset (the reset of the dut or the hold
//      counter of the option counting down after the release, the mirror
//      rstc_a of the model) never reaches the output; the data must be zero
//      on the invalid cycles (the module gates it);
//   3. the PUSH of the posedge c (the write of the current src at the
//      current pointer with the current ce) and the drive of the inputs
//      for the posedge c+1.
//
// The source of every dut drives the PUSH INDEX as its data (a stalled
// source holds its index, ce_i = 0 cycles do not consume it), so the value
// at the output IS the index of its push and the delay law reads
//     push_index = push_count - rd_dist
// which the checks verify directly; the measured lag of dut a per control
// value is displayed at the end of the run.

`default_nettype none

module tb_delay_variable
  import sksv_basic_pkg::*;
  import ram_pkg::*;
  import sksv_ram_2port_simple_ipkg::*;
  import sksv_delay_variable_ipkg::*; (
  input wire logic clk_i,
  input wire logic rst_n_i
);

  localparam int PH_LEN   = 40;  // cycles per control value of dut a
  localparam int CYC_STOP = 4000;
  // the reset pulse of dut a (the negedges RST_A_AT .. RST_A_AT + RST_A_LEN
  // - 1 hold the reset of the dut, so the posedges RST_A_AT + 1 ..
  // RST_A_AT + RST_A_LEN run with it, the re-reset of the full buffer); it
  // lands in the ctrl = 0 phase of the SECOND lap of the walk, the read
  // distance 1, the corner where the guard restart of the push counter and
  // the hold counter of the option restart together
  localparam int RST_A_AT  = 653;
  localparam int RST_A_LEN = 4;

  // -------------------------------------------------------------------------
  // the geometries (the same functions the module of the dut calls)
  // -------------------------------------------------------------------------
  // dut a : AUTO, the BLOCK resolution, the recommendation
  localparam int DVW_A    = 4;
  localparam int DATA_W_A = 32;
  localparam int ADDR_W_A = DVW_A + 4;
  localparam int DEPTH_A  = 1 << ADDR_W_A;
  localparam int LAT_A    = latency_auto(ADDR_W_A, ram_style_auto(ADDR_W_A, DATA_W_A, ADDR_W_A, DATA_W_A, ram_pkg::AUTO), sksv_ram_2port_simple_ipkg::LATENCY_AUTO);
  localparam int DFIX_A   = sksv_delay_variable_ipkg::delay_fixed_recommend(ADDR_W_A, DATA_W_A);
  localparam int W0_A     = DFIX_A + (1 << DVW_A) - 1 + 1; // the reset pointer (DELAY_LAST+1)

  // dut b : ULTRA, an explicit DELAY_FIXED above the recommendation
  localparam int DVW_B    = 2;
  localparam int DATA_W_B = 16;
  localparam int ADDR_W_B = DVW_B + 4;
  localparam int DEPTH_B  = 1 << ADDR_W_B;
  localparam int LAT_B    = latency_auto(ADDR_W_B, ram_pkg::ULTRA, sksv_ram_2port_simple_ipkg::LATENCY_AUTO);
  localparam int DFIX_B   = 3;
  localparam int W0_B     = DFIX_B + (1 << DVW_B) - 1 + 1;

  // dut c : AUTO, the constant control at its maximum
  localparam int DVW_C    = 3;
  localparam int DATA_W_C = 64;
  localparam int ADDR_W_C = DVW_C + 4;
  localparam int DEPTH_C  = 1 << ADDR_W_C;
  localparam int LAT_C    = latency_auto(ADDR_W_C, ram_style_auto(ADDR_W_C, DATA_W_C, ADDR_W_C, DATA_W_C, ram_pkg::AUTO), sksv_ram_2port_simple_ipkg::LATENCY_AUTO);
  localparam int DFIX_C   = sksv_delay_variable_ipkg::delay_fixed_recommend(ADDR_W_C, DATA_W_C);
  localparam int W0_C     = DFIX_C + (1 << DVW_C) - 1 + 1;

  // -------------------------------------------------------------------------
  // the duts
  // -------------------------------------------------------------------------
  logic [DVW_A-1:0] ctrl_a;
  logic [DATA_W_A-1:0] src_a;
  logic rst_a;                 // the reset of the dut (the reset window and the pulse of the run)
  logic vld_a;
  logic [DATA_W_A-1:0] dst_a;

  sksv_delay_variable #(
    .RAM_STYLE        (ram_pkg::AUTO),
    .DATA_W           (DATA_W_A),
    .DELAY_VARIABLE_W (DVW_A),
    .USE_RD_DATA_RST_LAT (1)    // the reset hold option, the header of the module
  ) i_dut_a (
    .clk_i (clk_i), .rst_i (~rst_n_i || rst_a), .ce_i (1'b1),
    .ctrl_delay_variable_i (ctrl_a), .src_data_i (src_a),
    .dst_vld_o (vld_a), .dst_data_o (dst_a)
  );

  logic [DVW_B-1:0] ctrl_b;
  logic [DATA_W_B-1:0] src_b;
  logic ce_b;
  logic vld_b;
  logic [DATA_W_B-1:0] dst_b;

  sksv_delay_variable #(
    .RAM_STYLE        (ram_pkg::ULTRA),
    .DATA_W           (DATA_W_B),
    .DELAY_VARIABLE_W (DVW_B),
    .DELAY_FIXED      (DFIX_B)
  ) i_dut_b (
    .clk_i (clk_i), .rst_i (~rst_n_i), .ce_i (ce_b),
    .ctrl_delay_variable_i (ctrl_b), .src_data_i (src_b),
    .dst_vld_o (vld_b), .dst_data_o (dst_b)
  );

  logic [DVW_C-1:0] ctrl_c;
  logic [DATA_W_C-1:0] src_c;
  logic vld_c;
  logic [DATA_W_C-1:0] dst_c;

  sksv_delay_variable #(
    .RAM_STYLE        (ram_pkg::AUTO),
    .DATA_W           (DATA_W_C),
    .DELAY_VARIABLE_W (DVW_C)
  ) i_dut_c (
    .clk_i (clk_i), .rst_i (~rst_n_i), .ce_i (1'b1),
    .ctrl_delay_variable_i (ctrl_c), .src_data_i (src_c),
    .dst_vld_o (vld_c), .dst_data_o (dst_c)
  );

  // -------------------------------------------------------------------------
  // the shadow models (the memory, the pointer, the push count, the event
  // pipeline of the read LATENCY, the push index of the source; the state
  // BELOW the posedge of the cycle, the header)
  // -------------------------------------------------------------------------
  logic [DATA_W_A-1:0] mem_a [0:DEPTH_A-1];
  logic [DATA_W_B-1:0] mem_b [0:DEPTH_B-1];
  logic [DATA_W_C-1:0] mem_c [0:DEPTH_C-1];

  int ptr_a = W0_A, cnt_a = 0, npsh_a = 0, rstc_a = LAT_A - 1; // rstc_a: the mirror of the hold counter of the option (the module counts down THROUGH the zero with the sign bit as the expiry flag, the model an int: the hold while >= 0, frozen on the negative count)
  int ptr_b = W0_B, cnt_b = 0, npsh_b = 0;
  int ptr_c = W0_C, cnt_c = 0, npsh_c = 0;

  // the event pipelines: entry j the read event of the posedge c - j (the
  // head LATENCY-1 the event which presents itself BELOW the negedge c)
  logic evv_a [0:LAT_A-1], evv_b [0:LAT_B-1], evv_c [0:LAT_C-1];
  logic [DATA_W_A-1:0] evd_a [0:LAT_A-1];
  logic [DATA_W_B-1:0] evd_b [0:LAT_B-1];
  logic [DATA_W_C-1:0] evd_c [0:LAT_C-1];

  // the phase machine of dut a (the control walk 0 .. 2^DVW_A-1 over TWO
  // laps, the reset pulse of the second lap lands in the ctrl = 0 phase)
  int pha_cnt = 0, pha_idx = 0;
  bit a_done  = 0;
  // the measured lag of dut a per control value (push_count - push_index of
  // the presented word, the delay law: rd_dist = DELAY_FIXED + ctrl -
  // LATENCY + 1)
  int lag_a [0:(1<<DVW_A)-1];

  int lfsr_b = 32'hACE1_F00D;
  int cyc    = 0;
  int errors = 0;
  int checks = 0;
  bit rst_a_done = 0;          // the pulse of the reset of dut a has run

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

  // one dut's check: the outputs of the cycle against the head of the
  // event pipeline (the expected valid, the expected data, zero when the
  // expected is invalid)
  task automatic chk_dut(input string name, input logic vld, input logic [63:0] dst,
                         input logic exp_vld, input logic [63:0] exp_dat, input int rd, input int cnt);
    checks++;
    if (vld !== exp_vld)
      tb_error($sformatf("%s: dst_vld_o = %0b, expected %0b (the read distance %0d, the push count %0d)", name, vld, exp_vld, rd, cnt));
    else if (exp_vld) begin
      checks++;
      if (dst !== exp_dat[63:0])
        tb_error($sformatf("%s: dst_data_o = %h, expected %h (the read distance %0d, the push count %0d)", name, dst, exp_dat, rd, cnt));
    end else begin
      checks++;
      if (dst !== '0)
        tb_error($sformatf("%s: dst_data_o = %h on an invalid cycle, expected 0", name, dst));
    end
  endtask

  always_ff @(negedge clk_i) begin
    if (!rst_n_i) begin
      // the model reset (the negedges of the reset window, the state the
      // posedge 9 the first posedge out of reset finds)
      ptr_a = W0_A; cnt_a = 0; npsh_a = 0; rstc_a = LAT_A - 1;
      ptr_b = W0_B; cnt_b = 0; npsh_b = 0;
      ptr_c = W0_C; cnt_c = 0; npsh_c = 0;
      for (int j = 0; j < LAT_A; j++) evv_a[j] = 1'b0;
      for (int j = 0; j < LAT_B; j++) evv_b[j] = 1'b0;
      for (int j = 0; j < LAT_C; j++) evv_c[j] = 1'b0;
      for (int i = 0; i < DEPTH_A; i++) mem_a[i] = '0;
      for (int i = 0; i < DEPTH_B; i++) mem_b[i] = '0;
      for (int i = 0; i < DEPTH_C; i++) mem_c[i] = '0;
      for (int k = 0; k < (1<<DVW_A); k++) lag_a[k] = -1;
      pha_cnt = 0; pha_idx = 0; a_done = 0;
      // the inputs of the posedge 9 (the module still holds its reset, the
      // values only matter for the first push and the first reads)
      ctrl_a <= '0; src_a <= '0; rst_a <= 1'b0;
      ctrl_b <= '0; src_b <= '0; ce_b <= 1'b0;
      ctrl_c <= '1; src_c <= '0;
    end else begin
      int rd_a, rd_b, rd_c;
      int adr_a, adr_b, adr_c;
      logic vld_ea, vld_eb, vld_ec;
      logic [DATA_W_A-1:0] dat_ea;
      logic [DATA_W_B-1:0] dat_eb;
      logic [DATA_W_C-1:0] dat_ec;

      cyc++;

      // -------------------------------------------------------------------------
      // 1. the read events of the posedge cyc (the state BELOW the posedge:
      // the push of the posedge cyc has not run yet, the read_first of the
      // xpm does not see it); the reset of the cycle CLEARS the valid
      // pipeline of the module and the data pipeline of the ram at its
      // posedge, the events still in the pipeline never arrive (the check
      // of this cycle already presents the cleared 0)
      // -------------------------------------------------------------------------
      if (rst_a) for (int j = 0; j < LAT_A; j++) evv_a[j] = 1'b0;

      rd_a = DFIX_A + int'(ctrl_a) - LAT_A + 1;
      adr_a = (ptr_a - rd_a) & (DEPTH_A - 1);
      vld_ea = !(rst_a || (rstc_a >= 0)) && (cnt_a >= rd_a); // the read of a cycle the ram holds in reset (the option USE_RD_DATA_RST_LAT, the header of the module) never reaches the output
      dat_ea = mem_a[adr_a];

      rd_b = DFIX_B + int'(ctrl_b) - LAT_B + 1;
      adr_b = (ptr_b - rd_b) & (DEPTH_B - 1);
      vld_eb = (cnt_b >= rd_b);
      dat_eb = mem_b[adr_b];

      rd_c = DFIX_C + int'(ctrl_c) - LAT_C + 1;
      adr_c = (ptr_c - rd_c) & (DEPTH_C - 1);
      vld_ec = (cnt_c >= rd_c);
      dat_ec = mem_c[adr_c];

      // -------------------------------------------------------------------------
      // 2. the shift of the event pipelines and the check of the outputs of
      // the cycle (the head LATENCY-1 the event of the posedge cyc -
      // LATENCY + 1, the result the ram presents at this cycle)
      // -------------------------------------------------------------------------
      for (int j = LAT_A-1; j > 0; j--) begin evv_a[j] = evv_a[j-1]; evd_a[j] = evd_a[j-1]; end
      evv_a[0] = vld_ea; evd_a[0] = dat_ea;
      for (int j = LAT_B-1; j > 0; j--) begin evv_b[j] = evv_b[j-1]; evd_b[j] = evd_b[j-1]; end
      evv_b[0] = vld_eb; evd_b[0] = dat_eb;
      for (int j = LAT_C-1; j > 0; j--) begin evv_c[j] = evv_c[j-1]; evd_c[j] = evd_c[j-1]; end
      evv_c[0] = vld_ec; evd_c[0] = dat_ec;

      chk_dut("a", vld_a, 64'(dst_a), evv_a[LAT_A-1], 64'(evd_a[LAT_A-1]), rd_a, cnt_a);
      chk_dut("b", vld_b, 64'(dst_b), evv_b[LAT_B-1], 64'(evd_b[LAT_B-1]), rd_b, cnt_b);
      chk_dut("c", vld_c, 64'(dst_c), evv_c[LAT_C-1], 64'(evd_c[LAT_C-1]), rd_c, cnt_c);

      // the delay law of dut a (ce_i = 1 every cycle, so the push count of
      // the cycle counts the cycles too): the presented word holds its push
      // index, the lag push_count - push_index of the cycle IS the delay in
      // cycles; recorded after the delay window of the control change, per
      // control value
      if (!a_done && (pha_cnt >= LAT_A + DFIX_A + (1 << DVW_A)) && evv_a[LAT_A-1] && (lag_a[int'(ctrl_a)] < 0))
        lag_a[int'(ctrl_a)] = cnt_a - int'(evd_a[LAT_A-1]);

      // -------------------------------------------------------------------------
      // 3. the pushes of the posedge cyc (the write of the current src at
      // the current pointer with the current ce) and the drive of the
      // inputs for the posedge cyc+1 (the source drives its push index, a
      // stalled source holds it)
      // -------------------------------------------------------------------------
      if (rst_a) begin
        // the reset of the dut a reloads the pointer and the counters of
        // the model as the module reloads his (the memory holds, the ram
        // of the module is not cleared; the valid pipeline of the module
        // and the data pipeline of the ram stand cleared since the clear
        // of the first reset posedge above)
        ptr_a = W0_A; cnt_a = 0; rstc_a = LAT_A - 1;
      end else begin
        if (rstc_a >= 0) rstc_a = rstc_a - 1; // the hold counter counts the cycles (ce_i does not gate it), down THROUGH the zero, standing still on the negative count (the expiry, the mirror of the sign bit of the module)
        mem_a[ptr_a] = src_a;
        ptr_a = (ptr_a + 1) & (DEPTH_A - 1);
        cnt_a++; npsh_a++;
        src_a <= DATA_W_A'(npsh_a);
      end

      if (ce_b) begin
        mem_b[ptr_b] = src_b;
        ptr_b = (ptr_b + 1) & (DEPTH_B - 1);
        cnt_b++; npsh_b++;
        src_b <= DATA_W_B'(npsh_b);
      end
      mem_c[ptr_c] = src_c;
      ptr_c = (ptr_c + 1) & (DEPTH_C - 1);
      cnt_c++; npsh_c++;
      src_c <= DATA_W_C'(npsh_c);

      // the control of dut a walks the range, one value per PH_LEN cycles
      if (!a_done) begin
        pha_cnt++;
        if (pha_cnt >= PH_LEN) begin
          pha_cnt = 0;
          if (pha_idx >= 2 * (1 << DVW_A) - 1) a_done = 1;
          else begin pha_idx++; ctrl_a <= DVW_A'(pha_idx % (1 << DVW_A)); end
        end
      end
      // the control and the ce of dut b, the lfsr
      lfsr_b = int'(lfsr_step(lfsr_b));
      ctrl_b <= DVW_B'(lfsr_b);
      ce_b   <= (((lfsr_b >> 7) & 3) != 0);
      // the control of dut c stands at its maximum
      // the reset pulse of dut a (the re-reset of the full buffer, the
      // model follows it on the next cycle)
      rst_a <= (cyc >= RST_A_AT) && (cyc < RST_A_AT + RST_A_LEN);
      if (cyc == RST_A_AT + RST_A_LEN) rst_a_done = 1;

      // -------------------------------------------------------------------------
      // the end of the run
      // -------------------------------------------------------------------------
      if (cyc >= CYC_STOP) begin
        // the delay law of dut a: the measured lag per control value
        $display("delay law of dut a (LATENCY %0d, DELAY_FIXED %0d):", LAT_A, DFIX_A);
        for (int k = 0; k < (1 << DVW_A); k++) begin
          if (lag_a[k] < 0) begin
            tb_error($sformatf("a: the control %0d was never measured", k));
          end else begin
            checks++;
            $display("  ctrl %0d: delay %0d (expected %0d)", k, lag_a[k], DFIX_A + k);
            if (lag_a[k] != DFIX_A + k)
              tb_error($sformatf("a: the control %0d measured the delay %0d, expected %0d", k, lag_a[k], DFIX_A + k));
          end
        end
        if (!a_done) tb_error("a: the control walk did not finish");
        if (!rst_a_done) tb_error("a: the reset pulse of the run did not run");
        if (errors != 0) $display("FAILED with %0d errors", errors);
        else             $display("PASSED with %0d checks", checks);
        $finish;
      end
    end
  end

endmodule

`default_nettype wire
