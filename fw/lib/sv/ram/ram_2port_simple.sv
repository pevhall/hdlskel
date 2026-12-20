// sksv_ram_2port_simple (fw/lib/sv/ram/ram_2port_simple.sv)
// Wrapper of xpm_memory_sdpram with one write port A, one read port B and a
// simple valid interface on the read data.
//
// The write port drives the xpm directly (wr_en_i maps to ena, wr_wren_i to
// the byte writes wea).
//
// The read port reports the validity of rd_data_o with rd_data_vld_o: a read
// issued with rd_en_i at the cycle t presents its data on rd_data_o with
// rd_data_vld_o = 1 at the cycle t + the latency. The latency is resolved by
// the AUTO selection of sksv_ram_2port_simple_ipkg (1 for DISTRIBUTED, 2 for
// BLOCK, 1 + the number of 12 bit address groups for ULTRA, capped at 4)
// unless RD_LATENCY overrides it.
//
// rd_data_ce_i is the clock enable of the read data path (USE_RD_DATA_CE = 1,
// ignored with USE_RD_DATA_CE = 0):
//   * BLOCK: the regceb of the xpm gates the output register of the read
//     pipeline; a result which arrives while rd_data_ce_i = 0 is held off, it
//     is lost like the result of a gated register would be; rd_data_vld_o
//     reports only the captured results.
//   * ULTRA (and DISTRIBUTED): the xpm does not clock enable the read data
//     path of these primitives (there is no output register pipeline to gate,
//     the regceb of the xpm is ignored below READ_LATENCY_B = 2), so the
//     clock enable is emulated with an sksv_fifo_fwft (RAM_STYLE DISTRIBUTED)
//     on the output: every arrived result is pushed in the fifo, rd_data_ce_i
//     pops it. With this output fifo one result is held per cycle of paused
//     rd_data_ce_i, the total latency becomes RD_LATENCY + 2 (the head of the
//     sksv_fifo_fwft appears two cycles after its push) and a result which
//     arrives while the fifo is full is lost (an error is reported in
//     simulation).
//
// rd_data_rst_i resets the read data path (the rstb of the xpm, the reset of
// the output fifo of the emulation); like any reset it has to be asserted
// when no read is in flight.
//
// The geometry of the xpm_memory_sdpram supports a read port which is an
// integer power of two (up to 8) wider than the write port (the wide read of
// the xpm): RD_DATA_W = R * WR_DATA_W and RD_ADDR_W = WR_ADDR_W - log2(R);
// the concatenated read word puts the lowest addressed write word in the
// least significant slice.
//
// CDC_FALSE_PATH = 1 declares the wr_clk_i / rd_clk_i pair as two clocks with
// a false path between them: the CLOCKING_MODE of the xpm becomes
// "independent_clock" and, with a DISTRIBUTED primitive, the embedded
// constraint of the xpm is enabled (USE_EMBEDDED_CONSTRAINT, supported by the
// xpm only on distributed ram). The ULTRA primitive requires a common clock:
// CDC_FALSE_PATH with an ULTRA resolution is an elaboration error. The
// contents of the memory are not synchronised: the clocks have to be related
// (a false path), a true CDC needs a handshake or an asynchronous fifo.
//
// The simulation runs on the xilinx xpm_systemverilog model (xpm_memory.sv
// with -DDISABLE_XPM_ASSERTIONS -DOBSOLETE and a sed shim replacing the
// Verilog-1995 deassign statements of the ecc status blocks, see the run.sh of
// the testbench), the synthesis links on the xpm library of Vivado.

