// tb_ram_2port_simple.sv
//  Testbench of sksv_ram_2port_simple (fw/lib/sv/ram/ram_2port_simple.sv) for
//  simulation with verilator, run by tb_main.cpp (the clock and the reset are
//  the inputs, like tb_ramface_regs).
//
//  Four instances cover the resolution matrix of the wrapper:
//    a : 256 x 32, RAM_STYLE DISTRIBUTED, no rd_data_ce_i  (latency 1)
//    b : 256 x 32 write with byte writes, 64 x 128 wide read (ratio 4),
//        RAM_STYLE BLOCK, no rd_data_ce_i                  (latency 2)
//    c : 64 x 32, RAM_STYLE DISTRIBUTED, USE_RD_DATA_CE (emulated with the
//        output fifo), CDC_FALSE_PATH                      (latency 1 + fifo)
//    d : 256 x 32, RAM_STYLE BLOCK, USE_RD_DATA_CE (the native regceb of the
//        xpm, a result while rd_data_ce_i = 0 is lost)     (latency 2)
//
//  Every instance runs the same sequencer:
//    WAIT   : a few idle cycles after the reset
//    FILL   : write every address, one word per cycle
//    RAMP   : read every address, one read per cycle, check every result
//    FILL2  : write again with a new data (b with random byte writes)
//    RNDA/B : random write / read / ce pattern against the shadow memory
//    FINAL  : read every address again, the final content check
//    c only : PAUSE (drain with ce = 1), RRST (assert rd_data_rst_i with no
//             read in flight), POSTRST (expect rd_data_vld_o = 0 and a clean
//             resume)
//
//  The shadow model mirrors the read pipeline of the wrapper cycle by cycle:
//  the inputs shown at the negedge c are the levels the posedge c consumes
//  (the sequencer drives them with non blocking assignments at the negedge
//  c-1), so the result of a read consumed at the posedge c is shown by the
//  outputs at the negedge c + the latency - 1, and the read of the same cycle
//  as a write of the same address sees the value before the write (the
//  read_first of the xpm WRITE_MODE_B).

