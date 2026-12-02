from pathlib import Path
import argparse
import os

import skmap

def parse_args():
    parser = argparse.ArgumentParser(
        prog="Skmap recipe test bench (cocotb + verilator)",
        description="System verilog twin of the vhdl test bench "
                    "fw/tb/vhdl/skmap/tb_py_skmap_module_recipe, running the "
                    "same cocotb test file on the verilated module"
    )
    parser.add_argument(
        "-g", "--gui",
        action="store_true",
        help="Dump a vcd (verilator --trace), openable with surfer/gtkwave"
    )
    parser.add_argument(
        "-s", "--server",
        action="store_true",
        help="Run Regio Server"
    )
    return parser.parse_args()

args = parse_args()
run_server = args.server
gui        = args.gui

script_dir = Path(__file__).resolve().parent
# the project config is at the repository root, reached from the directory of
# this script so the run does not depend on the current directory
root_dir   = script_dir.parents[4]

# verilator 5.020 and cocotb 2.0: the verilator harness cocotb ships is written
# for the vpi api of verilator >= 5.024 (evalNeeded/doInertialPuts, the vpi
# callbacks are called by eval_step itself). cocotb_share holds a copy of that
# harness with the pre 5.024 main loop (the timed and value change callbacks are
# called explicitly, the way cocotb 1.9 did), so the verilated simulation runs
# with the installed verilator.
import cocotb_tools.config
cocotb_tools.config.share_dir = script_dir/'cocotb_share'
from cocotb_tools.runner import get_runner

name = 'recipe_test_bench_module'
module_recipe = script_dir / f'{name}.toml'

if 1:
    skmap.generate_sv_module(module_recipe, script_dir/f'{name}.sv')
    # the python driver of the recipe, under the name the shim
    # recipe_test_bench_module.py re-exports (the shim adds the record views
    # of the plain verilated signals, see its header comment)
    skmap.generate_py_module(module_recipe, script_dir/f'{name}_autogen.py')
if 0:
    import sys
    sys.exit()

TOP = 'tb_skmap_recipe_cocotb_top'

LIB_RAMINF = root_dir/'fw/lib/sv/raminf'
LIB_SKMAP  = root_dir/'fw/lib/sv/skmap'
sources = [
    LIB_RAMINF/'raminf_pkg.sv',
    LIB_SKMAP/'skmap_pkg.sv',
    LIB_RAMINF/'raminf_delay_fixed.sv',
    LIB_RAMINF/'raminf_reduce_bitwise_tree.sv',
    LIB_RAMINF/'raminf_reduce_num_tree.sv',
    LIB_RAMINF/'raminf_mux_1hot.sv',
    LIB_RAMINF/'raminf_rqst_local_decode.sv',
    LIB_RAMINF/'raminf_map_local.sv',
    LIB_RAMINF/'raminf_regs_k.sv',
    LIB_RAMINF/'raminf_regs_rw.sv',
    LIB_RAMINF/'raminf_rply_combine.sv',
    LIB_SKMAP/'skmap_unit.sv',
    script_dir/f'{name}.sv',
    script_dir/'tb_skmap_recipe_cocotb_top.sv',
]

# the -G parameters are the generics of the vhdl testbench run.py (the bit
# sized FLAGK1 / FLAGK2 / BIT_BOOL_RW_INIT keep the top level default: verilator
# 5.020 hands a -G value as a 32 bit constant, which trips the width lint on a
# 1 bit parameter, the top defaults are the values the vhdl testbench passes)
parameters = {
    "BASE_ADDR"       : 0,
    "RAMFACE_ADDR_W"  : 12,
    "RAMFACE_DATA_W"  : 32,
    "RO_LEN"          : 3,
    "RO_VAL_W"        : 12,
    "RW_LEN"          : 3,
    "RW_VAL_W"        : 12,
    "MEM_RW_VAL_W"    : 32,
    "MEM_RW_LEN"      : 32,
    "MEM_RW_LATENCY"  : 1,
    "MEM_RO_WIDTH"    : 32,
    "MEM_RO_ADDR_W"   : 3,
    "MEM_RO_LATENCY"  : 1,
    "SKMAP_BYTE_ALIGN": 4,
    "REGS_WT_INIT"    : 15,
}

build_dir = script_dir/'build'

runner = get_runner("verilator")
runner.build(
    verilog_sources = [str(s) for s in sources],
    hdl_toplevel    = TOP,
    parameters      = parameters,
    build_dir       = build_dir,
    waves           = gui,
    always          = True,
)

runner.test(
    hdl_toplevel = TOP,
    test_module  = 'test_skmap_module_recipe',
    build_dir    = build_dir,
    test_dir     = script_dir,
    waves        = gui,
    plusargs     = [f"+{run_server=}"],   # the leading + marks it a plusarg, the test reads run_server
    extra_env    = {"PYTHONPATH" : os.pathsep.join(filter(None, [str(script_dir), os.environ.get("PYTHONPATH", "")]))},
)
