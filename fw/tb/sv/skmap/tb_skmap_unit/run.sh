#!/usr/bin/env sh
# run the skmap unit testbench with verilator
# (replica of the skmap vhdl tb run.sh: the dependency list is the fixed list
#  of skmap + raminf system verilog sources, given in compilation order below)

# a failed verilation must stop the run, otherwise the binary of the previous
# run is executed and reports a pass for sources that did not even compile
set -eu

cd "$(dirname "$0")" || exit 1
ROOT=../../../../../

LIB_SV=$ROOT/fw/lib/sv
LIB_RAMINF=$ROOT/fw/lib/sv/raminf
LIB_SKMAP=$ROOT/fw/lib/sv/skmap
TOP=tb_skmap_unit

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
  $LIB_SV/pkg/basic_pkg.sv
  $LIB_RAMINF/raminf_pkg.sv
  $LIB_SKMAP/skmap_pkg.sv
  $LIB_SV/delay_const.sv
  $LIB_SV/reduce_tree_bitwise.sv
  $LIB_SV/reduce_tree_num.sv
  $LIB_SV/mux_sel_1hot.sv
  $LIB_RAMINF/raminf_rqst_local_decode.sv
  $LIB_RAMINF/raminf_map_local.sv
  $LIB_RAMINF/raminf_regs_k.sv
  $LIB_RAMINF/raminf_regs_rw.sv
  $LIB_RAMINF/raminf_rply_combine.sv
  $LIB_SKMAP/skmap_unit.sv
  $TOP.sv
  tb_main.cpp
"

# ./run.sh dump also writes tb_skmap_unit.vcd (viewable with gtkwave)
if [ "${1:-}" = "dump" ]; then
  VERILATOR_ARGS="$VERILATOR_ARGS --trace"
fi

verilator $VERILATOR_ARGS -Mdir obj_dir || exit 1
./obj_dir/V$TOP
