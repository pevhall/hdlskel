// sksv_reduce_bitwise_tree.sv
// Replica of the VHDL reduce_bitwise_tree.vhd (fw/lib/vhdl/reduce_bitwise_tree.vhd).
//
// Pipelined reduction tree: FANIN = ceil_root(SRC_LEN, LATENCY) inputs are
// reduced per stage and per LATENCY clock cycles the SRC_LEN inputs are
// reduced to one word. Only the first ceil_div(prev_len, FANIN) entries of
// each level are meaningful (as in the VHDL, the remaining entries keep stale
// values and are never used by the next level).
//
// A general purpose module (it reduces words, it knows nothing about the ramface
// protocol), so it lives in fw/lib/sv and not in fw/lib/sv/ramface. The op enum
// and the latency model of the VHDL reduce_bitwise_tree_ipkg are still in
// sksv_ramface_pkg.

`default_nettype none

module sksv_reduce_bitwise_tree
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter sksv_ramface_pkg::ramface_reduce_bitwise_op_t OP = sksv_ramface_pkg::RAMFACE_RED_BIT_OR,
  parameter int unsigned DATA_W  = 8,
  parameter int unsigned SRC_LEN = 4,
  parameter int unsigned LATENCY = sksv_ramface_pkg::ramface_reduce_bitwise_tree_get_latency(SRC_LEN)
) (
  input  wire logic              clk_i,
  input  wire logic              ce_i,

  input  wire logic [DATA_W-1:0] src_vec_data_i [0:SRC_LEN-1],
  output logic  [DATA_W-1:0]     dst_data_o
);

  // elaboration check (replica of the VHDL architecture asserts), a final
  // block for the reason explained in sksv_mux_1hot.sv
  final begin
    if (SRC_LEN != 1 && LATENCY == 0)
      $fatal(1, "sksv_reduce_bitwise_tree: SRC_LEN = %0d requires LATENCY > 0", SRC_LEN);
  end

  if (SRC_LEN == 1) begin : g_single
    assign dst_data_o = src_vec_data_i[0];
  end else begin : g_tree

    localparam int unsigned FANIN = sksv_basic_pkg::ceil_root(SRC_LEN, LATENCY);

    logic [DATA_W-1:0] z [1:LATENCY][0:SRC_LEN-1];

    // number of valid entries at a given level of the tree
    function automatic int unsigned lvl_len(input int unsigned lvl);
      int unsigned l = SRC_LEN;
      for (int i = 0; i < int'(lvl); i++) l = sksv_basic_pkg::ceil_div(l, FANIN);
      return l;
    endfunction

    // replica of the reduce_step function for one result entry at `lvl`
    // (level 0 is the combinational input)
    function automatic logic [DATA_W-1:0] reduce_step(
  input  int unsigned lvl,
  input  int unsigned r_idx
    );
      int unsigned pl  = lvl_len(lvl-1);
      int unsigned base = FANIN*r_idx;
      logic [DATA_W-1:0] acc = (OP == sksv_ramface_pkg::RAMFACE_RED_BIT_AND) ? '1 : '0;
      for (int v = 0; (v < int'(FANIN)) && ((base + v) < int'(pl)); v++) begin
        logic [DATA_W-1:0] dat;
        if (lvl == 1) dat = src_vec_data_i[base+v];
        else          dat = z[lvl-1][base+v];
        unique case (OP)
          sksv_ramface_pkg::RAMFACE_RED_BIT_OR : acc |= dat;
          sksv_ramface_pkg::RAMFACE_RED_BIT_AND: acc &= dat;
          sksv_ramface_pkg::RAMFACE_RED_BIT_XOR: acc ^= dat;
        endcase
      end
      return acc;
    endfunction

    always_ff @(posedge clk_i) begin
      if (ce_i) begin
        // blocking assignments with descending levels: z[lvl] reads z[lvl-1]
        // before z[lvl-1] is updated, equivalent to the VHDL non blocking
        // assignments (verilator does not allow delayed assignments to arrays
        // inside for loops)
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

    assign dst_data_o = z[LATENCY][0];

  end : g_tree

endmodule

`default_nettype wire
