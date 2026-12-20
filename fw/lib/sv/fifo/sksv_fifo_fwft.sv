// sksv_fifo_fwft.sv
// Wrapper of xpm_fifo_sync (fw/lib/.../xpm/xpm_fifo/hdl/xpm_fifo.sv) with a
// first word fall through interface:
//   * the source side pushes with src_en_i, it is ready when src_rdy_o = 1,
//     a src_en_i while src_rdy_o = 0 is ignored (no write, no overflow);
//   * the destination side finds the head of the fifo on dst_data_o with
//     dst_en_o = 1 (READ_MODE "fwft" of the xpm), dst_rdy_i = 1 pops it.
// prog_full_o mirrors the prog_full of the xpm: it asserts when the number of
// stored words reaches PROG_FULL_TRESH.
//
// The width conversion (DST_ADDR_W < SRC_ADDR_W): the read word is a group of
// RATIO = 2^(SRC_ADDR_W-DST_ADDR_W) write words, the lowest addressed write
// word in the least significant slice (the wide read of the xpm). The xpm
// fifo supports the asymmetric widths, with the constraints verified here:
//   * the ratio is a power of two (the geometry of the xpm pointers) and >= 1
//     (the wrapper does not support packing several reads into one write);
//   * both sides are at least 16 entries deep (the xpm DRC 1-11);
//   * the distributed ram of the xpm_memory behind the fifo requires the
//     symmetric widths (the xpm DRC 1-13), so a width ratio > 1 requires
//     RAM_STYLE BLOCK or AUTO.
// The PROG_FULL_TRESH is in write words, the legal range of the xpm fwft mode
// is 3+2*(RATIO+1) .. FIFO_WRITE_DEPTH-3-2*(RATIO+1).
//
// The xpm counts its input and output pipeline registers in the occupancy
// (measurement on the simulation model): an empty fifo accepts
// FIFO_WRITE_DEPTH + 2 pushes before src_rdy_o drops, the legal range of
// PROG_FULL_TRESH is 5 .. FIFO_WRITE_DEPTH-5, and a push consumed at the
// cycle t presents dst_en_o = 1 with the word on dst_data_o at the cycle t+2
// (a push into an empty fifo: the head arrives two cycles later).
//
// The measured facts of the asymmetric geometry (the micro testbenches):
//   * a push is stored exactly when src_en_i & src_rdy_o (the gating of this
//     wrapper, src_rdy_o is a flag of the xpm in units of the write words),
//     an empty accepts DEPTH+RATIO pushes before src_rdy_o drops;
//   * dst_en_o = 1 only with a whole read word stored (the group under way is
//     not prefetchable until complete), a store which is not a multiple of
//     RATIO keeps less than RATIO write words pending until the next push;
//   * a pop of the head keeps dst_en_o = 0 until the next complete read word
//     arrives (the empty flag of the xpm is cleared with the output register
//     of the new head, not with the pop of the prefetch).
//
// The xpm_fifo_sync has a single clock (the synchronization is the one of a
// common clock fifo, CDC is out of the scope of this module).
//
// The simulation runs on the xilinx xpm_systemverilog model (xpm_fifo.sv with
// -DDISABLE_XPM_ASSERTIONS -DOBSOLETE, see the run.sh of the testbench), the
// synthesis links on the xpm library of Vivado, both of them on the module
// instance below (no ifdef: the module name and the parameters are the ones of
// the library).

