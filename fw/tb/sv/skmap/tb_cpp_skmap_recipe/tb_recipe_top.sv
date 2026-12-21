// tb_recipe_top.sv
// Simulation top for the system verilog recipe testbench (c++ driver): the
// twin of the vhdl testbench fw/tb/vhdl/skmap/tb_py_skmap_module_recipe.
//
// The generated module (recipe_test_bench_module.sv, from the very toml the
// vhdl testbench uses) is instantiated with the generics of the vhdl run.py.
//
// The c++ api of this simulator does not reach the fields of a struct port, so this top
// exposes plain signals for everything the c++ testbench drives or samples:
// the ramface register face, the two external memory faces (the request
// structs are broken out, the reply structs are built from plain inputs) and
// all the *_i / *_o signals of the module.  The logic of the design is
// untouched; only the port form differs, exactly like the cocotb twin of this
// testbench (fw/tb/sv/skmap/tb_py_skmap_module_recipe) does for python.
//
// The generics carry the values of the vhdl run.py (RO_LEN=3, ...
// REGS_WT_INIT=15); run.sh passes the integer ones with -G.  The 1 bit ones
// (FLAGK1, FLAGK2, BIT_BOOL_RW_INIT) keep their default *here*: verilator
// hands a -G value as a 32 bit constant, which would truncate on a 1 bit
// parameter (the vhdl flow has no such problem, hence no run.py change).

