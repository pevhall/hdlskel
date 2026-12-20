#!/usr/bin/env sh
# prepare the simulation copy of the xilinx xpm system verilog models
# (AMDDesignTools .../data/ip/xpm/*/hdl/*.sv) for verilator:
#
#   * xpm_memory.sv is copied with a sed shim replacing the Verilog-1995
#     "deassign <hier ref>;" statements of the ecc status blocks with an empty
#     block: verilator 5.020 cannot parse a deassign, the blocks are in the
#     ecc generate branches, which never elaborate with ecc_mode no_ecc.
#   * the other files are used in place by the run.sh of the testbenches.
#
# The three knobs the testbenches pass to verilator on top of this:
#   -DDISABLE_XPM_ASSERTIONS  assertion blocks of xpm_fifo.sv / xpm_memory.sv
#   -DOBSOLETE                the SVA blocks of xpm_cdc.sv / xpm_*.sv
#   -DONESPIN                 the glbl.GSR references of xpm_cdc.sv
# plus --no-timing and the glbl.v of the install on the source list.

set -eu

XPM_SRC=${XPM_SRC:-/mnt/c/AMDDesignTools/2025.2/data/ip/xpm}

cd "$(dirname "$0")" || exit 1
mkdir -p xpm_sim

if [ ! -f xpm_sim/xpm_memory.sv ] || [ "$XPM_SRC/xpm_memory/hdl/xpm_memory.sv" -nt xpm_sim/xpm_memory.sv ]; then
  sed -E 's/^([[:space:]]*)deassign[[:space:]]+[^;]+;/\1begin end/' \
    "$XPM_SRC/xpm_memory/hdl/xpm_memory.sv" > xpm_sim/xpm_memory.sv
fi
