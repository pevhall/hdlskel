// sksv_reduce_num_tree.sv
// Replica of the VHDL reduce_num_tree.vhd (fw/lib/vhdl/reduce_num_tree.vhd).
//
// Pipelined reduction tree for numbers (add / max / min), same structure as
// sksv_reduce_bitwise_tree.
//
// A general purpose module (it reduces numbers, it knows nothing about the
// ramface protocol), so it lives in fw/lib/sv and not in fw/lib/sv/ramface. The
// op enum and the latency model of the VHDL reduce_num_tree_ipkg are still in
// sksv_ramface_pkg.

`default_nettype none

module sksv_reduce_num_tree
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter sksv_ramface_pkg::ramface_reduce_num_op_t OP = sksv_ramface_pkg::RAMFACE_RED_NUM_ADD,
  parameter int unsigned NUM_W   = 8,
  parameter int unsigned SRC_LEN = 4,
  parameter int unsigned LATENCY = sksv_ramface_pkg::ramface_reduce_num_tree_get_latency(SRC_LEN)
) (
  input  wire logic                    clk_i,
  input  wire logic                    ce_i,

  input  wire logic signed [NUM_W-1:0] src_vec_num_i [0:SRC_LEN-1],
  output logic  signed [NUM_W-1:0]     dst_num_o
);

  // elaboration check (replica of the VHDL architecture asserts), a final
  // block for the reason explained in sksv_mux_1hot.sv
  final begin
    if (SRC_LEN != 1 && LATENCY == 0)
      $fatal(1, "sksv_reduce_num_tree: SRC_LEN = %0d requires LATENCY > 0", SRC_LEN);
  end

  if (SRC_LEN == 1) begin : g_single
    assign dst_num_o = src_vec_num_i[0];
  end else begin : g_tree

    localparam int unsigned OPS_PER_STEP = sksv_basic_pkg::ceil_root(SRC_LEN, LATENCY);

    logic signed [NUM_W-1:0] z [1:LATENCY][0:SRC_LEN-1];

    function automatic int unsigned lvl_len(input int unsigned lvl);
      int unsigned l = SRC_LEN;
      for (int i = 0; i < int'(lvl); i++) l = sksv_basic_pkg::ceil_div(l, OPS_PER_STEP);
      return l;
    endfunction

    function automatic logic signed [NUM_W-1:0] reduce_step(
  input  int unsigned lvl,
  input  int unsigned r_idx
    );
      int unsigned pl   = lvl_len(lvl-1);
      int unsigned base = OPS_PER_STEP*r_idx;
      logic signed [NUM_W-1:0] acc;
      int unsigned got = 0;
      acc = '0;
      for (int v = 0; (v < int'(OPS_PER_STEP)) && ((base + v) < int'(pl)); v++) begin
        logic signed [NUM_W-1:0] num;
        if (lvl == 1) num = src_vec_num_i[base+v];
        else          num = z[lvl-1][base+v];
        unique case (OP)
          sksv_ramface_pkg::RAMFACE_RED_NUM_ADD: acc = acc + num;
          sksv_ramface_pkg::RAMFACE_RED_NUM_MAX: if ((got == 0) || (num > acc)) acc = num;
          sksv_ramface_pkg::RAMFACE_RED_NUM_MIN: if ((got == 0) || (num < acc)) acc = num;
        endcase
        got = 1;
      end
      return acc;
    endfunction

    always_ff @(posedge clk_i) begin
      if (ce_i) begin
        // blocking with descending levels (see sksv_reduce_bitwise_tree)
        // the level length is stored in a variable: verilator 5.020 miscompiles
        // function calls in loop conditions (the function counter increment is
        // hoisted out of the loop, producing an endless loop in the C++ model)
        for (int lvl = int'(LATENCY); lvl >= 1; lvl--) begin
          int unsigned lvl_r_len;
          lvl_r_len = lvl_len(lvl);
          for (int r = 0; r < int'(lvl_r_len); r++) begin
            z[lvl][r] = reduce_step(lvl, r);
          end
        end
      end
    end

    assign dst_num_o = z[LATENCY][0];

  end : g_tree

endmodule

`default_nettype wire