`default_nettype none

module tb_recipe_top
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;
  // the ipkg package of the generated module (same file as the module, the
  // recipe constants can not change and are used here for the port widths)
  import recipe_test_bench_module_ipkg::*;
  #(
  // ---------------------------------------------------------------------------
  // the geometry parameters, the values of the vhdl run.py generics
  // ---------------------------------------------------------------------------
  parameter int unsigned RO_LEN          = 3,
  parameter int unsigned RO_VAL_W        = 12,
  parameter int unsigned RW_LEN          = 3,
  parameter int unsigned RW_VAL_W        = 12,
  parameter int unsigned MEM_RW_VAL_W    = 32,
  parameter int unsigned MEM_RW_LEN      = 32,
  parameter int unsigned MEM_RW_LATENCY  = 1,
  parameter int unsigned MEM_RO_WIDTH    = 32,
  parameter int unsigned MEM_RO_ADDR_W   = 3,
  parameter int unsigned MEM_RO_LATENCY  = 1,
  parameter int unsigned SKMAP_BYTE_ALIGN = 4,
  parameter int unsigned RAMFACE_ADDR_W   = 12,  // the vhdl RAMFACE_ADDR_W
  parameter int unsigned RAMFACE_DATA_W   = 32,  // the vhdl RAMFACE_DATA_W (the
                                                // generated module has no default for it)
  parameter int unsigned REGS_WT_INIT    = 15,
  // 1 bit generics: -G would hand 32 bit constants, truncate; set them here
  parameter logic [1-1:0] BIT_BOOL_RW_INIT = 1'b1,
  parameter bit FLAGK1 = 1'b0,
  parameter bit FLAGK2 = 1'b1,
  // derived widths (the same expressions the generated module uses for its
  // ports; a local copy for the plain top signals)
  parameter int unsigned REG_S_RC_W       = sksv_basic_pkg::ceil_div(INT_33, 5), // INT_33 from the ipkg package
  parameter int unsigned MEM_RW_ADDR_W    = (MEM_RW_LEN <= 1) ? 1 : $clog2(MEM_RW_LEN),
  parameter int unsigned MEM_RO_ADDR_W_MAX = (((2 ** MEM_RO_ADDR_W) <= 1) ? 1 : $clog2(2 ** MEM_RO_ADDR_W))
) (
  input  wire logic clk_i,

  // ---------------------------------------------------------------------
  // the ramface register face (plain view of Ramface::rqst_t / rply_t)
  // ---------------------------------------------------------------------
  input  wire logic        ramface_ce_i,
  input  wire logic        ramface_rqst_vld_i,
  input  wire logic [RAMFACE_ADDR_W-1:0] ramface_rqst_addr_i,
  input  wire logic [RAMFACE_DATA_W/8-1:0] ramface_rqst_wren_i,
  input  wire logic [RAMFACE_DATA_W-1:0] ramface_rqst_data_i,
  output logic        ramface_rply_vld_o,
  output logic        ramface_rply_error_o,
  output logic [RAMFACE_DATA_W-1:0] ramface_rply_data_o,

  // ---------------------------------------------------------------------
  // the design inputs (the *_i of the module, driven by tb_main.cpp)
  // ---------------------------------------------------------------------
  input  wire logic        bit_bool_rc_i,
  input  wire logic        bit_ro_i,
  input  wire logic [RO_LEN-1:0][RO_VAL_W-1:0] regs_ro_i,
  input  wire logic [RW_LEN-1:0][RW_VAL_W-1:0] regs_rc_i,
  input  wire logic [REG_S_RC_W-1:0]      reg_s_rc_i,
  input  wire logic        debug_flag0_i,
  input  wire logic        info_flag1_i,
  input  wire logic        warn_flag2_i,
  input  wire logic        error_flag3_i,
  input  wire logic        fatal_flag4_i,
  input  wire logic [2:0]  debug_flag_vec_i,
  input  wire logic [MEM_RW_ADDR_W-1:0]   mem_rw_ptr_i,

  // ---------------------------------------------------------------------
  // the design outputs (the *_o of the module, sampled by tb_main.cpp)
  // ---------------------------------------------------------------------
  output logic        bit_bool_rc_clear_o,
  output logic        bit_bool_rw_o,
  output logic        bit_bool_wt_trigger_o,
  output logic        bit_bool_wt_o,
  output logic        bit_ro_clear_o,
  output logic        bit_wt_o,
  output logic [31:0] reg_u32_o,
  output logic [15:0] reg_s16_o,
  output logic        ctrl_flag_0_o,
  output logic        ctrl_flag_8_o,
  output logic [4:0]  ctrl_flag_16_vec_o,
  output logic [RW_LEN-1:0][RW_VAL_W-1:0] regs_rw_o,
  output logic [15:0] temp_o,
  output logic        regs_wt_trigger_o,
  output logic [4:0]  regs_wt_o,
  output logic [RW_LEN-1:0] regs_rc_clear_o,
  output logic        reg_s_rc_clear_o,

  // ---------------------------------------------------------------------
  // the external memories (plain view of the request structs, the c++
  // testbench implements the loopback ram of the vhdl test)
  // ---------------------------------------------------------------------
  output logic                         mem_rw_rqst_vld_o,
  output logic [MEM_RW_ADDR_W-1:0]     mem_rw_rqst_addr_o,
  output logic [MEM_RW_VAL_W/8-1:0]    mem_rw_rqst_wren_o,
  output logic [MEM_RW_VAL_W-1:0]      mem_rw_rqst_data_o,
  input  wire logic                         mem_rw_rply_vld_i,
  input  wire logic                         mem_rw_rply_error_i,
  input  wire logic [MEM_RW_VAL_W-1:0]      mem_rw_rply_data_i,

  output logic                         mem_ro_rqst_vld_o,   // rqst_ro_t: vld + addr
  output logic [MEM_RO_ADDR_W_MAX-1:0] mem_ro_rqst_addr_o,
  input  wire logic                         mem_ro_rply_vld_i,
  input  wire logic                         mem_ro_rply_error_i,
  input  wire logic [MEM_RO_WIDTH-1:0]      mem_ro_rply_data_i
);

  // ---------------------------------------------------------------------------
  // the ramface register face, plain <-> struct
  // ---------------------------------------------------------------------------
  Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_DATA_W/8)::rqst_t  ramface_rqst;
  Ramface #(RAMFACE_DATA_W)::rply_t                                  ramface_rply;

  assign ramface_rqst = '{vld:  ramface_rqst_vld_i,
                         wren: ramface_rqst_wren_i,
                         addr: ramface_rqst_addr_i,
                         data: ramface_rqst_data_i};
  assign ramface_rply_vld_o   = ramface_rply.vld;
  assign ramface_rply_error_o = ramface_rply.error;
  assign ramface_rply_data_o  = ramface_rply.data;

  // ---------------------------------------------------------------------------
  // the external memory faces, plain <-> struct
  // ---------------------------------------------------------------------------
  Ramface #(MEM_RW_VAL_W, MEM_RW_ADDR_W, MEM_RW_VAL_W/8)::rqst_t mem_rw_rqst;
  Ramface #(MEM_RW_VAL_W)::rply_t                                mem_rw_rply;
  Ramface #(MEM_RO_WIDTH, MEM_RO_ADDR_W_MAX)::rqst_ro_t          mem_ro_rqst;
  Ramface #(MEM_RO_WIDTH)::rply_t                                mem_ro_rply;

  // the dut drives the request structs, the plain ports expose their fields
  assign mem_rw_rqst_vld_o  = mem_rw_rqst.vld;
  assign mem_rw_rqst_addr_o = mem_rw_rqst.addr;
  assign mem_rw_rqst_wren_o = mem_rw_rqst.wren;
  assign mem_rw_rqst_data_o = mem_rw_rqst.data;
  assign mem_ro_rqst_vld_o  = mem_ro_rqst.vld;
  assign mem_ro_rqst_addr_o = mem_ro_rqst.addr;
  // the c++ testbench drives the plain reply signals, the structs go to the dut
  assign mem_rw_rply = '{vld:   mem_rw_rply_vld_i,
                         error: mem_rw_rply_error_i,
                         data:  mem_rw_rply_data_i};

  assign mem_ro_rply = '{vld:   mem_ro_rply_vld_i,
                         error: mem_ro_rply_error_i,
                         data:  mem_ro_rply_data_i};

  // ---------------------------------------------------------------------------
  // the module under test (the recipe of the vhdl testbench)
  // ---------------------------------------------------------------------------
  recipe_test_bench_module #(
    .BASE_ADDR        (0),
    .SKMAP_BYTE_ALIGN (SKMAP_BYTE_ALIGN),
    .RAMFACE_ADDR_W    (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W    (RAMFACE_DATA_W),
    .RO_LEN           (RO_LEN),
    .RO_VAL_W         (RO_VAL_W),
    .RW_LEN           (RW_LEN),
    .RW_VAL_W         (RW_VAL_W),
    .MEM_RW_VAL_W     (MEM_RW_VAL_W),
    .MEM_RW_LEN       (MEM_RW_LEN),
    .MEM_RW_LATENCY   (MEM_RW_LATENCY),
    .MEM_RO_WIDTH     (MEM_RO_WIDTH),
    .MEM_RO_ADDR_W    (MEM_RO_ADDR_W),
    .MEM_RO_LATENCY   (MEM_RO_LATENCY),
    .FLAGK1           (FLAGK1),
    .FLAGK2           (FLAGK2),
    .BIT_BOOL_RW_INIT (BIT_BOOL_RW_INIT),
    .REGS_WT_INIT     (REGS_WT_INIT)
  ) dut (
    .clk_i             (clk_i),
    .ramface_ce_i       (ramface_ce_i),
    .ramface_rqst_i     (ramface_rqst),
    .ramface_rply_o     (ramface_rply),

    .bit_bool_rc_i     (bit_bool_rc_i),
    .bit_bool_rc_clear_o(bit_bool_rc_clear_o),
    .bit_bool_rw_o     (bit_bool_rw_o),
    .bit_bool_wt_trigger_o(bit_bool_wt_trigger_o),
    .bit_bool_wt_o     (bit_bool_wt_o),
    .bit_ro_clear_o    (bit_ro_clear_o),
    .bit_ro_i          (bit_ro_i),
    .bit_wt_o          (bit_wt_o),
    .reg_u32_o         (reg_u32_o),
    .reg_s16_o         (reg_s16_o),
    .ctrl_flag_0_o     (ctrl_flag_0_o),
    .ctrl_flag_8_o     (ctrl_flag_8_o),
    .ctrl_flag_16_vec_o(ctrl_flag_16_vec_o),
    .regs_ro_i         (regs_ro_i),
    .regs_rw_o         (regs_rw_o),
    .temp_o            (temp_o),
    .regs_wt_trigger_o (regs_wt_trigger_o),
    .regs_wt_o         (regs_wt_o),
    .regs_rc_clear_o   (regs_rc_clear_o),
    .regs_rc_i         (regs_rc_i),
    .reg_s_rc_clear_o  (reg_s_rc_clear_o),
    .reg_s_rc_i        (reg_s_rc_i),
    .debug_flag0_i     (debug_flag0_i),
    .info_flag1_i      (info_flag1_i),
    .warn_flag2_i      (warn_flag2_i),
    .error_flag3_i     (error_flag3_i),
    .fatal_flag4_i     (fatal_flag4_i),
    .debug_flag_vec_i  (debug_flag_vec_i),
    .mem_rw_ptr_i      (mem_rw_ptr_i),

    .mem_rw_rqst_o     (mem_rw_rqst),
    .mem_rw_rply_i     (mem_rw_rply),
    .mem_ro_rqst_o     (mem_ro_rqst),
    .mem_ro_rply_i     (mem_ro_rply)
  );

endmodule
