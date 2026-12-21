#!/usr/bin/env sh
# run the ramface regs testbench with verilator
# (replica of the ramface tb run.sh: the dependency list is the fixed list of
#  ramface sources, given in compilation order below)

# a failed verilation must stop the run, otherwise the binary of the previous
# run is executed and reports a pass for sources that did not even compile
set -eu

cd "$(dirname "$0")" || exit 1
ROOT=../../../../../

LIB_SV=$ROOT/fw/lib/sv
LIB=$ROOT/fw/lib/sv/ramface
TOP=tb_ramface_regs

VERILATOR_ARGS="
  --cc
  --exe
  --build
  -Wall
  -Wno-UNUSEDSIGNAL
  -Wno-UNUSEDPARAM
  -Wno-BLKSEQ
  -Wno-DECLFILENAME
  -Wno-MULTIDRIVEN
  --top-module $TOP
  $LIB_SV/pkg/sksv_basic_pkg.sv
  $LIB/sksv_ramface_pkg.sv
  $LIB_SV/delay/sksv_delay_fixed.sv
  $LIB_SV/sksv_reduce_bitwise_tree.sv
  $LIB_SV/sksv_reduce_num_tree.sv
  $LIB_SV/sksv_mux_1hot.sv
  $LIB/sksv_ramface_rqst_local_decode.sv
  $LIB/sksv_ramface_map_local.sv
  $LIB/sksv_ramface_regs_k.sv
  $LIB/sksv_ramface_regs_rw.sv
  $LIB/sksv_ramface_rply_combine.sv
  $TOP.sv
  tb_main.cpp
"

# ./run.sh dump also writes tb_ramface_regs.vcd (viewable with gtkwave)
if [ "${1:-}" = "dump" ]; then
  VERILATOR_ARGS="$VERILATOR_ARGS --trace"
fi

verilator $VERILATOR_ARGS -Mdir obj_dir || exit 1
./obj_dir/V$TOP
