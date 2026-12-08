// tb_skmap_module.sv
// System verilog replica of the VHDL testbench tb_skmap_module_basic.vhd
// (fw/tb/vhdl/skmap/tb_skmap_module_basic) for the sksv_skmap_module module, to be
// simulated with Verilator.
//
// It drives the skmap register map exactly like the VHDL p_ctrl process:
//   cyc                                  (1 initial idle cycle)
//   loop:
//     ramface_sim_rqst_rd  HEAD          (unchecked, replica of the VHDL)
//     ramface_sim_rqst_rd  K    + check  (K regs == C01, C02, C03)
//     ramface_sim_rqst_wr  VAR           (write 256, 257, 258)
//     ramface_sim_rqst_rd  VAR  + check  (VAR regs == 256, 257, 258)
//     for idx in 0 to 10 loop cyc        (11 idle cycles)
//
// The reply check / data collection per cycle replicates skhd_ramface_sim_pkg
// (see tb_ramface_regs.sv for the detailed cycle by cycle correspondence). The
// clock is driven externally by tb_main.cpp because the --timing scheduler of
// the installed verilator 5.020 livelocks with the reduction tree of the reply
// combine logic.
//
// Scope: the testbench models the single geometry of the reference VHDL
// tb_skmap_module_basic (RAMFACE_DATA_W = 32, one 32 bit register per ramface
// word). It is not intended to be run with RAMFACE_DATA_W > 32: there the
// reply packs multiple 32 bit registers per ramface word, which the reply
// collection / write driving of this sequencer (and the reference VHDL tb)
// does not handle. The sksv_skmap_module module itself is geometry independent.

