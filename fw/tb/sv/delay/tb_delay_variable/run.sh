#!/usr/bin/env sh
# run the sksv_delay_variable testbench with verilator
# (replica of the tb_fifo_fwft run.sh, see its comments about the xpm sources
#  and the defines, and fw/tb/sv/xpm/prepare_xpm.sh for the sed shim)

# a failed verilation must stop the run, otherwise the binary of the previous
# run is executed and reports a pass for sources that did not even compile
set -eu

cd "$(dirname "$0")" || exit 1
ROOT=../../../../../

XPM=/mnt/c/AMDDesignTools/2025.2/data/ip/xpm
LIB_SV=$ROOT/fw/lib/sv
XPM_SIM=$ROOT/fw/tb/sv/xpm/xpm_sim
TOP=tb_delay_variable

# the verilator simulation copy of the xpm models (a sed shim on xpm_memory.sv,
# the ram of the wrapper is a xpm_memory_base)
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
  ${EXTRA_DEFS:+-D$EXTRA_DEFS}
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
  $LIB_SV/ram/ram_2port_simple.sv
  $LIB_SV/delay/sksv_delay_variable.sv
  $TOP.sv
  tb_main.cpp
"

# ./run.sh dump also writes tb_delay_variable.vcd (viewable with gtkwave);
# the extra arguments of the run reach the simulation, so ./run.sh dump
# +notrace skips the wave of the dump build and ./run.sh dump
# +trace_file=<name> names it (the harness of the dump build, tb_main.cpp)
if [ "${1:-}" = "dump" ]; then
  VERILATOR_ARGS="$VERILATOR_ARGS --trace"
fi

verilator $VERILATOR_ARGS -Mdir obj_dir || exit 1
./obj_dir/V$TOP "$@"
