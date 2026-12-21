// tb_skmap_recipe_cocotb_top.sv
// System verilog top for cocotb of the recipe testbench: the twin of the vhdl
// testbench top fw/tb/vhdl/skmap/tb_py_skmap_module_recipe (a single
// recipe_test_bench_module generated from recipe_test_bench_module.toml, the
// recipe with the two external memories), simulated with Verilator.
//
// The same cocotb test file test_skmap_module_recipe.py runs on both tops.
// Two adaptations make the verilated model look like the vhdl one:
//   * the ramface bus and the two external memory faces are plain signals (a
//     verilated packed struct has no children for cocotb), the python shim
//     recipe_test_bench_module.py registers struct like views
//     (dut.mem_rw_rqst_o.en and friends) on the cocotb handle of this top,
//     exactly like the vhdl record ports,
//   * regs_ro_i and regs_rc_i are unpacked lane arrays: the vhdl test indexes
//     the lanes of the 2d input arrays (dut.regs_ro_i[ii]) and a verilated
//     packed vector (the 2d packed port of the module as well) has no lane
//     children, the elements of an unpacked array have (and the test only
//     writes whole lanes here, which is what the register lanes see).
//
// Nothing here delays a signal: the request of the test goes to the module in
// the time step it is written in, the request of the module goes to the loopback
// rams of the test in the cycle it is produced in. That is what the vhdl test
// bench does once tbskel.cocotb_run runs the simulation with
// COCOTB_TRUST_INERTIAL_WRITES=0 (cocotb sets 1 for verilator, which lets a write
// land a delta later and moves a reply of the design a cycle against the sampling
// of tbskel/ramface.py). A stage on any of these paths would make the reply of
// the design answer a cycle off the latency the bus cycles of the test count.
//
// The parameters are the generics of the vhdl testbench run.py; the latencies
// are exposed as the RAMFACE_LATENCY parameter that tbskel.ramface reads from
// the dut (its value is fed to the module as its RAMFACE_LATENCY, one single
// source of truth for the bus latency).