`default_nettype none

package sksv_ram_2port_simple_ipkg;

  import sksv_basic_pkg::*;
  import ram_pkg::*;

  // the RD_LATENCY value which delegates to the AUTO selection
  parameter int LATENCY_AUTO = -1;

  // -------------------------------------------------------------------------
  // the selection functions (plain package functions, so they can be used in
  // the parameter expressions of the module; the class below delegates to
  // them). Verilator 5.020 does not support the call of a static function of
  // a class in a parameter context ("dotted expressions in parameters").
  // -------------------------------------------------------------------------

  // the primitive which wins the AUTO selection: a small address is cheaper
  // in LUTRAM, the medium sizes fit in a BRAM, the large ones go to URAM.
  function automatic ram_style_e ram_style_auto(
    input int         wr_addr_w,
    input int         wr_data_w,
    input int         rd_addr_w,
    input int         rd_data_w,
    input ram_style_e ram_style
  );
    int unsigned small_addr_w;
    int unsigned total_bytes;
    small_addr_w = int'(min(wr_addr_w, rd_addr_w));
    total_bytes  = (32'd1 << wr_addr_w) * ceil_div(wr_data_w, 8);
    if (ram_style != ram_pkg::AUTO) return ram_style;
    if (small_addr_w <= 5)  return ram_pkg::DISTRIBUTED;
    if (small_addr_w <= 9)  return ram_pkg::BLOCK;
    if (total_bytes <= 4096+2048) return ram_pkg::BLOCK;
    return ram_pkg::ULTRA;
  endfunction

  // the read latency which wins the AUTO selection of the resolved primitive
  // (the number of register stages of its read path): the LUTRAM and the BRAM
  // have one or two output registers, the URAM adds one register per full
  // group of 12 address bits (512 entries per stage), with the 4 stages as
  // the limit of the xpm.
  function automatic int latency_auto(
    input int         small_addr_w,
    input ram_style_e ram_style,
    input int         rd_latency
  );
    int unsigned ultra_latency;
    if (rd_latency != LATENCY_AUTO) return rd_latency;
    case (ram_style)
      ram_pkg::DISTRIBUTED : return 1;
      ram_pkg::BLOCK       : return 2;
      ram_pkg::ULTRA       : begin
        ultra_latency = 1 + ceil_div(small_addr_w, 12);
        if (ultra_latency > 4) ultra_latency = 4;
        return int'(ultra_latency);
      end
      default                 : return 1;
    endcase
  endfunction

  // -------------------------------------------------------------------------
  // the elaboration time geometry of the module (the API of the design: the
  // static functions of the class resolve the parameters of one instance)
  // -------------------------------------------------------------------------
  virtual class SksvRam2PortSimple # (

    parameter int         WR_ADDR_W,
    parameter int         WR_DATA_W,
    parameter int         WR_WORD_W      = WR_DATA_W,

    parameter int         RD_ADDR_W      = WR_ADDR_W,
    parameter int         RD_DATA_W      = WR_DATA_W,
    parameter bit         USE_RD_DATA_CE = 0,
    parameter int         RD_LATENCY     = LATENCY_AUTO,
    parameter ram_style_e RAM_STYLE      = ram_pkg::AUTO,
    parameter bit         CDC_FALSE_PATH = 0 // cdc false path between wr_clk_i and rd_clk_i (maps to USE_EMBEDDED_CONSTRAINT)
  );

    static function automatic int large_data_w();
      return max(WR_DATA_W, RD_DATA_W);
    endfunction

    static function automatic int small_addr_w();
      return min(WR_ADDR_W, RD_ADDR_W);
    endfunction

    static function automatic int total_bytes();
      return (1 << WR_ADDR_W) * int'(ceil_div(WR_DATA_W, 8));
    endfunction

    static function automatic ram_style_e ram_style();
      return ram_style_auto(WR_ADDR_W, WR_DATA_W, RD_ADDR_W, RD_DATA_W, RAM_STYLE);
    endfunction

    static function automatic int latency();
      return latency_auto(small_addr_w(), ram_style(), RD_LATENCY);
    endfunction

  endclass

endpackage

`default_nettype wire
`default_nettype none

module sksv_ram_2port_simple
  import sksv_basic_pkg::*;
  import ram_pkg::*;
  import sksv_ram_2port_simple_ipkg::*; #(
  parameter int         WR_ADDR_W      = 10,
  parameter int         WR_DATA_W      = 32,
  parameter int         WR_WORD_W      = WR_DATA_W,

  parameter int         RD_ADDR_W      = WR_ADDR_W,
  parameter int         RD_DATA_W      = WR_DATA_W,
  parameter bit         USE_RD_DATA_CE = 0,
  parameter int         RD_LATENCY     = sksv_ram_2port_simple_ipkg::LATENCY_AUTO,
  parameter ram_style_e RAM_STYLE      = ram_pkg::AUTO,
  parameter bit         CDC_FALSE_PATH = 0 // cdc false path between wr_clk_i and rd_clk_i (maps to USE_EMBEDDED_CONSTRAINT)
) (
  input  wire logic wr_clk_i,
  input  wire logic wr_en_i,
  input  wire logic [WR_ADDR_W-1:0]             wr_addr_i,
  input  wire logic [WR_DATA_W/WR_WORD_W-1:0]   wr_wren_i,
  input  wire logic [WR_DATA_W-1:0]             wr_data_i,

  input  wire logic rd_clk_i,
  input  wire logic rd_en_i,
  input  wire logic [RD_ADDR_W-1:0]             rd_addr_i,
  input  wire logic rd_data_rst_i,
  input  wire logic rd_data_ce_i,
  output logic      rd_data_vld_o,
  output logic      [RD_DATA_W-1:0]             rd_data_o
);

  // -------------------------------------------------------------------------
  // the resolution of the parameters (the AUTO selection)
  // -------------------------------------------------------------------------
  localparam int         RD_RATIO      = RD_DATA_W / WR_DATA_W;
  localparam ram_style_e RAM_STYLE_XPM = ram_style_auto(WR_ADDR_W, WR_DATA_W, RD_ADDR_W, RD_DATA_W, RAM_STYLE);
  localparam int         LATENCY       = latency_auto(min(WR_ADDR_W, RD_ADDR_W), RAM_STYLE_XPM, RD_LATENCY);

  // the clock enable of the read data path: the regceb of the xpm with the
  // primitives which have an output pipeline to gate, the output fifo of
  // sksv_fifo_fwft (a DISTRIBUTED fifo) with the ones which have none
  localparam bit USE_CE        = USE_RD_DATA_CE != 0;
  localparam bit CE_NATIVE     = USE_CE && (RAM_STYLE_XPM == ram_pkg::BLOCK || RAM_STYLE_XPM == ram_pkg::MIXED);
  localparam bit CE_VIA_FIFO   = USE_CE && !CE_NATIVE;
  localparam int CE_FIFO_ADDR_W = 4; // the depth 16 of the output fifo of the emulation

  // the memory primitive string of the MEMORY_PRIMITIVE of the xpm
  localparam string XPM_MEMORY_PRIMITIVE =
      (RAM_STYLE_XPM == ram_pkg::DISTRIBUTED) ? "distributed" :
      (RAM_STYLE_XPM == ram_pkg::BLOCK)       ? "block"       :
      (RAM_STYLE_XPM == ram_pkg::ULTRA)       ? "ultra"       :
      (RAM_STYLE_XPM == ram_pkg::MIXED)       ? "mixed"       : "auto";

  // elaboration checks (a final block, the convention of the library)
  final begin
    if (WR_WORD_W <= 0 || WR_DATA_W % WR_WORD_W != 0)
      $fatal(1, "sksv_ram_2port_simple: WR_WORD_W = %0d is not a divisor of WR_DATA_W = %0d", WR_WORD_W, WR_DATA_W);
    if (!is_pow2(RD_RATIO) || RD_RATIO < 1 || RD_RATIO > 8)
      $fatal(1, "sksv_ram_2port_simple: RD_DATA_W = %0d / WR_DATA_W = %0d = %0d, the xpm wide read requires a ratio which is a power of two, 1 to 8", RD_DATA_W, WR_DATA_W, RD_RATIO);
    if (RD_ADDR_W != WR_ADDR_W - $clog2(RD_RATIO))
      $fatal(1, "sksv_ram_2port_simple: RD_ADDR_W = %0d != WR_ADDR_W = %0d - log2(%0d)", RD_ADDR_W, WR_ADDR_W, RD_RATIO);
    if (CDC_FALSE_PATH && RAM_STYLE_XPM == ram_pkg::ULTRA)
      $fatal(1, "sksv_ram_2port_simple: CDC_FALSE_PATH with an ULTRA resolution, the xpm requires a common clock for the UltraRAM");
    if (RAM_STYLE_XPM == ram_pkg::DISTRIBUTED && LATENCY != 1)
      $fatal(1, "sksv_ram_2port_simple: LATENCY = %0d, the distributed ram of the xpm has exactly one output register", LATENCY);
    if (RAM_STYLE_XPM == ram_pkg::BLOCK && (LATENCY < 0 || LATENCY > 2))
      $fatal(1, "sksv_ram_2port_simple: LATENCY = %0d, the xpm supports 0 to 2 for the block ram", LATENCY);
    if (RAM_STYLE_XPM == ram_pkg::ULTRA && (LATENCY < 1 || LATENCY > 4))
      $fatal(1, "sksv_ram_2port_simple: LATENCY = %0d, the xpm supports 1 to 4 for the UltraRAM", LATENCY);
    if (CE_NATIVE && LATENCY < 2)
      $fatal(1, "sksv_ram_2port_simple: USE_RD_DATA_CE with LATENCY = %0d, the regceb of the xpm gates only the output pipeline of at least 2 stages (an explicit RD_LATENCY ?)", LATENCY);
  end

  // -------------------------------------------------------------------------
  // the xpm_memory_sdpram
  // -------------------------------------------------------------------------
  wire [RD_DATA_W-1:0] xpm_doutb;

  xpm_memory_sdpram #(
    .MEMORY_SIZE             (WR_DATA_W << WR_ADDR_W),
    .MEMORY_PRIMITIVE        (XPM_MEMORY_PRIMITIVE),
    .CLOCKING_MODE           (CDC_FALSE_PATH ? "independent_clock" : "common_clock"),
    .ECC_MODE                ("no_ecc"),
    .MEMORY_INIT_FILE        ("none"),
    .MEMORY_INIT_PARAM       ("0"),
    .USE_MEM_INIT            (0),
    .WAKEUP_TIME             ("disable_sleep"),
    .MESSAGE_CONTROL         (0),
    // the embedded constraint of the xpm exists only for the distributed ram
    .USE_EMBEDDED_CONSTRAINT ((CDC_FALSE_PATH && RAM_STYLE_XPM == ram_pkg::DISTRIBUTED) ? 1 : 0),
    .SIM_ASSERT_CHK          (0),
    // port A: the write port
    .WRITE_DATA_WIDTH_A      (WR_DATA_W),
    .BYTE_WRITE_WIDTH_A      (WR_WORD_W),
    .ADDR_WIDTH_A            (WR_ADDR_W),
    .RST_MODE_A              ("SYNC"),
    // port B: the read port
    .READ_DATA_WIDTH_B       (RD_DATA_W),
    .ADDR_WIDTH_B            (RD_ADDR_W),
    .READ_RESET_VALUE_B      ("0"),
    .READ_LATENCY_B          (LATENCY),
    .WRITE_MODE_B            ("read_first"),
    .RST_MODE_B              ("SYNC")
  ) u_xpm_memory_sdpram (
    .sleep                   (1'b0),
    .clka                    (wr_clk_i),
    .ena                     (wr_en_i),
    .wea                     (wr_wren_i),
    .addra                   (wr_addr_i),
    .dina                    (wr_data_i),
    .injectsbiterra          (1'b0),
    .injectdbiterra          (1'b0),
    .clkb                    (rd_clk_i),
    .rstb                    (rd_data_rst_i),
    .enb                     (rd_en_i),
    .regceb                  (CE_NATIVE ? rd_data_ce_i : 1'b1),
    .addrb                   (rd_addr_i),
    .doutb                   (xpm_doutb),
    .sbiterrb                (/* unused */),
    .dbiterrb                (/* unused */)
  );

  // -------------------------------------------------------------------------
  // the valid of the raw read data: z_raw_vld = 1 the cycle xpm_doutb holds
  // the result of a read issued LATENCY cycles before (z_raw_pre_vld the
  // cycle before it, the tap which the regceb of the xpm captures)
  // -------------------------------------------------------------------------
  logic z_raw_vld;
  logic z_raw_pre_vld;

  if (LATENCY == 0) begin : g_raw_comb
    assign z_raw_vld     = rd_en_i;
    assign z_raw_pre_vld = 1'b0;
  end else begin : g_raw_pipe
    logic [LATENCY-1:0] z_vld = '0;
    // non blocking on the whole vector: the blocking assignments inside an
    // always_ff would be visible to the consumers of z_raw_vld inside the
    // same clock edge (verilator evaluates the blocks in dependency order)
    if (LATENCY == 1) begin : g_l1
      always_ff @(posedge rd_clk_i) begin
        if (rd_data_rst_i) z_vld <= '0;
        else               z_vld[0] <= rd_en_i;
      end
    end else begin : g_lgt1
      always_ff @(posedge rd_clk_i) begin
        if (rd_data_rst_i) z_vld <= '0;
        else               z_vld <= {z_vld[LATENCY-2:0], rd_en_i};
      end
    end
    assign z_raw_vld = z_vld[LATENCY-1];
    if (LATENCY >= 2) begin : g_pre
      assign z_raw_pre_vld = z_vld[LATENCY-2];
    end else begin : g_no_pre
      assign z_raw_pre_vld = 1'b0;
    end
  end

  // -------------------------------------------------------------------------
  // the read data path (the clock enable native or by the output fifo, see
  // the header)
  // -------------------------------------------------------------------------
  if (!USE_CE) begin : g_data_no_ce

    assign rd_data_vld_o = z_raw_vld;
    assign rd_data_o     = xpm_doutb;

  end else if (CE_NATIVE) begin : g_data_ce_native

    // the regceb of the xpm captures the output register of the read pipeline
    // with rd_data_ce_i = 1, a result which arrives while rd_data_ce_i = 0 is
    // not captured (lost, as the result of a gated register); the valid
    // follows the capture
    logic z_vld = 1'b0;
    always_ff @(posedge rd_clk_i) begin
      if (rd_data_rst_i) z_vld <= 1'b0;
      else               z_vld <= z_raw_pre_vld & rd_data_ce_i;
    end

    assign rd_data_vld_o = z_vld;
    assign rd_data_o     = xpm_doutb;

  end else begin : g_data_ce_fifo

    // the output fifo which emulates the clock enable of the primitives
    // without an output pipeline to gate (see the header): every result which
    // arrives at xpm_doutb is pushed, rd_data_ce_i pops the head
    logic z_src_rdy;

    sksv_fifo_fwft #(
      .RAM_STYLE       (ram_pkg::DISTRIBUTED),
      .SRC_ADDR_W      (CE_FIFO_ADDR_W),
      .SRC_DATA_W      (RD_DATA_W),
      .PROG_FULL_TRESH (7) // the legal minimum of the xpm fwft mode with the
                           // geometry of the emulation fifo (3 + 2*(RATIO+1)
                           // with the read depth 16 of the ratio 16, unused)
    ) i_fifo_ce (
      .clk_i           (rd_clk_i),
      .rst_i           (rd_data_rst_i),
      .prog_full_o     (/* unused */),
      .src_rdy_o       (z_src_rdy),
      .src_en_i        (z_raw_vld),
      .src_data_i      (xpm_doutb),
      .dst_rdy_i       (rd_data_ce_i),
      .dst_en_o        (rd_data_vld_o),
      .dst_data_o      (rd_data_o)
    );

    `ifndef SYNTHESIS
    always_ff @(posedge rd_clk_i) begin
      if (z_raw_vld && !z_src_rdy)
        $error("sksv_ram_2port_simple: read results stalled by rd_data_ce_i = 0 overflow the output fifo of %0d entries, a result is lost", 1 << CE_FIFO_ADDR_W);
    end
    `endif

  end

endmodule

`default_nettype wire
