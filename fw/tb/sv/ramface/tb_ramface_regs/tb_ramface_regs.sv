// tb_ramface_regs.sv
// Replica of the VHDL testbench tb_ramface_regs.vhd
// (fw/tb/vhdl/ramface/tb_ramface_regs/tb_ramface_regs.vhd) for the ramface
// system verilog modules, to be simulated with Verilator.
//
// The clock and the bus stimulus are the replica of the VHDL skhd_ramface_sim_pkg
// (init_ramface_sim_ctrl / cyc / ramface_sim_rqst_wr / ramface_sim_rqst_rd).
// The VHDL uses procedural wait statements; Verilator is a cycle based
// simulator, so the same cycle exact schedule is implemented as a synchronous
// sequencer. The per cycle behaviour (request driving, reply checking and
// data collection) matches the skhd_ramface_sim_pkg procedures instruction by
// instruction:
//
//   cyc()          -> one posedge of clk
//   rqst_wr        -> PH_WR: one request cycle per RAMFACE_DATA_W/8 bytes word
//   rqst_rd        -> PH_RD: rd_cycs request cycles followed by LATENCY drain
//                     cycles, the reply of cycle c is checked at cycle
//                     c (i.e. after the posedges of the previous cycles,
//                     as in the VHDL where the check happens before cyc())

