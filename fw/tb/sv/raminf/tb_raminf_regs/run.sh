#!/usr/bin/env sh
# run the raminf regs testbench with verilator
# (replica of the ramface tb run.sh: the dependency list is the fixed list of
#  raminf sources, given in compilation order below)

# a failed verilation must stop the run, otherwise the binary of the previous
# run is executed and reports a pass for sources that did not even compile
set -eu

cd "$(dirname "$0")" || exit 1
ROOT=../../../../../

LIB=$ROOT/fw/lib/sv/raminf
TOP=tb_raminf_regs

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
  $LIB/raminf_pkg.sv
  $LIB/raminf_delay_fixed.sv
  $LIB/raminf_reduce_bitwise_tree.sv
  $LIB/raminf_reduce_num_tree.sv
  $LIB/raminf_mux_1hot.sv
  $LIB/raminf_rqst_local_decode.sv
  $LIB/raminf_map_local.sv
  $LIB/raminf_regs_k.sv
  $LIB/raminf_regs_rw.sv
  $LIB/raminf_rply_combine.sv
  $TOP.sv
  tb_main.cpp
"

# ./run.sh dump also writes tb_raminf_regs.vcd (viewable with gtkwave)
if [ "${1:-}" = "dump" ]; then
  VERILATOR_ARGS="$VERILATOR_ARGS --trace"
fi

verilator $VERILATOR_ARGS -Mdir obj_dir || exit 1
./obj_dir/V$TOP