`default_nettype none

module sksv_fifo_fwft
  import sksv_basic_pkg::*;
  import ram_pkg::*; #(
  parameter ram_style_e RAM_STYLE       = ram_pkg::AUTO,
  parameter int         SRC_ADDR_W      = 4,
  parameter int         SRC_DATA_W      = 8,
  // reserved for a future width conversion (the xpm of this wrapper is
  // symmetric: READ_DATA_WIDTH = WRITE_DATA_WIDTH)
  parameter int         DST_ADDR_W      = SRC_ADDR_W,
  parameter int         PROG_FULL_TRESH = 10
) (
  input  wire logic clk_i,
  input  wire logic rst_i,

  output logic                    prog_full_o,

  output logic                    src_rdy_o,
  input  wire logic               src_en_i,
  input  wire logic [SRC_DATA_W-1:0] src_data_i,

  input  wire logic               dst_rdy_i,
  output logic                    dst_en_o,
  output logic  [DST_DATA_W_X-1:0] dst_data_o
);

  localparam int FIFO_DEPTH   = 1 << SRC_ADDR_W;
  localparam int RATIO        = (1 << SRC_ADDR_W) / (1 << DST_ADDR_W); // write words per read word
  localparam int SRC_DATA_W_X = SRC_DATA_W;
  localparam int DST_DATA_W_X = SRC_DATA_W * RATIO;

  // the memory primitive string of the FIFO_MEMORY_TYPE of the xpm
  localparam string XPM_FIFO_MEMORY_TYPE =
      (RAM_STYLE == ram_pkg::AUTO)        ? "auto"        :
      (RAM_STYLE == ram_pkg::DISTRIBUTED) ? "distributed" :
      (RAM_STYLE == ram_pkg::BLOCK)       ? "block"       :
      (RAM_STYLE == ram_pkg::MIXED)       ? "block"       : "ultra";

  // the legal range of PROG_FULL_THRESH for this geometry (the xpm formulas:
  // PF_THRESH_MIN/MAX = 3 +- READ_MODE_LL*2*(((WRITE_DEPTH-1)/READ_DEPTH)+1),
  // in the fwft mode READ_MODE_LL = 1; with the symmetric geometry the factor
  // is 2, which gives 5 .. DEPTH-5)
  localparam int PF_ADJ = 2 * (RATIO + 1);
  localparam int PF_MIN = 3 + PF_ADJ;
  localparam int PF_MAX = (FIFO_DEPTH-3) - PF_ADJ;

  // elaboration checks (a final block, the convention of the library)
  final begin
    if (DST_ADDR_W > SRC_ADDR_W)
      $fatal(1, "sksv_fifo_fwft: DST_ADDR_W = %0d > SRC_ADDR_W = %0d, the wrapper supports only the write to read width ratio >= 1 (the read word is an integer number of write words)", DST_ADDR_W, SRC_ADDR_W);
    if (SRC_ADDR_W < 4)
      $fatal(1, "sksv_fifo_fwft: SRC_ADDR_W = %0d, the xpm fifo requires a write depth >= 16", SRC_ADDR_W);
    if ((1 << DST_ADDR_W) < 16)
      $fatal(1, "sksv_fifo_fwft: DST_ADDR_W = %0d, the xpm fifo requires a read depth >= 16 (FIFO_READ_DEPTH = FIFO_WRITE_DEPTH * WRITE_DATA_WIDTH / READ_DATA_WIDTH)", DST_ADDR_W);
    if (RAM_STYLE == ram_pkg::ULTRA)
      $fatal(1, "sksv_fifo_fwft: RAM_STYLE ULTRA, the xpm fifo supports the READ_MODE fwft only on BRAM and LUTRAM");
    if (RATIO > 1 && (RAM_STYLE == ram_pkg::DISTRIBUTED || RAM_STYLE == ram_pkg::MIXED))
      $fatal(1, "sksv_fifo_fwft: RAM_STYLE = %s with the width ratio %0d, the xpm_memory requires symmetric data widths for the distributed ram of the sdpram of the fifo (use BLOCK or AUTO)", RAM_STYLE == ram_pkg::DISTRIBUTED ? "DISTRIBUTED" : "MIXED", RATIO);
    if (PROG_FULL_TRESH < PF_MIN || PROG_FULL_TRESH > PF_MAX)
      $fatal(1, "sksv_fifo_fwft: PROG_FULL_TRESH = %0d out of the range %0d .. %0d of the xpm fwft mode", PROG_FULL_TRESH, PF_MIN, PF_MAX);
  end

  // -------------------------------------------------------------------------
  // xpm_fifo_sync (the advanced feature bit 1 of USE_ADV_FEATURES = prog_full,
  // every other advanced feature disabled)
  // -------------------------------------------------------------------------
  wire                    xpm_full;
  wire                    xpm_empty;
  wire                    xpm_prog_full;
  wire                    xpm_wr_rst_busy;
  wire [DST_DATA_W_X-1:0] xpm_dout;
  logic                   xpm_wr_en;
  logic                   xpm_rd_en;

  xpm_fifo_sync #(
    .FIFO_MEMORY_TYPE    (XPM_FIFO_MEMORY_TYPE),
    .ECC_MODE            ("no_ecc"),
    .SIM_ASSERT_CHK      (0),
    .CASCADE_HEIGHT      (0),
    .FIFO_WRITE_DEPTH    (FIFO_DEPTH),
    .WRITE_DATA_WIDTH    (SRC_DATA_W),
    .READ_DATA_WIDTH     (DST_DATA_W_X),
    .READ_MODE           ("fwft"),
    .FIFO_READ_LATENCY   (1),
    .FULL_RESET_VALUE    (0),
    .USE_ADV_FEATURES    ("0002"),
    .PROG_FULL_THRESH    (PROG_FULL_TRESH),
    .PROG_EMPTY_THRESH   (3),
    .DOUT_RESET_VALUE    ("0"),
    .WAKEUP_TIME         (0)
  ) u_xpm_fifo_sync (
    .sleep               (1'b0),
    .rst                 (rst_i),
    // write side
    .wr_clk              (clk_i),
    .wr_en               (xpm_wr_en),
    .din                 (src_data_i),
    .full                (xpm_full),
    .prog_full           (xpm_prog_full),
    .wr_data_count       (/* unused */),
    .overflow            (/* unused */),
    .wr_rst_busy         (xpm_wr_rst_busy),
    .almost_full         (/* unused */),
    .wr_ack              (/* unused */),
    // read side (the fwft mode: dout holds the head of the fifo when empty = 0)
    .rd_en               (xpm_rd_en),
    .dout                (xpm_dout),
    .empty               (xpm_empty),
    .prog_empty          (/* unused */),
    .rd_data_count       (/* unused */),
    .underflow           (/* unused */),
    .rd_rst_busy         (/* unused */),
    .almost_empty        (/* unused */),
    .data_valid          (/* unused */),
    // ecc (no_ecc)
    .injectsbiterr       (1'b0),
    .injectdbiterr       (1'b0),
    .sbiterr             (/* unused */),
    .dbiterr             (/* unused */)
  );

  // the push of the source is ignored while the xpm is not ready (full or in
  // reset) and the pop of the destination is ignored while the fifo is empty
  // (the rd_en of the xpm on an empty fifo is an underflow)
  assign xpm_wr_en   = src_en_i & src_rdy_o;
  assign xpm_rd_en   = dst_rdy_i & dst_en_o;

  assign src_rdy_o   = ~xpm_full & ~xpm_wr_rst_busy;
  assign dst_en_o    = ~xpm_empty;
  assign dst_data_o  = xpm_dout;
  assign prog_full_o = xpm_prog_full;

endmodule

`default_nettype wire