`default_nettype none

module tb_ram_2port_simple
  import ram_pkg::*; (
  // driven by tb_main.cpp with a 1 ns period
  input wire logic clk_i,
  input wire logic rst_n_i
);

  localparam int RND_LEN_A = 600;
  localparam int RND_LEN_B = 900;
  localparam int CYC_STOP  = 4000;

  typedef enum bit [3:0] {
    ST_WAIT, ST_FILL, ST_RAMP, ST_FILL2, ST_RNDA,
    ST_PAUSE, ST_RRST, ST_POSTRST,           // the rd_data_rst_i test of dut c
    ST_RNDB, ST_FINAL, ST_DONE
  } phase_t;

  // -------------------------------------------------------------------------
  // dut a : 256 x 32 distributed, dut b : 256 x 32 byte writable with a
  // 64 x 128 wide read from a block ram, dut c : 64 x 32 distributed with the
  // clock enable by the output fifo, dut d : 256 x 32 block with the native
  // clock enable
  // -------------------------------------------------------------------------
  logic         wr_en_a, wr_wren_a;
  logic [7:0]   wr_addr_a;
  logic [31:0]  wr_data_a;
  logic         rd_en_a, rd_rst_a, rd_ce_a;
  logic [7:0]   rd_addr_a;
  logic         rd_vld_a;
  logic [31:0]  rd_data_a;

  logic         wr_en_b;
  logic [3:0]   wr_wren_b;
  logic [7:0]   wr_addr_b;
  logic [31:0]  wr_data_b;
  logic         rd_en_b, rd_rst_b, rd_ce_b;
  logic [5:0]   rd_addr_b;
  logic         rd_vld_b;
  logic [127:0] rd_data_b;

  logic         wr_en_c, wr_wren_c;
  logic [5:0]   wr_addr_c;
  logic [31:0]  wr_data_c;
  logic         rd_en_c, rd_rst_c, rd_ce_c;
  logic [5:0]   rd_addr_c;
  logic         rd_vld_c;
  logic [31:0]  rd_data_c;

  logic         wr_en_d, wr_wren_d;
  logic [7:0]   wr_addr_d;
  logic [31:0]  wr_data_d;
  logic         rd_en_d, rd_rst_d, rd_ce_d;
  logic [7:0]   rd_addr_d;
  logic         rd_vld_d;
  logic [31:0]  rd_data_d;

  sksv_ram_2port_simple #(
    .WR_ADDR_W (8), .WR_DATA_W (32), .WR_WORD_W (32),
    .RD_ADDR_W (8), .RD_DATA_W (32),
    .RAM_STYLE (ram_pkg::DISTRIBUTED)
  ) i_ram_a (
    .wr_clk_i (clk_i), .wr_en_i (wr_en_a), .wr_addr_i (wr_addr_a),
    .wr_wren_i (wr_wren_a), .wr_data_i (wr_data_a),
    .rd_clk_i (clk_i), .rd_en_i (rd_en_a), .rd_addr_i (rd_addr_a),
    .rd_data_rst_i (rd_rst_a), .rd_data_ce_i (rd_ce_a),
    .rd_data_vld_o (rd_vld_a), .rd_data_o (rd_data_a)
  );

  sksv_ram_2port_simple #(
    .WR_ADDR_W (8), .WR_DATA_W (32), .WR_WORD_W (8),
    .RD_ADDR_W (6), .RD_DATA_W (128),
    .RAM_STYLE (ram_pkg::BLOCK)
  ) i_ram_b (
    .wr_clk_i (clk_i), .wr_en_i (wr_en_b), .wr_addr_i (wr_addr_b),
    .wr_wren_i (wr_wren_b), .wr_data_i (wr_data_b),
    .rd_clk_i (clk_i), .rd_en_i (rd_en_b), .rd_addr_i (rd_addr_b),
    .rd_data_rst_i (rd_rst_b), .rd_data_ce_i (rd_ce_b),
    .rd_data_vld_o (rd_vld_b), .rd_data_o (rd_data_b)
  );

  sksv_ram_2port_simple #(
    .WR_ADDR_W (6), .WR_DATA_W (32), .WR_WORD_W (32),
    .RD_ADDR_W (6), .RD_DATA_W (32),
    .USE_RD_DATA_CE (1), .CDC_FALSE_PATH (1),
    .RAM_STYLE (ram_pkg::DISTRIBUTED)
  ) i_ram_c (
    .wr_clk_i (clk_i), .wr_en_i (wr_en_c), .wr_addr_i (wr_addr_c),
    .wr_wren_i (wr_wren_c), .wr_data_i (wr_data_c),
    .rd_clk_i (clk_i), .rd_en_i (rd_en_c), .rd_addr_i (rd_addr_c),
    .rd_data_rst_i (rd_rst_c), .rd_data_ce_i (rd_ce_c),
    .rd_data_vld_o (rd_vld_c), .rd_data_o (rd_data_c)
  );

  sksv_ram_2port_simple #(
    .WR_ADDR_W (8), .WR_DATA_W (32), .WR_WORD_W (32),
    .RD_ADDR_W (8), .RD_DATA_W (32),
    .USE_RD_DATA_CE (1),
    .RAM_STYLE (ram_pkg::BLOCK)
  ) i_ram_d (
    .wr_clk_i (clk_i), .wr_en_i (wr_en_d), .wr_addr_i (wr_addr_d),
    .wr_wren_i (wr_wren_d), .wr_data_i (wr_data_d),
    .rd_clk_i (clk_i), .rd_en_i (rd_en_d), .rd_addr_i (rd_addr_d),
    .rd_data_rst_i (rd_rst_d), .rd_data_ce_i (rd_ce_d),
    .rd_data_vld_o (rd_vld_d), .rd_data_o (rd_data_d)
  );

  // -------------------------------------------------------------------------
  // the shadow memories and the read pipelines
  // -------------------------------------------------------------------------
  logic [31:0]  mem_a [0:255];
  logic [31:0]  mem_b [0:255];
  logic [31:0]  mem_c [0:63];
  logic [31:0]  mem_d [0:255];

  // the expected result of the reads consumed one cycle before (the latency 2
  // of the block rams: the result shown at the negedge c belongs to the read
  // consumed at the posedge c-1)
  logic         v1_b = 1'b0;
  logic [127:0] d1_b = '0;
  logic         v1_d = 1'b0;
  logic [31:0]  d1_d = '0;

  // dut c : the backlog queue of the output fifo (the results pushed with the
  // arrival cycle, popped by rd_data_ce_i), with the outputs of the cycle
  // before (the word popped by the posedge c is the one shown at c-1)
  logic [31:0]  q_c [$];
  logic         vld_p_c = 1'b0;
  logic [31:0]  data_p_c = '0;
  // the push pipeline of the output fifo: the read of the posedge c shows its
  // raw result at the same negedge c (the z_vld pipeline of the wrapper), the
  // fifo consumes it at the posedge c+1 and presents it at c+2 (measured
  // latency of the xpm fwft mode: a push consumed at c shows dst_en at c+2)
  logic         pr1_c = 1'b0, pr2_c = 1'b0;
  logic [31:0]  pd1_c = '0, pd2_c = '0;

  // -------------------------------------------------------------------------
  // the sequencers (negedge like tb_ramface_regs: between the two posedges
  // every signal of the xpm has settled)
  // -------------------------------------------------------------------------
  phase_t ph_a = ST_WAIT, ph_b = ST_WAIT, ph_c = ST_WAIT, ph_d = ST_WAIT;
  int     cnt_a = 0,      cnt_b = 0,      cnt_c = 0,      cnt_d = 0;
  int     lfsr_a = 32'h1234_5678, lfsr_b = 32'hACE1_F00D;
  int     lfsr_c = 32'hDEAD_BEEF, lfsr_d = 32'h0FF1_C1A3;
  int     seq_a = 0,      seq_b = 0,      seq_c = 0,      seq_d = 0;

  localparam logic [7:0] TAG_A = 8'hA5, TAG_B = 8'hB5, TAG_C = 8'hC5, TAG_D = 8'hD5;

  int errors = 0;
  int checks = 0;
  int cyc    = 0;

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

  // the expected rd_data_vld_o of the latency 1 rams: the read consumed by
  // the posedge c shows its result at the same negedge c
  always_ff @(negedge clk_i) begin
    if (!rst_n_i) begin
      ph_a <= ST_WAIT; ph_b <= ST_WAIT; ph_c <= ST_WAIT; ph_d <= ST_WAIT;
      cnt_a <= 0; cnt_b <= 0; cnt_c <= 0; cnt_d <= 0;
      wr_en_a <= 0; wr_addr_a <= 0; wr_wren_a <= 1; wr_data_a <= 0;
      wr_en_b <= 0; wr_addr_b <= 0; wr_wren_b <= '1; wr_data_b <= 0;
      wr_en_c <= 0; wr_addr_c <= 0; wr_wren_c <= 1; wr_data_c <= 0;
      wr_en_d <= 0; wr_addr_d <= 0; wr_wren_d <= 1; wr_data_d <= 0;
      rd_en_a <= 0; rd_addr_a <= 0; rd_rst_a <= 1; rd_ce_a <= 1;
      rd_en_b <= 0; rd_addr_b <= 0; rd_rst_b <= 1; rd_ce_b <= 1;
      rd_en_c <= 0; rd_addr_c <= 0; rd_rst_c <= 1; rd_ce_c <= 1;
      rd_en_d <= 0; rd_addr_d <= 0; rd_rst_d <= 1; rd_ce_d <= 1;
      v1_b <= 0; d1_b <= '0; v1_d <= 0; d1_d <= '0;
      q_c = {}; vld_p_c = 0; data_p_c = '0; pr1_c = 0; pr2_c = 0; pd1_c = '0; pd2_c = '0;
    end else begin
      logic [31:0]  snap_a, snap_c, snap_d;
      logic [127:0] snap_b;

      cyc++;

      // the snapshot of the reads consumed by the posedge c (the value of the
      // memory before the write of the same cycle: the read_first of the xpm)
      snap_a = mem_a[rd_addr_a];
      snap_b = {mem_b[{rd_addr_b, 2'd3}], mem_b[{rd_addr_b, 2'd2}],
                mem_b[{rd_addr_b, 2'd1}], mem_b[{rd_addr_b, 2'd0}]};
      snap_c = mem_c[rd_addr_c];
      snap_d = mem_d[rd_addr_d];

      // -------------------------------------------------------------------------
      // dut a : the latency 1, the result of the read consumed now
      // -------------------------------------------------------------------------
      checks++;
      if (rd_vld_a !== rd_en_a)
        tb_error($sformatf("a: rd_data_vld_o = %0b with rd_en_i = %0b", rd_vld_a, rd_en_a));
      else if (rd_en_a) begin
        checks++;
        if (rd_data_a !== snap_a)
          tb_error($sformatf("a: read data %h, expected %h at the address %0d", rd_data_a, snap_a, rd_addr_a));
      end

      // -------------------------------------------------------------------------
      // dut b : the latency 2 pipeline
      // -------------------------------------------------------------------------
      checks++;
      if (rd_vld_b !== v1_b)
        tb_error($sformatf("b: rd_data_vld_o = %0b, expected %0b", rd_vld_b, v1_b));
      else if (v1_b) begin
        checks++;
        if (rd_data_b !== d1_b)
          tb_error($sformatf("b: read data %h, expected %h at the address %0d", rd_data_b, d1_b, rd_addr_b));
      end
      v1_b <= rd_en_b;
      d1_b <= snap_b;

      // -------------------------------------------------------------------------
      // dut d : the latency 2 with the native regceb, the result of a cycle
      // with rd_data_ce_i = 0 is lost
      // -------------------------------------------------------------------------
      checks++;
      if (rd_vld_d !== (v1_d && rd_ce_d))
        tb_error($sformatf("d: rd_data_vld_o = %0b with the result %0b and rd_data_ce_i = %0b", rd_vld_d, v1_d, rd_ce_d));
      else if (v1_d && rd_ce_d) begin
        checks++;
        if (rd_data_d !== d1_d)
          tb_error($sformatf("d: read data %h, expected %h at the address %0d", rd_data_d, d1_d, rd_addr_d));
      end
      v1_d <= rd_en_d;
      d1_d <= snap_d;

      // -------------------------------------------------------------------------
      // dut c : the pop of the output fifo by rd_data_ce_i (the popped word is
      // the one shown by the outputs of the cycle before), then the result of
      // this cycle joins the backlog for the next one
      // -------------------------------------------------------------------------
      if (rd_ce_c && vld_p_c) begin
        if (q_c.size() == 0) tb_error("c: pop of an empty backlog queue");
        else begin
          checks++;
          if (data_p_c !== q_c[0])
            tb_error($sformatf("c: popped %h, expected %h", data_p_c, q_c[0]));
          q_c.pop_front();
        end
      end
      if (rd_rst_c) q_c = {};
      checks++;
      if (rd_vld_c !== (q_c.size() != 0))
        tb_error($sformatf("c: rd_data_vld_o = %0b with a backlog of %0d", rd_vld_c, q_c.size()));
      // the raw result of two cycles before joins the backlog (the push of
      // the output fifo is visible one cycle after its consumption)
      if (pr2_c) q_c.push_back(pd2_c);
      if (q_c.size() > 13)
        tb_error($sformatf("c: the backlog of the output fifo grew to %0d", q_c.size()));
      pr2_c = pr1_c && !rd_rst_c;   // the reset drops the result in flight
      pd2_c = pd1_c;
      pr1_c = rd_en_c && !rd_rst_c;
      pd1_c = snap_c;
      vld_p_c  = rd_vld_c;
      data_p_c = rd_data_c;

      // the writes of the posedge c join the shadow memories after the read
      // snapshots of the same cycle (the read_first)
      if (wr_en_a) mem_a[wr_addr_a] = wr_data_a;
      if (wr_en_b)
        for (int lane = 0; lane < 4; lane++)
          if (wr_wren_b[lane]) mem_b[wr_addr_b][lane*8 +: 8] = wr_data_b[lane*8 +: 8];
      if (wr_en_c) mem_c[wr_addr_c] = wr_data_c;
      if (wr_en_d) mem_d[wr_addr_d] = wr_data_d;

      // -------------------------------------------------------------------------
      // the sequencers (the defaults first, the phases of the instance drive
      // over them)
      // -------------------------------------------------------------------------
      wr_en_a <= 1'b0; wr_wren_a <= 1'b1; rd_en_a <= 1'b0; rd_rst_a <= 1'b0; rd_ce_a <= 1'b1;
      wr_en_b <= 1'b0; wr_wren_b <= 4'hF; rd_en_b <= 1'b0; rd_rst_b <= 1'b0; rd_ce_b <= 1'b1;
      wr_en_c <= 1'b0; wr_wren_c <= 1'b1; rd_en_c <= 1'b0; rd_ce_c <= 1'b1;
      wr_en_d <= 1'b0; wr_wren_d <= 1'b1; rd_en_d <= 1'b0; rd_rst_d <= 1'b0; rd_ce_d <= 1'b1;

      case (ph_a)
        ST_WAIT: if (cnt_a+1 >= 4) begin ph_a <= ST_FILL; cnt_a <= 0; end else cnt_a <= cnt_a+1;
        ST_FILL: begin
          wr_en_a <= 1'b1; wr_addr_a <= 8'(cnt_a);
          wr_data_a <= {TAG_A, 8'(cnt_a), 16'(seq_a)}; seq_a = seq_a + 1;
          if (cnt_a+1 >= 256) begin ph_a <= ST_RAMP; cnt_a <= 0; end else cnt_a <= cnt_a+1;
        end
        ST_RAMP, ST_FINAL: begin
          if (cnt_a < 256) begin rd_en_a <= 1'b1; rd_addr_a <= 8'(cnt_a); end
          if (cnt_a+1 >= 256+8) begin
            if (ph_a == ST_RAMP) begin ph_a <= ST_FILL2; cnt_a <= 0; end
            else                  begin ph_a <= ST_DONE;  cnt_a <= 0; end
          end else cnt_a <= cnt_a+1;
        end
        ST_FILL2: begin
          wr_en_a <= 1'b1; wr_addr_a <= 8'(cnt_a);
          wr_data_a <= {TAG_A, 8'(cnt_a), 16'(seq_a)}; seq_a = seq_a + 1;
          if (cnt_a+1 >= 256) begin ph_a <= ST_RNDA; cnt_a <= 0; end else cnt_a <= cnt_a+1;
        end
        ST_RNDA: begin
          wr_en_a  <= !lfsr_a[2];
          wr_addr_a <= 8'(lfsr_a[11:4]);
          wr_data_a <= {TAG_A, 8'(lfsr_a[11:4]), 16'(seq_a)}; seq_a = seq_a + 1;
          rd_en_a  <= !lfsr_a[5] && !lfsr_a[9];
          rd_addr_a <= 8'(lfsr_a[11:4]);
          if (cnt_a+1 >= RND_LEN_A) begin ph_a <= ST_RNDB; cnt_a <= 0; end else cnt_a <= cnt_a+1;
        end
        ST_RNDB: begin
          wr_en_a  <= !lfsr_a[2];
          wr_addr_a <= 8'(lfsr_a[11:4]);
          wr_data_a <= {TAG_A, 8'(lfsr_a[11:4]), 16'(seq_a)}; seq_a = seq_a + 1;
          rd_en_a  <= !lfsr_a[5] && !lfsr_a[9];
          rd_addr_a <= 8'(lfsr_a[11:4]);
          if (cnt_a+1 >= RND_LEN_B) begin ph_a <= ST_FINAL; cnt_a <= 0; end else cnt_a <= cnt_a+1;
        end
        default: ;
      endcase

      case (ph_b)
        ST_WAIT: if (cnt_b+1 >= 4) begin ph_b <= ST_FILL; cnt_b <= 0; end else cnt_b <= cnt_b+1;
        ST_FILL: begin
          wr_en_b <= 1'b1; wr_addr_b <= 8'(cnt_b); wr_wren_b <= 4'hF;
          wr_data_b <= {TAG_B, 8'(cnt_b), 16'(seq_b)}; seq_b = seq_b + 1;
          if (cnt_b+1 >= 256) begin ph_b <= ST_RAMP; cnt_b <= 0; end else cnt_b <= cnt_b+1;
        end
        ST_RAMP, ST_FINAL: begin
          if (cnt_b < 256) begin rd_en_b <= 1'b1; rd_addr_b <= 6'(cnt_b); end
          if (cnt_b+1 >= 256+8) begin
            if (ph_b == ST_RAMP) begin ph_b <= ST_FILL2; cnt_b <= 0; end
            else                  begin ph_b <= ST_DONE;  cnt_b <= 0; end
          end else cnt_b <= cnt_b+1;
        end
        ST_FILL2: begin
          wr_en_b <= 1'b1; wr_addr_b <= 8'(cnt_b);
          wr_wren_b <= {lfsr_b[3], lfsr_b[2], lfsr_b[1], lfsr_b[0]};
          wr_data_b <= {TAG_B, 8'(cnt_b), 16'(seq_b)}; seq_b = seq_b + 1;
          if (cnt_b+1 >= 256) begin ph_b <= ST_RNDA; cnt_b <= 0; end else cnt_b <= cnt_b+1;
        end
        ST_RNDA: begin
          wr_en_b  <= !lfsr_b[2];
          wr_addr_b <= 8'(lfsr_b[11:4]);
          wr_wren_b <= {lfsr_b[6], lfsr_b[5], lfsr_b[4], lfsr_b[3]};
          wr_data_b <= {TAG_B, 8'(lfsr_b[11:4]), 16'(seq_b)}; seq_b = seq_b + 1;
          rd_en_b  <= !lfsr_b[9] && !lfsr_b[13];
          rd_addr_b <= 6'(lfsr_b[11:4]);
          if (cnt_b+1 >= RND_LEN_A) begin ph_b <= ST_RNDB; cnt_b <= 0; end else cnt_b <= cnt_b+1;
        end
        ST_RNDB: begin
          wr_en_b  <= !lfsr_b[2];
          wr_addr_b <= 8'(lfsr_b[11:4]);
          wr_wren_b <= {lfsr_b[6], lfsr_b[5], lfsr_b[4], lfsr_b[3]};
          wr_data_b <= {TAG_B, 8'(lfsr_b[11:4]), 16'(seq_b)}; seq_b = seq_b + 1;
          rd_en_b  <= !lfsr_b[9] && !lfsr_b[13];
          rd_addr_b <= 6'(lfsr_b[11:4]);
          if (cnt_b+1 >= RND_LEN_B) begin ph_b <= ST_FINAL; cnt_b <= 0; end else cnt_b <= cnt_b+1;
        end
        default: ;
      endcase

      // dut c : the same sequencer with the rd_data_rst_i phases (RND_LEN_A
      // of the random before the pause, the rest after, so the total length
      // of the random matches the other instances)
      rd_rst_c <= (ph_c == ST_RRST) ? 1'b1 : 1'b0;
      case (ph_c)
        ST_WAIT: if (cnt_c+1 >= 4) begin ph_c <= ST_FILL; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        ST_FILL: begin
          wr_en_c <= 1'b1; wr_addr_c <= 6'(cnt_c);
          wr_data_c <= {TAG_C, 8'(cnt_c), 16'(seq_c)}; seq_c = seq_c + 1;
          if (cnt_c+1 >= 64) begin ph_c <= ST_RAMP; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        end
        ST_RAMP, ST_FINAL: begin
          if (cnt_c < 64) begin rd_en_c <= 1'b1; rd_addr_c <= 6'(cnt_c); end
          if (cnt_c+1 >= 64+8) begin
            if (ph_c == ST_RAMP) begin ph_c <= ST_FILL2; cnt_c <= 0; end
            else                  begin ph_c <= ST_DONE;  cnt_c <= 0; end
          end else cnt_c <= cnt_c+1;
        end
        ST_FILL2: begin
          wr_en_c <= 1'b1; wr_addr_c <= 6'(cnt_c);
          wr_data_c <= {TAG_C, 8'(cnt_c), 16'(seq_c)}; seq_c = seq_c + 1;
          if (cnt_c+1 >= 64) begin ph_c <= ST_RNDA; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        end
        ST_RNDA: begin
          wr_en_c  <= !lfsr_c[2];
          wr_addr_c <= 6'(lfsr_c[9:4]);
          wr_data_c <= {TAG_C, 8'(lfsr_c[9:4]), 16'(seq_c)}; seq_c = seq_c + 1;
          rd_en_c  <= !lfsr_c[5] && !lfsr_c[11];
          rd_addr_c <= 6'(lfsr_c[9:4]);
          rd_ce_c  <= !lfsr_c[0] || (q_c.size() > 6);
          if (cnt_c+1 >= RND_LEN_A-300) begin ph_c <= ST_PAUSE; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        end
        ST_PAUSE: begin
          rd_ce_c <= 1'b1; // drain the backlog before the reset
          if (cnt_c >= 10) begin
            checks++;
            if (q_c.size() != 0) tb_error($sformatf("c: the backlog of %0d did not drain during the pause", q_c.size()));
            ph_c <= ST_RRST; cnt_c <= 0;
          end else cnt_c <= cnt_c+1;
        end
        ST_RRST: begin
          if (cnt_c+1 >= 2) begin ph_c <= ST_POSTRST; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        end
        ST_POSTRST: begin
          // the xpm fifo behind the emulation leaves the reset after a few
          // cycles of rd_data_rst_i = 0, the pause of the reads covers them
          rd_ce_c <= 1'b1;
          if (cnt_c+1 >= 12) begin ph_c <= ST_RNDB; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        end
        ST_RNDB: begin
          wr_en_c  <= !lfsr_c[2];
          wr_addr_c <= 6'(lfsr_c[9:4]);
          wr_data_c <= {TAG_C, 8'(lfsr_c[9:4]), 16'(seq_c)}; seq_c = seq_c + 1;
          rd_en_c  <= !lfsr_c[5] && !lfsr_c[11];
          rd_addr_c <= 6'(lfsr_c[9:4]);
          rd_ce_c  <= !lfsr_c[0] || (q_c.size() > 6);
          if (cnt_c+1 >= RND_LEN_B+300) begin ph_c <= ST_FINAL; cnt_c <= 0; end else cnt_c <= cnt_c+1;
        end
        default: ;
      endcase

      case (ph_d)
        ST_WAIT: if (cnt_d+1 >= 4) begin ph_d <= ST_FILL; cnt_d <= 0; end else cnt_d <= cnt_d+1;
        ST_FILL: begin
          wr_en_d <= 1'b1; wr_addr_d <= 8'(cnt_d);
          wr_data_d <= {TAG_D, 8'(cnt_d), 16'(seq_d)}; seq_d = seq_d + 1;
          if (cnt_d+1 >= 256) begin ph_d <= ST_RAMP; cnt_d <= 0; end else cnt_d <= cnt_d+1;
        end
        ST_RAMP, ST_FINAL: begin
          if (cnt_d < 256) begin rd_en_d <= 1'b1; rd_addr_d <= 8'(cnt_d); end
          if (cnt_d+1 >= 256+8) begin
            if (ph_d == ST_RAMP) begin ph_d <= ST_FILL2; cnt_d <= 0; end
            else                  begin ph_d <= ST_DONE;  cnt_d <= 0; end
          end else cnt_d <= cnt_d+1;
        end
        ST_FILL2: begin
          wr_en_d <= 1'b1; wr_addr_d <= 8'(cnt_d);
          wr_data_d <= {TAG_D, 8'(cnt_d), 16'(seq_d)}; seq_d = seq_d + 1;
          if (cnt_d+1 >= 256) begin ph_d <= ST_RNDA; cnt_d <= 0; end else cnt_d <= cnt_d+1;
        end
        ST_RNDA: begin
          wr_en_d  <= !lfsr_d[2];
          wr_addr_d <= 8'(lfsr_d[11:4]);
          wr_data_d <= {TAG_D, 8'(lfsr_d[11:4]), 16'(seq_d)}; seq_d = seq_d + 1;
          rd_en_d  <= !lfsr_d[5] && !lfsr_d[9];
          rd_addr_d <= 8'(lfsr_d[11:4]);
          rd_ce_d  <= !lfsr_d[0];
          if (cnt_d+1 >= RND_LEN_A) begin ph_d <= ST_RNDB; cnt_d <= 0; end else cnt_d <= cnt_d+1;
        end
        ST_RNDB: begin
          wr_en_d  <= !lfsr_d[2];
          wr_addr_d <= 8'(lfsr_d[11:4]);
          wr_data_d <= {TAG_D, 8'(lfsr_d[11:4]), 16'(seq_d)}; seq_d = seq_d + 1;
          rd_en_d  <= !lfsr_d[5] && !lfsr_d[9];
          rd_addr_d <= 8'(lfsr_d[11:4]);
          rd_ce_d  <= !lfsr_d[0];
          if (cnt_d+1 >= RND_LEN_B) begin ph_d <= ST_FINAL; cnt_d <= 0; end else cnt_d <= cnt_d+1;
        end
        default: ;
      endcase

      lfsr_a = lfsr_step(lfsr_a);
      lfsr_b = lfsr_step(lfsr_b);
      lfsr_c = lfsr_step(lfsr_c);
      lfsr_d = lfsr_step(lfsr_d);

      if (cyc >= CYC_STOP) begin
        if (ph_a != ST_DONE) tb_error($sformatf("a: the run stopped in the phase %0d", ph_a));
        if (ph_b != ST_DONE) tb_error($sformatf("b: the run stopped in the phase %0d", ph_b));
        if (ph_c != ST_DONE) tb_error($sformatf("c: the run stopped in the phase %0d", ph_c));
        if (ph_d != ST_DONE) tb_error($sformatf("d: the run stopped in the phase %0d", ph_d));
        if (errors != 0) $display("FAILED with %0d errors", errors);
        else             $display("PASSED with %0d checks", checks);
        $finish;
      end
    end
  end

endmodule

`default_nettype wire