`default_nettype none

module tb_ramface_regs
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter int unsigned RAMFACE_DATA_W = 64
) (
  // driven by the simulation main (tb_main.cpp) with a 1 ns period, like
  // init_ramface_sim_ctrl in the VHDL (a plain input is used because the
  // --timing scheduler of the installed verilator 5.020 livelocks with the
  // reduction tree logic of sksv_ramface_rply_combine)
  input  wire logic clk_i,
  // initial reset, asserted by tb_main.cpp for a few cycles (the VHDL tb
  // has no reset: the ramface registers start at zero like the sequencer)
  input  wire logic rst_n_i
);

  // -------------------------------------------------------------------------
  // constants (same values as the VHDL testbench)
  // -------------------------------------------------------------------------
  localparam int unsigned RAMFACE_ADDR_W  = 16;
  localparam int unsigned RAMFACE_WREN_W  = RAMFACE_DATA_W/8;
  localparam int unsigned WORD_W         = RAMFACE_DATA_W / RAMFACE_WREN_W;
  localparam int unsigned REGS_DATA_W    = 32;
  localparam int unsigned REGS_RW_LEN    = 32'h20; // VHDL 16#20#
  localparam int unsigned REGS_LATENCY   = sksv_ramface_pkg::RAMFACE_REGS_LATENCY;
  localparam int unsigned RPLY_COMBINE_LATENCY = 3;
  localparam int unsigned LATENCY        = REGS_LATENCY + RPLY_COMBINE_LATENCY;

  localparam int unsigned BASE_ADDR_REGS_K = 32'h100; // VHDL 16#100#
  localparam int unsigned REGS_K_LEN       = 32'h11;  // VHDL 16#11#
  // REGS_K_INT := get_vec_int_range(REGS_K_LEN)+1  ->  1, 2, ... REGS_K_LEN
  localparam int unsigned RAMFACE_DEPTH_LOCAL_K = sksv_ramface_pkg::ramface_get_local_depth(REGS_K_LEN, REGS_DATA_W, RAMFACE_DATA_W);
  localparam int unsigned BASE_ADDR_REGS_RW = BASE_ADDR_REGS_K + RAMFACE_DEPTH_LOCAL_K;

  localparam int unsigned REGS_WREN_W = REGS_DATA_W*RAMFACE_WREN_W/RAMFACE_DATA_W;

  localparam int unsigned K_RD_W   = REGS_K_LEN*REGS_DATA_W;
  localparam int unsigned RW_RD_W  = REGS_RW_LEN*REGS_DATA_W;
  localparam int unsigned RD_W     = (K_RD_W > RW_RD_W) ? K_RD_W : RW_RD_W;

  localparam int unsigned K_RD_CYCS  = sksv_basic_pkg::ceil_div(K_RD_W,  RAMFACE_DATA_W);
  localparam int unsigned RW_RD_CYCS = sksv_basic_pkg::ceil_div(RW_RD_W, RAMFACE_DATA_W);
  localparam int unsigned RW_WR_CYCS = sksv_basic_pkg::ceil_div(RW_RD_W, RAMFACE_DATA_W);

  // number of clock cycles to simulate (the VHDL p_ctrl runs forever, the
  // nvc run used `--stop-time 1 us`; the clock period is 1 ns and the reset
  // adds only a few cycles, so 1000 sequencer cycles is the replica limit)
  localparam int unsigned CYC_STOP = 1000;

  typedef Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t  ramface_rqst_t;
  typedef Ramface #(RAMFACE_DATA_W)::rply_t                                ramface_rply_t;

  // RW_DATA_INT := get_vec_int_range(REGS_RW_LEN) + 256 -> 256, ... 256+REGS_RW_LEN-1
  // REGS_K_INT  := get_vec_int_range(REGS_K_LEN) + 1    -> 1, ... REGS_K_LEN
  // to_flat puts element 0 at the least significant slice
  function automatic logic [RW_RD_W-1:0] build_rw_data_slv();
    logic [RW_RD_W-1:0] r;
    r = '0;
    for (int ii = 0; ii < REGS_RW_LEN; ii++) r[ii*REGS_DATA_W +: REGS_DATA_W] = REGS_DATA_W'(256+ii);
    return r;
  endfunction
  function automatic logic [K_RD_W-1:0] build_k_data_slv();
    logic [K_RD_W-1:0] r;
    r = '0;
    for (int ii = 0; ii < REGS_K_LEN; ii++) r[ii*REGS_DATA_W +: REGS_DATA_W] = REGS_DATA_W'(ii+1);
    return r;
  endfunction
  localparam logic [RW_RD_W-1:0] RW_DATA_SLV = build_rw_data_slv();
  localparam logic [K_RD_W-1:0]  K_DATA_SLV  = build_k_data_slv();

  // -------------------------------------------------------------------------
  // clock and bus (replica of ramface_sim_ctrl_t / init_ramface_sim_ctrl)
  // -------------------------------------------------------------------------
  logic clk;
  assign clk = clk_i;

  logic         ramface_ce = 1'b1;
  ramface_rqst_t ramface_rqst = '0;
  ramface_rply_t ramface_rply;
  ramface_rply_t ramface_rply_regs_k;
  ramface_rply_t ramface_rply_regs_rw;

  // the register face of the rw bank, flat packed vectors (the convention of
  // the system verilog library: flat packed arrays on every signal that is
  // not mapped in a memory component)
  logic [REGS_RW_LEN*REGS_WREN_W-1:0] regs_wr_wren;
  logic [REGS_RW_LEN*REGS_DATA_W-1:0] regs_wr_data;
  logic [REGS_RW_LEN*REGS_DATA_W-1:0] regs_rd_data;
  assign regs_rd_data = regs_wr_data;

  // -------------------------------------------------------------------------
  // stimulus sequencer (replica of p_ctrl using the skhd_ramface_sim_pkg procs)
  // -------------------------------------------------------------------------
  typedef enum bit [1:0] { PH_IDLE, PH_RD, PH_WR } phase_t;

  phase_t      phase       = PH_IDLE;
  int unsigned ph_cnt      = 0;    // cycle index c within the transaction
  int unsigned ph_len      = 0;    // total cycles of the transaction
  int unsigned ph_rd_cycs  = 0;    // request cycles of a read transaction
  int unsigned ph_idle_len = 1;    // idle cycles before the next read transaction
  int unsigned ph_addr     = 0;    // base address of the transaction
  int unsigned slv_word    = 0;    // words collected so far (rd_words done)
  int unsigned rd_words    = 0;    // words to collect in this read
  int unsigned checks_this = 0;    // 1 when the read of this transaction counts
  logic [RD_W-1:0] rd_data_v = '0; // collected reply data (word 0 at the lsb)
  logic [RD_W-1:0] rd_next     = '0; // replica of rd_data_v including the collection of the current check interval

  int unsigned rd_checks_passed = 0;
  int unsigned errors           = 0;
  int unsigned cyc_total        = 0;

  task automatic tb_error(input string msg);
    errors   <= errors + 1;
    $display("Error at %0t (cyc %0d, ph %0d): %s", $time, cyc_total, ph_cnt, msg);
  endtask

  // start a read transaction (replica of ramface_sim_rqst_rd, the request of
  // cycle 0 is registered by this posedge, like the VHDL drives it before
  // the first cyc())
  task automatic start_rd(input int unsigned addr_i, input int unsigned rd_w_bits, input int unsigned count_v);
    phase      <= PH_RD;
    ph_cnt     <= 0;
    slv_word   <= 0;
    ph_rd_cycs <= sksv_basic_pkg::ceil_div(rd_w_bits, RAMFACE_DATA_W);
    ph_len     <= sksv_basic_pkg::ceil_div(rd_w_bits, RAMFACE_DATA_W) + LATENCY;
    ph_addr    <= addr_i;
    rd_words   <= rd_w_bits / WORD_W;
    checks_this<= count_v;
    rd_data_v  <= '0;
    if (ramface_rply.error) tb_error("Reply is reporting failure");
    ramface_rqst.vld  <= 1'b1;
    ramface_rqst.addr <= RAMFACE_ADDR_W'(addr_i);
    ramface_rqst.wren <= '0;
  endtask

  // start a write transaction (replica of ramface_sim_rqst_wr, first request
  // cycle registered by this posedge)
  task automatic start_wr(input int unsigned addr_i, input logic [RD_W-1:0] slv_i, input int unsigned wr_w_bits);
    phase   <= PH_WR;
    ph_cnt  <= 0;
    ph_len  <= sksv_basic_pkg::ceil_div(wr_w_bits, RAMFACE_DATA_W);
    ph_addr <= addr_i;
    for (int w = 0; w < RAMFACE_WREN_W; w++) begin
      if ((w*WORD_W) < int'(wr_w_bits)) begin
        ramface_rqst.wren[w] <= 1'b1;
        ramface_rqst.data[w*WORD_W +: WORD_W] <= slv_i[w*WORD_W +: WORD_W];
      end else begin
        ramface_rqst.wren[w] <= 1'b0;
        ramface_rqst.data[w*WORD_W +: WORD_W] <= '0;
      end
    end
    ramface_rqst.vld  <= 1'b1;
    ramface_rqst.addr <= RAMFACE_ADDR_W'(addr_i);
  endtask

  // Pure non blocking sequencer: every value is sampled at the posedge with
  // the value of the previous cycle (preponed semantics), like the VHDL
  // p_ctrl which drives the request before cyc() and checks the reply of
  // cycle c after the posedges of the cycles before it.
  // the sequencer runs on the negedge: between two posedges all device
  // registers are settled, so sampling the reply and driving the request has
  // exactly the same timing as the VHDL p_ctrl (which checks the reply of
  // cycle c after the posedge of the cycle c, in the same clock interval
  // where it drives the request of the cycle c+1)
  always_ff @(negedge clk) begin
    if (!rst_n_i) begin
      // reset values of the sequencer (replica of the VHDL signal/variable
      // initial values: ramface_ce '1, rqst invalid, counters zero)
      phase           <= PH_IDLE;
      ph_cnt          <= 0;
      ph_len          <= 0;
      ph_rd_cycs      <= 0;
      ph_idle_len     <= 1;
      ph_addr         <= 0;
      slv_word        <= 0;
      rd_words        <= 0;
      checks_this     <= 0;
      rd_data_v       <= '0;

      rd_checks_passed<= 0;
      errors          <= 0;
      cyc_total       <= 0;
      ramface_rqst     <= '0;
    end else if (ramface_ce) begin
      int unsigned cyc_next;
      cyc_next = cyc_total + 1;
      cyc_total <= cyc_next;

      unique case (phase)

        PH_IDLE: begin
          // p_ctrl: `cyc` before the first transaction and
          // `for idx in 0 to 10 loop cyc` between the transactions: the
          // number of idle cycles is set by ph_idle_len, the next transaction
          // registers its first request cycle with the last idle cycle
          if ((ph_cnt+1) >= ph_idle_len) begin
            start_rd(BASE_ADDR_REGS_K, K_RD_W, 1);
          end else begin
            ph_cnt     <= ph_cnt + 1;
            ramface_rqst.vld <= 1'b0;
          end
        end

        PH_RD: begin
          // reply check of the cycle ph_cnt+1: this block runs between the
          // posedges, the request of the cycle ph_cnt+1 is driven now (for
          // the next posedge), the reply of the request of the cycle
          // ph_cnt+1-LATENCY comes with the posedge before this point. The
          // last cycle of the read transaction is only an invalid request
          // drain cycle, the VHDL ramface_sim_rqst_rd has already checked all
          // replies before its final cyc().
          if ((ph_cnt+1) >= LATENCY && (ph_cnt+1) < ph_len) begin
            if (!ramface_rply.vld) tb_error("Reply did not come at expected time");
            begin
              int unsigned sw;
              sw = slv_word;
              rd_next = rd_data_v;
              for (int w = 0; w < RAMFACE_WREN_W; w++) begin
                if (sw < rd_words) begin
                  rd_next[sw*WORD_W +: WORD_W] = ramface_rply.data[w*WORD_W +: WORD_W];
                  sw++;
                end
              end
              rd_data_v <= rd_next;
              slv_word <= sw;
            end
          end else begin
            if (ramface_rply.vld) tb_error("Reply came at unexpected time");
          end

          if ((ph_cnt+1) >= ph_len) begin
            // end of the read transaction: verify the collected data
            if (checks_this != 0) begin
              // rd_words*WORD_W == K_RD_W for the k read
              if (rd_next[K_RD_W-1:0] == K_DATA_SLV) rd_checks_passed <= rd_checks_passed + 1;
              else begin tb_error("K data error");
                $display("got  k[63:0]=%h exp=%h", rd_next[63:0], K_DATA_SLV[63:0]);
                $display("got  k[543:512]=%h exp=%h", rd_next[K_RD_W-1 -: 32], K_DATA_SLV[K_RD_W-1 -: 32]);
              end
            end else begin
              if (rd_next[RW_RD_W-1:0] == RW_DATA_SLV) rd_checks_passed <= rd_checks_passed + 1;
              else begin tb_error("RW data error");
                $display("got rw[63:0]=%h exp=%h", rd_next[63:0], RW_DATA_SLV[63:0]);
                $display("got rw[1023:960]=%h exp=%h", rd_next[RW_RD_W-1 -: 64], RW_DATA_SLV[RW_RD_W-1 -: 64]);
              end
            end
            if (((rd_checks_passed+1) % 10) == 0)
              $display("passed %0d checks", rd_checks_passed+1);
            if (checks_this != 0) begin
              // p_ctrl: the write follows the k read without an idle cycle
              // in between: its first request cycle is registered now
              start_wr(BASE_ADDR_REGS_RW, RD_W'(RW_DATA_SLV), RW_RD_W);
            end else begin
              phase       <= PH_IDLE;
              ph_cnt      <= 0;
              ph_idle_len <= 11;
              ramface_rqst.vld <= 1'b0;
            end
          end else begin
            ph_cnt <= ph_cnt + 1;
            if ((ph_cnt+1) < ph_rd_cycs) begin
              ramface_rqst.vld  <= 1'b1;
              ramface_rqst.addr <= RAMFACE_ADDR_W'(ph_addr + ph_cnt+1);
            end else begin
              ramface_rqst.vld  <= 1'b0;
              ramface_rqst.addr <= '0;
            end
          end
        end

        PH_WR: begin
          if ((ph_cnt+1) >= ph_len) begin
            // p_ctrl: read back what was written, without an idle cycle:
            // the first read request cycle is registered with this posedge
            start_rd(BASE_ADDR_REGS_RW, RW_RD_W, 0);
          end else begin
            ph_cnt <= ph_cnt + 1;
            ramface_rqst.vld  <= 1'b1;
            ramface_rqst.addr <= RAMFACE_ADDR_W'(ph_addr + ph_cnt+1);
            for (int w = 0; w < RAMFACE_WREN_W; w++) begin
              if (((ph_cnt+1)*RAMFACE_WREN_W + w) < int'(RW_RD_W/WORD_W)) begin
                ramface_rqst.wren[w] <= 1'b1;
                ramface_rqst.data[w*WORD_W +: WORD_W]
                  <= RW_DATA_SLV[(((ph_cnt+1))*RAMFACE_WREN_W + w)*WORD_W +: WORD_W];
              end else begin
                ramface_rqst.wren[w] <= 1'b0;
                ramface_rqst.data[w*WORD_W +: WORD_W] <= '0;
              end
            end
          end
        end

      endcase

      if (cyc_next >= CYC_STOP) begin
        if (errors != 0) $display("FAILED with %0d errors", errors);
        else             $display("PASSED with %0d checks", rd_checks_passed);
        $finish;
      end
    end
  end

  // -------------------------------------------------------------------------
  // devices under test
  // -------------------------------------------------------------------------
  sksv_ramface_regs_k #(
    .BASE_ADDR      (BASE_ADDR_REGS_K),
    .RAMFACE_ADDR_W  (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W  (RAMFACE_DATA_W),
    .RAMFACE_WREN_W  (RAMFACE_WREN_W),
    .RAMFACE_LATENCY (REGS_LATENCY),
    .REGS_DATA_W    (REGS_DATA_W),
    .REGS_LEN       (REGS_K_LEN),
    .REGS_K_FLAT    (K_DATA_SLV)
  ) i_ramface_regs_k (
    .clk_i          (clk),
    .ramface_ce_i    (ramface_ce),
    .ramface_rqst_i  (ramface_rqst),
    .ramface_rply_o  (ramface_rply_regs_k)
  );

  sksv_ramface_regs_rw #(
    .BASE_ADDR      (BASE_ADDR_REGS_RW),
    .RAMFACE_ADDR_W  (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W  (RAMFACE_DATA_W),
    .RAMFACE_WREN_W  (RAMFACE_WREN_W),
    .REGS_LEN       (REGS_RW_LEN),
    .REGS_DATA_W    (REGS_DATA_W),
    .RAMFACE_LATENCY (REGS_LATENCY)
  ) i_ramface_regs_rw (
    .clk_i          (clk),
    .ramface_ce_i    (ramface_ce),
    .ramface_rqst_i  (ramface_rqst),
    .ramface_rply_o  (ramface_rply_regs_rw),
    .regs_wr_wren_o (regs_wr_wren),
    .regs_wr_data_o (regs_wr_data),
    .regs_rd_data_i (regs_rd_data)
  );

  ramface_rply_t wrkr_rply [0:1];
  assign wrkr_rply = '{ramface_rply_regs_k, ramface_rply_regs_rw}; // index 0 = k, index 1 = rw

  sksv_ramface_rply_combine #(
    .RAMFACE_DATA_W  (RAMFACE_DATA_W),
    .WRKR_LEN       (2),
    .LATENCY        (RPLY_COMBINE_LATENCY)
  ) i_ramface_rply_combine (
    .clk_i          (clk),
    .ce_i           (ramface_ce),
    .wrkr_rply_i    (wrkr_rply),
    .mstr_rply_o    (ramface_rply)
  );

endmodule

`default_nettype wire