`default_nettype none

module tb_skmap_module
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;
  import sksv_skmap_pkg::*; #(
  parameter int unsigned RAMFACE_DATA_W = 32
) (
  input  wire logic clk_i,
  input  wire logic rst_n_i
);

  // -------------------------------------------------------------------------
  // constants (same values as the VHDL testbench)
  // -------------------------------------------------------------------------
  localparam int unsigned RAMFACE_ADDR_W = 16;
  localparam int unsigned RAMFACE_WREN_W = RAMFACE_DATA_W/8;
  localparam int unsigned WORD_W        = RAMFACE_DATA_W / RAMFACE_WREN_W;

  localparam int unsigned BASE_ADDR     = 32'h1000;   // VHDL 16#1000#
  localparam int unsigned REGS_K_LEN    = 3;          // VHDL (16#C01#,16#C02#,16#C03#)
  localparam int unsigned REGS_VAR_LEN  = 3;          // VHDL SKMAP_LEN_VAR = 3
  localparam int unsigned SKMAP_BYTE_ALIGN = 1;       // VHDL SKMAP_BYTE_ALIGN = 1

  // module reply latency = regs latency (2) + reply combine latency of 2 workers (1)
  localparam int unsigned REGS_LATENCY = sksv_ramface_pkg::RAMFACE_REGS_LATENCY;
  localparam int unsigned LATENCY      = REGS_LATENCY + sksv_ramface_pkg::ramface_rply_combine_get_latency(2);

  // byte addresses of the regions (replica of the VHDL TB constants)
  localparam int unsigned BASE_ADDR_REGS_HEAD = BASE_ADDR;
  localparam int unsigned BASE_ADDR_REGS_K    = BASE_ADDR + sksv_skmap_pkg::SKMAP_HEAD_LEN * sksv_skmap_pkg::SKMAP_WORD_BYTES;
  localparam int unsigned BASE_ADDR_REGS_VAR  = BASE_ADDR_REGS_K + REGS_K_LEN * sksv_skmap_pkg::SKMAP_WORD_BYTES;
  // ramface word addresses driven on the bus (the VHDL divides by RAMFACE_WREN_W)
  localparam int unsigned ADDR_HEAD = BASE_ADDR_REGS_HEAD / RAMFACE_WREN_W;
  localparam int unsigned ADDR_K    = BASE_ADDR_REGS_K    / RAMFACE_WREN_W;
  localparam int unsigned ADDR_VAR  = BASE_ADDR_REGS_VAR  / RAMFACE_WREN_W;

  localparam int unsigned HEAD_RD_W = sksv_skmap_pkg::SKMAP_HEAD_W;          // 128
  localparam int unsigned K_RD_W    = REGS_K_LEN   * 32;                // 96
  localparam int unsigned VAR_RD_W  = REGS_VAR_LEN * 32;                // 96
  localparam int unsigned RD_W      = (HEAD_RD_W > K_RD_W) ? (HEAD_RD_W > VAR_RD_W ? HEAD_RD_W : VAR_RD_W)
                                                           : (K_RD_W > VAR_RD_W ? K_RD_W : VAR_RD_W);

  localparam int unsigned CYC_STOP = 1000;

  typedef Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_t;
  typedef Ramface #(RAMFACE_DATA_W)::rply_t                                ramface_rply_t;

  // expected K image: word 0 = C01 at the lsb (to_flat puts element 0 at the lsb)
  function automatic logic [K_RD_W-1:0] build_k_slv();
    logic [K_RD_W-1:0] r; r = '0;
    r[0*32 +: 32] = 32'hC01;
    r[1*32 +: 32] = 32'hC02;
    r[2*32 +: 32] = 32'hC03;
    return r;
  endfunction
  // expected VAR image: regs_var_wr_data_int = (256, 257, 258)
  function automatic logic [VAR_RD_W-1:0] build_var_slv();
    logic [VAR_RD_W-1:0] r; r = '0;
    for (int ii = 0; ii < int'(REGS_VAR_LEN); ii++) r[ii*32 +: 32] = 32'(256+ii);
    return r;
  endfunction
  localparam logic [K_RD_W-1:0]   K_SLV   = build_k_slv();
  localparam logic [VAR_RD_W-1:0] VAR_SLV = build_var_slv();

  // the REGS_K_INT / SKMAP_ID vectors (the k regs values the image must hold)
  localparam logic [REGS_K_LEN*32-1:0] REGS_K_FLAT = {32'hC03, 32'hC02, 32'hC01};
  // the id image: "T%Basic" -> first char at the least significant byte
  localparam logic [sksv_skmap_pkg::SKMAP_ID_W-1:0] SKMAP_ID =
      64'h00_63_69_73_61_42_25_54; // "T%Basic" + NUL

  // -------------------------------------------------------------------------
  // clock and bus
  // -------------------------------------------------------------------------
  logic clk;
  assign clk = clk_i;

  logic         ramface_ce = 1'b1;
  ramface_rqst_t ramface_rqst = '0;
  ramface_rply_t ramface_rply;

  // variable register loopback (replica of p_loopback: regs_var_rd_data <= regs_var_wr_data).
  // The VHDL loopback assigns the data only (ignoring regs_var_wr_wren), so the
  // testbench drives full word writes and never a partial byte write; the byte
  // strobes (regs_var_wr_wren) are captured but not consumed by the loopback.
  localparam int unsigned REGS_WREN_W = 32*RAMFACE_WREN_W/RAMFACE_DATA_W;
  // flat packed vectors (the convention of the system verilog library: flat
  // packed arrays on every signal that is not mapped in a memory component)
  logic [REGS_VAR_LEN*REGS_WREN_W-1:0] regs_var_wr_wren;
  logic [REGS_VAR_LEN*32-1:0]          regs_var_wr_data;
  logic [REGS_VAR_LEN*32-1:0]          regs_var_rd_data;
  assign regs_var_rd_data = regs_var_wr_data;

  // external memory face: EXT_MEM_LEN = 0, the ports are the one dummy
  // element of the empty vec (the zero length vhdl vec), the reply is driven
  // with zeros and the requests are left unconnected
  localparam int unsigned EXT_MEM_VEC_LEN = 1;
  Ramface #(
      sksv_skmap_pkg::skmap_ext_mem_max_data_w(0, 1024'('0), RAMFACE_DATA_W),
      sksv_skmap_pkg::skmap_ext_mem_max_addr_w(0, 1024'('0)),
      sksv_skmap_pkg::skmap_ext_mem_max_data_w(0, 1024'('0), RAMFACE_DATA_W)/8
    )::rqst_t ext_mem_rqst [0:EXT_MEM_VEC_LEN-1];
  logic [EXT_MEM_VEC_LEN-1:0] ext_mem_en_rd;
  logic [EXT_MEM_VEC_LEN-1:0] ext_mem_en_wr;
  Ramface #(sksv_skmap_pkg::skmap_ext_mem_max_data_w(0, 1024'('0), RAMFACE_DATA_W))::rply_t ext_mem_rply [0:EXT_MEM_VEC_LEN-1];
  assign ext_mem_rply[0] = '0;

  sksv_skmap_module #(
    .SKMAP_VERSION     (3),
    .SKMAP_CHECKSUM    (0),
    .SKMAP_ID          (SKMAP_ID),
    .SKMAP_KIDS_LEN    (0),
    .SKMAP_KIDS        ('{default:0}),
    .REGS_K_LEN        (REGS_K_LEN),
    .REGS_K_FLAT       (REGS_K_FLAT),
    .SKMAP_BYTE_ALIGN  (SKMAP_BYTE_ALIGN),
    .EXT_MEM_LEN       (0),
    .REGS_VAR_LEN      (REGS_VAR_LEN),
    .BASE_ADDR         (BASE_ADDR),
    .RAMFACE_ADDR_W     (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W     (RAMFACE_DATA_W),
    .RAMFACE_WREN_W     (RAMFACE_WREN_W),
    .RAMFACE_LATENCY    (LATENCY)
  ) i_sksv_skmap_module (
    .clk_i              (clk),
    .ramface_ce_i        (ramface_ce),
    .ramface_rqst_i      (ramface_rqst),
    .ramface_rply_o      (ramface_rply),
    .vec_ramface_external_mem_rqst_o       (ext_mem_rqst),
    .vec_ramface_external_mem_rqst_en_rd_o (ext_mem_en_rd),
    .vec_ramface_external_mem_rqst_en_wr_o (ext_mem_en_wr),
    .vec_ramface_external_mem_rply_i       (ext_mem_rply),
    .regs_var_wr_wren_o (regs_var_wr_wren),
    .regs_var_wr_data_o (regs_var_wr_data),
    .regs_var_rd_data_i (regs_var_rd_data)
  );

  // -------------------------------------------------------------------------
  // stimulus sequencer (replica of p_ctrl using the skhd_ramface_sim_pkg procs)
  // -------------------------------------------------------------------------
  typedef enum bit [1:0] { PH_IDLE, PH_RD, PH_WR } phase_t;
  typedef enum bit [1:0] { TXN_HEAD, TXN_K, TXN_VAR } txn_t;

  phase_t      phase       = PH_IDLE;
  txn_t        txn_cur     = TXN_HEAD;
  int unsigned ph_cnt      = 0;
  int unsigned ph_len      = 0;
  int unsigned ph_rd_cycs  = 0;
  int unsigned ph_idle_len = 1;
  int unsigned ph_addr     = 0;
  int unsigned slv_word    = 0;
  int unsigned rd_words    = 0;
  int unsigned wr_w_bits   = 0;
  logic [RD_W-1:0] wr_data_v  = '0;
  logic [RD_W-1:0] rd_data_v  = '0;
  logic [RD_W-1:0] rd_next    = '0;

  int unsigned rd_checks_passed = 0;
  int unsigned errors           = 0;
  int unsigned cyc_total        = 0;

  task automatic tb_error(input string msg);
    errors   <= errors + 1;
    $display("Error at %0t (cyc %0d, ph %0d): %s", $time, cyc_total, ph_cnt, msg);
  endtask

  task automatic start_rd(input int unsigned addr_i, input int unsigned rd_w_bits, input txn_t txn);
    phase      <= PH_RD;
    txn_cur    <= txn;
    ph_cnt     <= 0;
    slv_word   <= 0;
    ph_rd_cycs <= sksv_basic_pkg::ceil_div(rd_w_bits, RAMFACE_DATA_W);
    ph_len     <= sksv_basic_pkg::ceil_div(rd_w_bits, RAMFACE_DATA_W) + LATENCY;
    ph_addr    <= addr_i;
    rd_words   <= rd_w_bits / WORD_W;
    rd_data_v  <= '0;
    if (ramface_rply.error) tb_error("Reply is reporting failure");
    ramface_rqst.vld  <= 1'b1;
    ramface_rqst.addr <= RAMFACE_ADDR_W'(addr_i);
    ramface_rqst.wren <= '0;
  endtask

  task automatic start_wr(input int unsigned addr_i, input logic [RD_W-1:0] slv_i, input int unsigned wr_bits);
    phase      <= PH_WR;
    ph_cnt     <= 0;
    ph_len     <= sksv_basic_pkg::ceil_div(wr_bits, RAMFACE_DATA_W);
    ph_addr    <= addr_i;
    wr_w_bits  <= wr_bits;
    wr_data_v  <= slv_i;
    for (int w = 0; w < int'(RAMFACE_WREN_W); w++) begin
      if ((w*WORD_W) < int'(wr_bits)) begin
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

  // the sequencer runs on the negedge: between two posedges all device
  // registers are settled, so the request driving and reply checking have the
  // exact VHDL p_ctrl timing (drive the request of cycle c+1 and check the
  // reply of cycle c in the same clock interval)
  always_ff @(negedge clk) begin
    if (!rst_n_i) begin
      phase           <= PH_IDLE;
      txn_cur         <= TXN_HEAD;
      ph_cnt          <= 0;
      ph_len          <= 0;
      ph_rd_cycs      <= 0;
      ph_idle_len     <= 1;
      ph_addr         <= 0;
      slv_word        <= 0;
      rd_words        <= 0;
      wr_w_bits       <= 0;
      wr_data_v       <= '0;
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
          // p_ctrl: 1 cyc before the first transaction, 11 cyc between them
          if ((ph_cnt+1) >= ph_idle_len) begin
            start_rd(ADDR_HEAD, HEAD_RD_W, TXN_HEAD);
          end else begin
            ph_cnt          <= ph_cnt + 1;
            ramface_rqst.vld <= 1'b0;
          end
        end

        PH_RD: begin
          // reply check of cycle ph_cnt+1 (the last cycle is an invalid
          // request drain cycle with no reply expected, like the VHDL final cyc)
          if ((ph_cnt+1) >= LATENCY && (ph_cnt+1) < ph_len) begin
            if (!ramface_rply.vld) tb_error("Reply did not come at expected time");
            begin
              int unsigned sw;
              sw = slv_word;
              rd_next = rd_data_v;
              for (int w = 0; w < int'(RAMFACE_WREN_W); w++) begin
                if (sw < rd_words) begin
                  rd_next[sw*WORD_W +: WORD_W] = ramface_rply.data[w*WORD_W +: WORD_W];
                  sw++;
                end
              end
              rd_data_v <= rd_next;
              slv_word  <= sw;
            end
          end else begin
            if (ramface_rply.vld) tb_error("Reply came at unexpected time");
          end

          if ((ph_cnt+1) >= ph_len) begin
            // transaction end: dispatch on the transaction kind
            unique case (txn_cur)
              TXN_HEAD: begin
                // unchecked head read; the K read follows without an idle cycle
                start_rd(ADDR_K, K_RD_W, TXN_K);
              end
              TXN_K: begin
                if (rd_next[K_RD_W-1:0] == K_SLV) rd_checks_passed <= rd_checks_passed + 1;
                else begin tb_error("K data error");
                  $display("got  k=%h exp=%h", rd_next[K_RD_W-1:0], K_SLV);
                end
                // p_ctrl: the VAR write follows the K read with no idle cycle
                start_wr(ADDR_VAR, RD_W'(VAR_SLV), VAR_RD_W);
              end
              TXN_VAR: begin
                if (rd_next[VAR_RD_W-1:0] == VAR_SLV) rd_checks_passed <= rd_checks_passed + 1;
                else begin tb_error("VAR data error");
                  $display("got  var=%h exp=%h", rd_next[VAR_RD_W-1:0], VAR_SLV);
                end
                if (((rd_checks_passed+1) % 10) == 0)
                  $display("passed %0d checks", rd_checks_passed+1);
                phase       <= PH_IDLE;
                ph_cnt      <= 0;
                ph_idle_len <= 11;
                ramface_rqst.vld <= 1'b0;
              end
            endcase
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
            // p_ctrl: read back what was written, with no idle cycle in between
            start_rd(ADDR_VAR, VAR_RD_W, TXN_VAR);
          end else begin
            ph_cnt <= ph_cnt + 1;
            ramface_rqst.vld  <= 1'b1;
            ramface_rqst.addr <= RAMFACE_ADDR_W'(ph_addr + ph_cnt+1);
            for (int w = 0; w < int'(RAMFACE_WREN_W); w++) begin
              if (((ph_cnt+1)*RAMFACE_WREN_W + w) < int'(wr_w_bits/WORD_W)) begin
                ramface_rqst.wren[w] <= 1'b1;
                ramface_rqst.data[w*WORD_W +: WORD_W]
                  <= wr_data_v[(((ph_cnt+1))*RAMFACE_WREN_W + w)*WORD_W +: WORD_W];
              end else begin
                ramface_rqst.wren[w] <= 1'b0;
                ramface_rqst.data[w*WORD_W +: WORD_W] <= '0;
              end
            end
          end
        end

      endcase

      if (cyc_next >= CYC_STOP) begin
        // replica of the VHDL test ending: stop-time reached while the p_ctrl
        // process keeps running (it never ends on its own)
        if (errors == 0) $display("PASSED with %0d checks", rd_checks_passed);
        else             $display("FAILED with %0d errors", errors);
        $finish;
      end
    end
  end

endmodule

`default_nettype wire
