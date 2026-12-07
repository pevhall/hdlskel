// sksv_ramface_rply_combine.sv
// Replica of the VHDL ramface_rply_combine.vhd
// (fw/lib/vhdl/ramface/ramface_rply_combine.vhd).
//
// Combines the replies of WRKR_LEN workers (only one of them may reply with
// vld in a given cycle, a multi drive is reported with error). The VHDL
// flattens the ramface_rply_t records (en, fail, data) and routes them
// through a mux_1hot; the struct Ramface::rply_t is already flat so the struct
// itself is routed (vld <-> en at the flat lsb is equivalent, the combined vld
// is taken from the select reduction of the mux as in the VHDL).
//
// The VHDL generic WRKR_VEC_LATENCY (integer_vector, one reply latency per
// worker, NULL = pass through) is mapped to the parameters
// WRKR_VEC_LATENCY_EN and WRKR_VEC_LATENCY_FLAT: one 8 bit field per worker,
// worker ii latency at WRKR_VEC_LATENCY_FLAT[ii*8 +: 8] (the convention of
// this library: the integer_vector generics of the VHDL travel as flat packed
// parameters).

`default_nettype none

module sksv_ramface_rply_combine
  import sksv_ramface_pkg::*; #(
  parameter int unsigned RAMFACE_DATA_W = 64,
  parameter int unsigned WRKR_LEN      = 2,
  parameter int unsigned LATENCY       = 1,
  parameter bit          WRKR_VEC_LATENCY_EN = 0,
  parameter logic [(WRKR_LEN > 0 ? WRKR_LEN : 1)*8-1:0] WRKR_VEC_LATENCY_FLAT = '0
) (
  input  wire logic                           clk_i,
  input  wire logic                           ce_i,

  input  wire Ramface #(RAMFACE_DATA_W)::rply_t wrkr_rply_i [0:WRKR_LEN-1],
  output Ramface #(RAMFACE_DATA_W)::rply_t      mstr_rply_o
);

  typedef Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_t; // alias, must not shadow the class member name (verilator $bits bug)

  localparam int unsigned FLAT_W = RAMFACE_DATA_W + 2; // = $bits(rply_t) = get_flat_w (en, fail, data); $bits on a class typedef alias hits a verilator 5.020 internal error, so the width is written out

  // elaboration check (replica of the VHDL architecture asserts), final
  // block for the reason explained in sksv_mux_1hot.sv
  final begin
    if ((WRKR_LEN > 1) && (LATENCY < 1))
      $fatal(1, "sksv_ramface_rply_combine: misconfigured (WRKR_LEN = %0d requires LATENCY >= 1)", WRKR_LEN);
  end

  // replica of the VHDL generic WRKR_VEC_LATENCY(ii)
  function automatic int unsigned priv_wrkr_latency(input int unsigned idx);
    return int'(WRKR_VEC_LATENCY_FLAT[idx*8 +: 8]);
  endfunction

  // replica of the maximum the VHDL takes over WRKR_VEC_LATENCY (an
  // elaboration time constant: it feeds the DELAY parameters of the delays)
  function automatic int unsigned priv_max_latency();
    int unsigned m = 0;
    for (int ii = 0; ii < int'(WRKR_LEN); ii++) begin
      if (priv_wrkr_latency(ii) > m) m = priv_wrkr_latency(ii);
    end
    return m;
  endfunction
  localparam int unsigned MAX_LATENCY = priv_max_latency();

  // the delays below align the workers to the maximum worker latency, the
  // mux adds its own LATENCY on top (as in the VHDL)

  ramface_rply_t matched_wrkr_rply [0:WRKR_LEN-1];

  if (!WRKR_VEC_LATENCY_EN) begin : g_matched_pass
    always_comb begin
      for (int idx = 0; idx < int'(WRKR_LEN); idx++) matched_wrkr_rply[idx] = wrkr_rply_i[idx];
    end
  end else begin : g_matched_delay
    for (genvar ii = 0; ii < int'(WRKR_LEN); ii++) begin : gl_delay
      localparam int unsigned DELAY = MAX_LATENCY - priv_wrkr_latency(ii);
      logic [FLAT_W-1:0] wrkr_rply_flat;
      logic [FLAT_W-1:0] matched_wrkr_rply_flat;
      assign wrkr_rply_flat = FLAT_W'(wrkr_rply_i[ii]);
      sksv_delay_fixed #(
        .DELAY     (DELAY),
        .DATA_W    (FLAT_W)
      ) i_delay_fixed (
        .clk_i      (clk_i),
        .ce_i       (ce_i),
        .src_data_i (wrkr_rply_flat),
        .dst_data_o (matched_wrkr_rply_flat)
      );
      assign matched_wrkr_rply[ii] = ramface_rply_t'(matched_wrkr_rply_flat);
    end : gl_delay
  end : g_matched_delay

  logic [WRKR_LEN-1:0] matched_wrkr_rply_vec_en_bits;
  logic [FLAT_W-1:0]   matched_wrkr_rply_vec_flat [0:WRKR_LEN-1];
  always_comb begin
    for (int idx = 0; idx < int'(WRKR_LEN); idx++) begin
      matched_wrkr_rply_vec_en_bits[idx] = matched_wrkr_rply[idx].vld;
      matched_wrkr_rply_vec_flat[idx]    = FLAT_W'(matched_wrkr_rply[idx]);
    end
  end

  logic                       mstr_rply_flat_multi_drive;
  logic [FLAT_W-1:0]          mstr_rply_flat;
  logic                       mstr_rply_en;

  sksv_mux_1hot #(
    .DATA_W          (FLAT_W),
    .SRC_LEN         (WRKR_LEN),
    .LATENCY         (LATENCY)
  ) i_mux (
    .clk_i             (clk_i),
    .ce_i              (ce_i),
    .src_sel_1hot_i    (matched_wrkr_rply_vec_en_bits),
    .src_vec_data_i    (matched_wrkr_rply_vec_flat),
    .dst_sel_error_o   (mstr_rply_flat_multi_drive),
    .dst_sel_or_reduce_o (mstr_rply_en),
    .dst_data_o        (mstr_rply_flat)
  );

  always_comb begin
    ramface_rply_t mstr_rply_v;
    mstr_rply_v         = ramface_rply_t'(mstr_rply_flat);
    mstr_rply_v.error   = mstr_rply_v.error | mstr_rply_flat_multi_drive;
    mstr_rply_v.vld     = mstr_rply_en;
    mstr_rply_o         = mstr_rply_v;
  end

endmodule

`default_nettype wire
