// tb_skmap_tree_cocotb_top.sv
// System verilog top for cocotb of the tree testbench: the twin of the vhdl
// testbench fw/tb/vhdl/skmap/tb_py_skmap_tree, the module tree of
// test_skmap_tree_module.toml, simulated with Verilator.
//
// The tree itself is tb_skmap_tree_top.sv, the file the c++ twin
// tb_cpp_skmap_tree simulates too (tb_py_skmap_tree holds a symlink to it, one
// single wiring of the tree for both). What this top adds is the one thing a
// cocotb test needs and the c++ main does not: the latency of the tree under
// the name and with the value the bus protocol of the test counts.
//
// The bus is the plain signals of the tree top (no struct on the ports, a
// verilated packed struct has no children for cocotb), the python shim
// test_skmap_tree_module.py registers the record views of them
// (dut.ramface_rqst_i.en and friends), exactly like the record ports of the vhdl
// top. The same cocotb test file test_skmap_tree.py runs on both tops.
//
// The latency: tbskel.ramface reads RAMFACE_LATENCY from the dut and counts a
// reply LATENCY + 1 cycles after the request it issued the cycle before, which is
// what the vhdl tree does with its RAMFACE_LATENCY generic. tb_skmap_tree_top.sv
// names the very same number RAMFACE_LATENCY (both are `4 + the latency of a
// single module + the latency of the reply combine of the whole tree`, see the
// header of that file), so this top only has to carry the value over, under the
// name the test reads. The default below is the default of the tree top, which is
// the default of the RAMFACE_LATENCY generic of the vhdl top.

`default_nettype none

module tb_skmap_tree_cocotb_top
  import sksv_ramface_pkg::*;
  import sksv_skmap_pkg::*; #(
  // the tree (the generics of the vhdl testbench, the names of the tree top)
  parameter int unsigned TREE_DEPTH        = 16,
  parameter int unsigned TREE_WIDTH        = 15,
  parameter int unsigned SKMAP_BYTE_ALIGN  = 1,
  parameter int unsigned TOTAL_MODULES     = TREE_DEPTH+TREE_WIDTH-1,
  parameter int unsigned RAMFACE_ADDR_W     = 30,
  parameter int unsigned RAMFACE_DATA_W     = 32,
  parameter int unsigned RAMFACE_WREN_W     = RAMFACE_DATA_W/8,
  // the latency the bus protocol counts, what tbskel.ramface reads from the dut
  // (the RAMFACE_LATENCY generic of the vhdl top, see the comment above)
  parameter int unsigned RAMFACE_LATENCY   =
      4 + RAMFACE_REGS_LATENCY
        + sksv_ramface_pkg::ramface_rply_combine_get_latency(2)
        + sksv_ramface_pkg::ramface_rply_combine_get_latency(TOTAL_MODULES)
) (
  input  wire logic                     clk_i,

  // the register face (the ramface_ce_i/ramface_rqst_i/ramface_rply_o records of
  // the vhdl top, as the plain signals the shim maps its views on)
  input  wire logic                     ramface_ce_i,
  input  wire logic                     ramface_rqst_vld_i,
  input  wire logic [RAMFACE_ADDR_W-1:0] ramface_rqst_addr_i,
  input  wire logic [RAMFACE_WREN_W-1:0] ramface_rqst_wren_i,
  input  wire logic [RAMFACE_DATA_W-1:0] ramface_rqst_data_i,
  output logic                          ramface_rply_vld_o,
  output logic                          ramface_rply_error_o,
  output logic [RAMFACE_DATA_W-1:0]      ramface_rply_data_o
);

  tb_skmap_tree_top #(
    .TREE_DEPTH        (TREE_DEPTH),
    .TREE_WIDTH        (TREE_WIDTH),
    .SKMAP_BYTE_ALIGN  (SKMAP_BYTE_ALIGN),
    .TOTAL_MODULES     (TOTAL_MODULES),
    .RAMFACE_ADDR_W     (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W     (RAMFACE_DATA_W),
    .RAMFACE_WREN_W     (RAMFACE_WREN_W),
    // the same number under the other name, see the comment above
    .RAMFACE_LATENCY    (RAMFACE_LATENCY)
  ) i_tb_skmap_tree_top (
    .clk_i              (clk_i),
    .ramface_ce_i        (ramface_ce_i),
    .ramface_rqst_vld_i  (ramface_rqst_vld_i),
    .ramface_rqst_addr_i (ramface_rqst_addr_i),
    .ramface_rqst_wren_i (ramface_rqst_wren_i),
    .ramface_rqst_data_i (ramface_rqst_data_i),
    .ramface_rply_vld_o  (ramface_rply_vld_o),
    .ramface_rply_error_o(ramface_rply_error_o),
    .ramface_rply_data_o (ramface_rply_data_o)
  );

endmodule

`default_nettype wire
