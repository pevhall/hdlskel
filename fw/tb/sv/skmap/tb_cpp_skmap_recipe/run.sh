#!/usr/bin/env bash
# Run the system verilog recipe testbench with verilator (c++ driver):
#   1. generate recipe_test_bench_module.sv from the recipe (the same toml the
#      vhdl testbench fw/tb/vhdl/skmap/tb_py_skmap_module_recipe simulates,
#      the python twin of this test is test_skmap_module_recipe.py),
#   2. verilate tb_recipe_top (the module with the plain signal ports for
#      verilator's c++ api) together with the c++ skmap driver
#      (sw/lib/cpp/skmap, like the skmap app in sw/app/skmap),
#   3. run tb_main.cpp: it drives the ramface bus through a
#      hdlskel::regio::Regio backend, implements the loopback memories and
#      the wt trigger flag replay of the python test and replays its asserts
#      through the c++ driver.
#
# The -G parameters are the generics of the vhdl run.py; the 1 bit ones
# (FLAGK1, FLAGK2, BIT_BOOL_RW_INIT) are left to the defaults of
# tb_recipe_top.sv (verilator hands -G values as 32 bit constants, which
# would truncate on a 1 bit parameter).
set -euo pipefail

cd "$(dirname "$0")"
ROOT=$(cd ../../../../.. && pwd)

RECIPE=recipe_test_bench_module.toml
GEN_SV=recipe_test_bench_module.sv
TOP=tb_recipe_top

# --- 1. the system verilog module, generated from the recipe ----------------
PYTHONPATH="$ROOT/pip/skmap/src" python3 "$ROOT/pip/skmap/src/generate_sv.py" "$RECIPE" "$GEN_SV"

# --- 2. verilate, build, run -------------------------------------------------
LIB_SV=$ROOT/fw/lib/sv
LIB_RAMFACE=$ROOT/fw/lib/sv/ramface
LIB_SKMAP=$ROOT/fw/lib/sv/skmap

# the c++ skmap driver (compiled into the simulation, the same sources the
# meson build of sw/ uses)
CPP_SKMAP=$ROOT/sw/lib/cpp/skmap
CPP_REGIO=$ROOT/sw/lib/cpp/regio
CPP_AUTOGEN=$ROOT/sw/lib/cpp/skmap_autogen_test
# the tabulate wrap directory name carries its version, so pick up whatever
# version meson fetched instead of hardcoding one (as sw/CMakeLists.txt does)
TABULATE_DIR=("$ROOT"/sw/subprojects/tabulate-*/include)
if [ ! -d "${TABULATE_DIR[0]}" ]; then
  echo "subprojects/tabulate-* not found: run \`meson setup <builddir>\` (or a cmake configure) in sw/ first to download the wraps" >&2
  exit 1
fi
TABULATE=${TABULATE_DIR[0]}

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
  -CFLAGS -std=c++20
  -CFLAGS -I$CPP_SKMAP/include
  -CFLAGS -I$CPP_REGIO/include
  -CFLAGS -I$CPP_AUTOGEN/include
  -CFLAGS -I$TABULATE
  -GRO_LEN=3
  -GRO_VAL_W=12
  -GRW_LEN=3
  -GRW_VAL_W=12
  -GMEM_RW_VAL_W=32
  -GMEM_RW_LEN=32
  -GMEM_RW_LATENCY=1
  -GMEM_RO_WIDTH=32
  -GMEM_RO_ADDR_W=3
  -GMEM_RO_LATENCY=1
  -GSKMAP_BYTE_ALIGN=4
  -GREGS_WT_INIT=15
  $LIB_SV/pkg/sksv_basic_pkg.sv
  $LIB_RAMFACE/sksv_ramface_pkg.sv
  $LIB_SKMAP/sksv_skmap_pkg.sv
  $LIB_SV/delay/sksv_delay_fixed.sv
  $LIB_SV/sksv_reduce_bitwise_tree.sv
  $LIB_SV/sksv_reduce_num_tree.sv
  $LIB_SV/sksv_mux_1hot.sv
  $LIB_RAMFACE/sksv_ramface_rqst_local_decode.sv
  $LIB_RAMFACE/sksv_ramface_map_local.sv
  $LIB_RAMFACE/sksv_ramface_regs_k.sv
  $LIB_RAMFACE/sksv_ramface_regs_rw.sv
  $LIB_RAMFACE/sksv_ramface_rply_combine.sv
  $LIB_SKMAP/sksv_skmap_module.sv
  $GEN_SV
  $TOP.sv
  tb_main.cpp
  $CPP_SKMAP/src/basic_types.cpp
  $CPP_SKMAP/src/external_mem.cpp
  $CPP_SKMAP/src/head.cpp
  $CPP_SKMAP/src/log.cpp
  $CPP_SKMAP/src/module.cpp
  $CPP_SKMAP/src/reg.cpp
  $CPP_REGIO/src/cache.cpp
  $CPP_REGIO/src/regio.cpp
  $CPP_AUTOGEN/src/recipe_test_bench_module.cpp
"

# `./run.sh dump` also writes tb_recipe_top.vcd (viewable with gtkwave)
if [ "${1:-}" = "dump" ]; then
  VERILATOR_ARGS="$VERILATOR_ARGS --trace"
fi

verilator $VERILATOR_ARGS -Mdir obj_dir || exit 1
./obj_dir/V$TOP
