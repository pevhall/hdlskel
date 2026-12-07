// sksv_mux_1hot.sv
// Replica of the VHDL mux_1hot.vhd (fw/lib/vhdl/mux_1hot.vhd).
//
// Multiplexer of SRC_LEN DATA_W wide sources selected by a one hot select,
// with LATENCY register stages:
//   * SRC_LEN = 1 and LATENCY = 0 : combinational pass
//   * LATENCY = 1                 : single register stage
//   * LATENCY > 1                 : one register stage of zero masking
//                                   followed by reduction trees with
//                                   LATENCY-1 stages (as in the VHDL)
//
// A general purpose module (a multiplexer of a one hot select, it knows nothing
// about the ramface protocol), so it lives in fw/lib/sv and not in
// fw/lib/sv/ramface. The latency model of the VHDL mux_1hot_ipkg is still in
// sksv_ramface_pkg.

`default_nettype none

module sksv_mux_1hot
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*; #(
  parameter int unsigned DATA_W   = 8,
  parameter int unsigned SRC_LEN  = 2,
  parameter int unsigned LATENCY  = sksv_ramface_pkg::ramface_mux_1hot_get_latency(SRC_LEN)
) (
  input  wire logic               clk_i,
  input  wire logic               ce_i,

  input  wire logic [SRC_LEN-1:0] src_sel_1hot_i,
  input  wire logic [DATA_W-1:0]  src_vec_data_i [0:SRC_LEN-1],
  output logic                    dst_sel_error_o,
  output logic                    dst_sel_or_reduce_o,
  output logic  [DATA_W-1:0]      dst_data_o
);

  if ((SRC_LEN == 1) && (LATENCY == 0)) begin : g_pass
    assign dst_data_o         = src_vec_data_i[0];
    assign dst_sel_or_reduce_o = src_sel_1hot_i[0];
    assign dst_sel_error_o     = 1'b0;

  end else if (LATENCY <= 1) begin : g_single_stage

    logic                      dst_sel_error     = 1'b0;
    logic                      dst_sel_or_reduce = 1'b0;
    logic [DATA_W-1:0]         dst_data          = '0;

    // elaboration check (replica of the VHDL architecture asserts): a FINAL
    // block, not an initial one, because Vivado synthesis ignores initial and
    // the check has to survive into synthesis. The simulation runs it when it
    // calls final() (the C++ tb_main calls final() right after the
    // construction, so a misconfiguration stops the run before its first
    // clock edge). Not an `assert final`: verilator 5.020 drops a final
    // assertion silently unless --assert is given, an if / $fatal always runs.
    final begin
      if (LATENCY != 1)
        $fatal(1, "sksv_mux_1hot: missconfigured, SRC_LEN = %0d LATENCY = %0d", SRC_LEN, LATENCY);
    end

    always_ff @(posedge clk_i) begin
      if (ce_i) begin
        logic got_sel;
        dst_sel_or_reduce = 1'b0;
        for (int ii = 0; ii < int'(SRC_LEN); ii++) begin
          if (src_sel_1hot_i[ii]) dst_sel_or_reduce = 1'b1;
        end

        dst_sel_error = 1'b0;
        dst_data      = '0;
        got_sel       = 1'b0;
        for (int ii = 0; ii < int'(SRC_LEN); ii++) begin
          if (src_sel_1hot_i[ii]) begin
            dst_sel_error = got_sel;
            got_sel       = 1'b1;
            dst_data      = src_vec_data_i[ii];
          end
        end
      end
    end

    assign dst_sel_error_o     = dst_sel_error;
    assign dst_sel_or_reduce_o = dst_sel_or_reduce;
    assign dst_data_o          = dst_data;

  end else begin : g_tree

    // one register stage of zero masking
    logic [DATA_W-1:0]     zeromask_data     [0:SRC_LEN-1];
    logic [SRC_LEN-1:0]    zeromask_sel_1hot = '0;

    initial begin
      for (int idx = 0; idx < int'(SRC_LEN); idx++) zeromask_data[idx] = '0;
    end

    always_ff @(posedge clk_i) begin
      if (ce_i) begin
        // non blocking: the reduce tree instances read zeromask_data and
        // zeromask_sel_1hot, they must see the values of the previous cycle
        // (VHDL signal assignment semantics: with blocking assignments the
        // value seen by the trees depends on the verilator evaluation order)
        zeromask_sel_1hot <= src_sel_1hot_i;
        for (int idx = 0; idx < int'(SRC_LEN); idx++) begin
          if (src_sel_1hot_i[idx]) zeromask_data[idx] <= src_vec_data_i[idx];
          else                     zeromask_data[idx] <= '0;
        end
      end
    end

    sksv_reduce_bitwise_tree #(
      .OP      (sksv_ramface_pkg::RAMFACE_RED_BIT_OR),
      .DATA_W  (DATA_W),
      .SRC_LEN (SRC_LEN),
      .LATENCY (LATENCY-1)
    ) i_reduce_bitwise_tree_data (
      .clk_i          (clk_i),
      .ce_i           (ce_i),
      .src_vec_data_i (zeromask_data),
      .dst_data_o     (dst_data_o)
    );

    logic [0:0] zeromask_sel_1hot_vec [0:SRC_LEN-1];
    always_comb begin
      for (int idx = 0; idx < int'(SRC_LEN); idx++) zeromask_sel_1hot_vec[idx] = {1'b0, zeromask_sel_1hot[idx]}[0:0];
    end

    logic [0:0] dst_sel_or_reduce_flat;
    sksv_reduce_bitwise_tree #(
      .OP      (sksv_ramface_pkg::RAMFACE_RED_BIT_OR),
      .DATA_W  (1),
      .SRC_LEN (SRC_LEN),
      .LATENCY (LATENCY-1)
    ) i_reduce_bitwise_tree_sel (
      .clk_i          (clk_i),
      .ce_i           (ce_i),
      .src_vec_data_i (zeromask_sel_1hot_vec),
      .dst_data_o     (dst_sel_or_reduce_flat)
    );
    assign dst_sel_or_reduce_o = dst_sel_or_reduce_flat[0];

    localparam int unsigned SUM_EN_W     = $clog2(SRC_LEN)+1;
    localparam int unsigned SUM_EN_SGN_W = SUM_EN_W+1;

    logic signed [SUM_EN_SGN_W-1:0] zeromask_sel_1hot_ext [0:SRC_LEN-1];
    always_comb begin
      for (int idx = 0; idx < int'(SRC_LEN); idx++) begin
        zeromask_sel_1hot_ext[idx] = $signed({{(SUM_EN_SGN_W-1){1'b0}}, zeromask_sel_1hot[idx]});
      end
    end

    logic signed [SUM_EN_SGN_W-1:0] dst_sel_sum;
    sksv_reduce_num_tree #(
      .OP      (sksv_ramface_pkg::RAMFACE_RED_NUM_ADD),
      .NUM_W   (SUM_EN_SGN_W),
      .SRC_LEN (SRC_LEN),
      .LATENCY (LATENCY-1)
    ) i_adder_tree (
      .clk_i        (clk_i),
      .ce_i         (ce_i),
      .src_vec_num_i(zeromask_sel_1hot_ext),
      .dst_num_o    (dst_sel_sum)
    );

    assign dst_sel_error_o = unsigned'(dst_sel_sum) > 1;

  end : g_tree

endmodule

`default_nettype wire