`default_nettype none

module tb_skmap_recipe_cocotb_top
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;
  import sksv_skmap_pkg::*;
  // the ipkg package of the generated module (same file as the module, the
  // recipe constants can not change and are used here for the port widths)
  import recipe_test_bench_module_ipkg::*; #(
  // the ramface bus (the RAMFACE_* generics of the vhdl testbench)
  parameter int unsigned BASE_ADDR              = 0,
  parameter int unsigned RAMFACE_ADDR_W         = 12,
  parameter int unsigned RAMFACE_DATA_W         = 32,
  parameter int unsigned RAMFACE_WREN_W         = RAMFACE_DATA_W/8,
  // replica of skhd_skmap_module_ipkg.get_RAMFACE_LATENCY of the vhdl recipe (the
  // regs latency and the external memory latencies, plus the reply combine
  // latency), the value tbskel.ramface reads from the dut
  parameter int unsigned RAMFACE_LATENCY        =
      (((sksv_ramface_pkg::RAMFACE_REGS_LATENCY) > ((MEM_RW_LATENCY + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY)) ? (sksv_ramface_pkg::RAMFACE_REGS_LATENCY) : ((MEM_RW_LATENCY + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY))) > ((MEM_RO_LATENCY + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY)) ? ((sksv_ramface_pkg::RAMFACE_REGS_LATENCY) > ((MEM_RW_LATENCY + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY)) ? (sksv_ramface_pkg::RAMFACE_REGS_LATENCY) : ((MEM_RW_LATENCY + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY))) : ((MEM_RO_LATENCY + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY)))
      + sksv_ramface_pkg::ramface_rply_combine_get_latency(4),
  // the design parameters (the k registers / flags of the recipe, the
  // generics of the vhdl testbench)
  parameter int unsigned SKMAP_BYTE_ALIGN       = 4,
  parameter int unsigned RO_LEN                 = 3,
  parameter int unsigned RO_VAL_W               = 12,
  parameter int unsigned RW_LEN                 = 3,
  parameter int unsigned RW_VAL_W               = 12,
  parameter int unsigned MEM_RW_VAL_W           = 32,
  parameter int unsigned MEM_RW_LEN             = 32,
  parameter int unsigned MEM_RW_LATENCY         = 1,
  parameter int unsigned MEM_RO_WIDTH           = 32,
  parameter int unsigned MEM_RO_ADDR_W          = 3,
  parameter int unsigned MEM_RO_LATENCY         = 1,
  parameter bit          FLAGK1                 = 1'b0,
  parameter bit          FLAGK2                 = 1'b1,
  // a signed k register (t = "s{INT_11}" in the recipe), a negative value
  // exercises the signed map_acc way, matches the vhdl testbench run.py
  parameter int          TEST_S11               = -100,
  // the fw_init generics (the vhdl testbench overrides both with -g, verilator
  // hands a -G value as a 32 bit constant, so the 1 bit ones keep the default
  // of this top, the values the vhdl testbench passes)
  parameter logic [1-1:0] BIT_BOOL_RW_INIT      = 1'b1,
  parameter int          REGS_WT_INIT           = 15
) (
  input  wire logic clk_i,
  input  wire logic ramface_ce_i,

  // ramface request (the plain signal view of Ramface::rqst_t, the python shim
  // presents it to the test as the record dut.ramface_rqst_i, addr counts
  // RAMFACE_DATA_W/8 sized words)
  input  wire logic                        ramface_rqst_vld_i,
  input  wire logic [RAMFACE_ADDR_W-1:0]   ramface_rqst_addr_i,
  input  wire logic [RAMFACE_WREN_W-1:0]   ramface_rqst_wren_i,
  input  wire logic [RAMFACE_DATA_W-1:0]   ramface_rqst_data_i,
  // ramface reply (the plain signal view of Ramface::rply_t, the record
  // dut.ramface_rply_o of the test)
  output logic                        ramface_rply_vld_o,
  output logic                        ramface_rply_error_o,
  output logic [RAMFACE_DATA_W-1:0]   ramface_rply_data_o,

  // external memory rw face (the records dut.mem_rw_rqst_o /
  // dut.mem_rw_rply_i of the test, the loopback ram of the cocotb
  // reg_loopback process drives the reply and samples the request)
  output logic                                    mem_rw_rqst_vld_o,
  output logic [$clog2(MEM_RW_LEN)-1:0] mem_rw_rqst_addr_o,
  output logic [MEM_RW_VAL_W/8-1:0]               mem_rw_rqst_wren_o,
  output logic [MEM_RW_VAL_W-1:0]                 mem_rw_rqst_data_o,
  input  wire logic                                    mem_rw_rply_vld_i,
  input  wire logic                                    mem_rw_rply_error_i,
  input  wire logic [MEM_RW_VAL_W-1:0]                 mem_rw_rply_data_i,

  // external memory ro face (the rqst_ro_t has no wren / data, the request is
  // the read strobe of the map)
  output logic                                    mem_ro_rqst_vld_o,
  output logic [MEM_RO_ADDR_W-1:0]                mem_ro_rqst_addr_o,
  input  wire logic                                    mem_ro_rply_vld_i,
  input  wire logic                                    mem_ro_rply_error_i,
  input  wire logic [MEM_RO_WIDTH-1:0]                 mem_ro_rply_data_i,

  // the design side (the signals the cocotb test drives on dut)
  input  wire logic                                    bit_bool_rc_i,
  input  wire logic                                    bit_ro_i,
  // unpacked lane arrays, see the comment at the top of the file
  input  wire logic [RO_VAL_W-1:0]                     regs_ro_i [RO_LEN==0 ? 1 : RO_LEN],
  input  wire logic [RW_VAL_W-1:0]                     regs_rc_i [RW_LEN==0 ? 1 : RW_LEN],
  input  wire logic [sksv_basic_pkg::ceil_div(INT_33, 5)-1:0] reg_s_rc_i, // INT_33 from the ipkg package (k type s{$cdiv(INT_33,5)})
  input  wire logic                                    debug_flag0_i,
  input  wire logic                                    info_flag1_i,
  input  wire logic                                    warn_flag2_i,
  input  wire logic                                    error_flag3_i,
  input  wire logic                                    fatal_flag4_i,
  input  wire logic [3-1:0]                            debug_flag_vec_i,
  input  wire logic [$clog2(MEM_RW_LEN)-1:0] mem_rw_ptr_i,

  // the wt trigger of regs_wt and its value (the reg_loopback process of the
  // test replays the written value on the five design flags)
  output logic                                    regs_wt_trigger_o,
  output logic [5-1:0]                            regs_wt_o
);

  typedef Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_t;
  typedef Ramface #(RAMFACE_DATA_W)::rply_t                                 ramface_rply_t;

  ramface_rqst_t ramface_rqst;
  ramface_rply_t ramface_rply;

  // the request of the test, assembled into the struct of the module without a
  // pipeline stage (a verilated packed struct has no children for cocotb to
  // write, so the test drives the plain signals above and they are put together
  // here). No stage is needed: tbskel.cocotb_run runs the verilated simulation
  // with COCOTB_TRUST_INERTIAL_WRITES=0, which makes a write of the test land in
  // the time step it is issued in and the first clock edge come at half a clock
  // period, the way nvc gives them to the vhdl test bench. The module therefore
  // captures the request at the edge the bus cycles of the test count (the reply
  // path stays direct as well: the latency of the module is the one of its
  // parameters)
  always_comb begin
    ramface_rqst.vld  = ramface_rqst_vld_i;
    ramface_rqst.addr = ramface_rqst_addr_i;
    ramface_rqst.wren = ramface_rqst_wren_i;
    ramface_rqst.data = ramface_rqst_data_i;
  end

  assign ramface_rply_vld_o   = ramface_rply.vld;
  assign ramface_rply_error_o = ramface_rply.error;
  assign ramface_rply_data_o  = ramface_rply.data;

  // the memory structs (the module drives the request structs, the plain
  // output signals are the record view of the test, the reply inputs come
  // back from the loopback rams of the test)
  typedef Ramface #(MEM_RW_VAL_W, $clog2(MEM_RW_LEN), MEM_RW_VAL_W/8)::rqst_t    mem_rw_rqst_t;
  typedef Ramface #(MEM_RO_WIDTH,  MEM_RO_ADDR_W,  MEM_RO_WIDTH/8)::rqst_ro_t                          mem_ro_rqst_t;
  typedef Ramface #(MEM_RW_VAL_W)::rply_t                                                              mem_rw_rply_t;
  typedef Ramface #(MEM_RO_WIDTH)::rply_t                                                              mem_ro_rply_t;

  mem_rw_rqst_t mem_rw_rqst;
  mem_rw_rply_t mem_rw_rply;
  mem_ro_rqst_t mem_ro_rqst;
  mem_ro_rply_t mem_ro_rply;

  // the loopback rams of the test see the memory faces one cycle later here:
  // on the verilated sim a process resumed on a RisingEdge reads the values
  // updated by that edge (the vhdl processes of the vhdl sim read the values
  // of the previous cycle), so without this stage the loopback would reply
  // one cycle earlier than the latency the bus cycles of the test count
  // no pipeline stage here either (the request of the module reaches the
  // loopback rams of the test in the same cycle it is produced in, the way the
  // vhdl test bench hands them to its processes, see the comment of the request
  // assembly above)
  assign mem_rw_rqst_vld_o  = mem_rw_rqst.vld;
  assign mem_rw_rqst_addr_o = mem_rw_rqst.addr;
  assign mem_rw_rqst_wren_o = mem_rw_rqst.wren;
  assign mem_rw_rqst_data_o = mem_rw_rqst.data;

  assign mem_ro_rqst_vld_o  = mem_ro_rqst.vld;
  assign mem_ro_rqst_addr_o = mem_ro_rqst.addr;

  always_comb begin
    mem_rw_rply.vld   = mem_rw_rply_vld_i;
    mem_rw_rply.error = mem_rw_rply_error_i;
    mem_rw_rply.data  = mem_rw_rply_data_i;
  end
  always_comb begin
    mem_ro_rply.vld   = mem_ro_rply_vld_i;
    mem_ro_rply.error = mem_ro_rply_error_i;
    mem_ro_rply.data  = mem_ro_rply_data_i;
  end

  // the flat images of the unpacked lane input arrays
  localparam int unsigned PRIV_RO_IMG_W = (RO_LEN == 0) ? 1 : RO_VAL_W*RO_LEN;
  localparam int unsigned PRIV_RC_IMG_W = (RW_LEN == 0) ? 1 : RW_VAL_W*RW_LEN;

  logic [PRIV_RO_IMG_W-1:0] regs_ro_flat;
  logic [PRIV_RC_IMG_W-1:0] regs_rc_flat;

  always_comb begin
    regs_ro_flat = '0;
    regs_rc_flat = '0;
    for (int unsigned ii = 0; ii < RO_LEN; ii++) begin
      regs_ro_flat[ii*RO_VAL_W +: RO_VAL_W] = regs_ro_i[ii];
    end
    for (int unsigned ii = 0; ii < RW_LEN; ii++) begin
      regs_rc_flat[ii*RW_VAL_W +: RW_VAL_W] = regs_rc_i[ii];
    end
  end

  // the design side outputs the cocotb test does not look at (it reads them
  // through the skmap driver from the bus), connected to wires so the verilog
  // lint reports every pin of the module
  logic         bit_bool_rw_o;
  logic         bit_bool_wt_trigger_o;
  logic         bit_bool_wt_o;
  logic         bit_wt_o;
  logic [32-1:0] reg_u32_o;
  logic [16-1:0] reg_s16_o;
  logic         ctrl_flag_0_o;
  logic         ctrl_flag_8_o;
  logic [5-1:0] ctrl_flag_16_vec_o;
  logic [RW_VAL_W*RW_LEN-1:0] regs_rw_o;
  logic [16-1:0] temp_o;
  logic [RW_LEN-1:0] regs_rc_clear_o;
  logic         reg_s_rc_clear_o;
  logic         bit_bool_rc_clear_o;
  logic         bit_ro_clear_o;

  recipe_test_bench_module #(
    .BASE_ADDR          (BASE_ADDR),
    .SKMAP_BYTE_ALIGN   (SKMAP_BYTE_ALIGN),
    .RAMFACE_ADDR_W      (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W      (RAMFACE_DATA_W),
    .RAMFACE_WREN_W      (RAMFACE_WREN_W),
    .RAMFACE_LATENCY     (RAMFACE_LATENCY),
    .RO_LEN             (RO_LEN),
    .RO_VAL_W           (RO_VAL_W),
    .RW_LEN             (RW_LEN),
    .RW_VAL_W           (RW_VAL_W),
    .MEM_RW_VAL_W       (MEM_RW_VAL_W),
    .MEM_RW_LEN         (MEM_RW_LEN),
    .MEM_RW_LATENCY     (MEM_RW_LATENCY),
    .MEM_RO_WIDTH       (MEM_RO_WIDTH),
    .MEM_RO_ADDR_W      (MEM_RO_ADDR_W),
    .MEM_RO_LATENCY     (MEM_RO_LATENCY),
    .FLAGK1             (FLAGK1),
    .FLAGK2             (FLAGK2),
    .TEST_S11           (TEST_S11),
    .BIT_BOOL_RW_INIT   (BIT_BOOL_RW_INIT),
    .REGS_WT_INIT       (REGS_WT_INIT)
  ) i_recipe_test_bench_module (
    .clk_i              (clk_i),
    .ramface_ce_i        (ramface_ce_i),
    .ramface_rqst_i      (ramface_rqst),
    .ramface_rply_o      (ramface_rply),
    .bit_bool_rc_i      (bit_bool_rc_i),
    .bit_bool_rc_clear_o (bit_bool_rc_clear_o),
    .bit_ro_i           (bit_ro_i),
    .bit_ro_clear_o     (bit_ro_clear_o),
    .regs_ro_i          (regs_ro_flat),
    .regs_rc_i          (regs_rc_flat),
    .reg_s_rc_i         (reg_s_rc_i),
    .debug_flag0_i      (debug_flag0_i),
    .info_flag1_i       (info_flag1_i),
    .warn_flag2_i       (warn_flag2_i),
    .error_flag3_i      (error_flag3_i),
    .fatal_flag4_i      (fatal_flag4_i),
    .debug_flag_vec_i   (debug_flag_vec_i),
    .mem_rw_ptr_i       (mem_rw_ptr_i),
    .mem_rw_rqst_o      (mem_rw_rqst),
    .mem_rw_rply_i      (mem_rw_rply),
    .mem_ro_rqst_o      (mem_ro_rqst),
    .mem_ro_rply_i      (mem_ro_rply),
    .bit_bool_rw_o      (bit_bool_rw_o),
    .bit_bool_wt_trigger_o (bit_bool_wt_trigger_o),
    .bit_bool_wt_o      (bit_bool_wt_o),
    .bit_wt_o           (bit_wt_o),
    .reg_u32_o          (reg_u32_o),
    .reg_s16_o          (reg_s16_o),
    .ctrl_flag_0_o      (ctrl_flag_0_o),
    .ctrl_flag_8_o      (ctrl_flag_8_o),
    .ctrl_flag_16_vec_o (ctrl_flag_16_vec_o),
    .regs_rw_o          (regs_rw_o),
    .temp_o             (temp_o),
    .regs_rc_clear_o    (regs_rc_clear_o),
    .reg_s_rc_clear_o   (reg_s_rc_clear_o),
    .regs_wt_trigger_o  (regs_wt_trigger_o),
    .regs_wt_o          (regs_wt_o)
  );

endmodule

`default_nettype wire
