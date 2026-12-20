#!/usr/bin/env sh
# run the sksv_fifo_fwft testbench with verilator
# (replica of the tb run.sh: the dependency list is the fixed list of sources,
#  given in compilation order below)
#
# the xpm simulation model is the system verilog implementation of the
# installed AMDDesignTools (the same source the Vivado library uses); the two
# defines disable the SVA of the xpm files, which verilator 5.020 cannot
# parse:
#   DISABLE_XPM_ASSERTIONS : the assertion blocks of xpm_fifo.sv
#   OBSOLETE               : the assertion blocks of xpm_cdc.sv

# a failed verilation must stop the run, otherwise the binary of the previous
# run is executed and reports a pass for sources that did not even compile
set -eu

cd "$(dirname "$0")" || exit 1
ROOT=../../../../../

XPM=/mnt/c/AMDDesignTools/2025.2/data/ip/xpm
LIB_SV=$ROOT/fw/lib/sv
XPM_SIM=$ROOT/fw/tb/sv/xpm/xpm_sim
TOP=tb_fifo_fwft

# the verilator simulation copy of the xpm models (a sed shim on xpm_memory.sv,
# the xpm fifo stores its memory in a xpm_memory_base)
sh $ROOT/fw/tb/sv/xpm/prepare_xpm.sh

VERILATOR_ARGS="
  --cc
  --exe
  --build
  --no-timing
  -Wall
  -Wno-fatal
  -Wno-UNUSEDSIGNAL
  -Wno-UNUSEDPARAM
  -Wno-BLKSEQ
  -Wno-DECLFILENAME
  -Wno-MULTIDRIVEN
  -Wno-PINMISSING
  -Wno-PINCONNECTEMPTY
  -Wno-VARHIDDEN
  -Wno-CASEINCOMPLETE
  -Wno-WIDTHEXPAND
  -Wno-WIDTHTRUNC
  -Wno-WIDTHCONCAT
  -Wno-UNOPTFLAT
  -Wno-GENUNNAMED
  -Wno-IMPLICIT
  -DDISABLE_XPM_ASSERTIONS
  -DOBSOLETE
  -DONESPIN
  --top-module $TOP
  $XPM/../../verilog/src/glbl.v
  $XPM/xpm_cdc/hdl/xpm_cdc.sv
  $XPM/xpm_fifo/hdl/xpm_fifo.sv
  $XPM_SIM/xpm_memory.sv
  $LIB_SV/pkg/sksv_basic_pkg.sv
  $LIB_SV/ram/ram_pkg.sv
  $LIB_SV/fifo/sksv_fifo_fwft.sv
  $TOP.sv
  tb_main.cpp
"

# ./run.sh dump also writes tb_fifo_fwft.vcd (viewable with gtkwave)
if [ "${1:-}" = "dump" ]; then
  VERILATOR_ARGS="$VERILATOR_ARGS --trace"
fi

verilator $VERILATOR_ARGS -Mdir obj_dir || exit 1
./obj_dir/V$TOP
