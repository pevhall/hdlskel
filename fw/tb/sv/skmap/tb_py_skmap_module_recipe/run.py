from pathlib import Path

import skmap
from tbskel.cocotb_run import parse_run_args, run_cocotb, LIB_WORK

# the system verilog twin of the vhdl recipe test bench: the same recipe, the
# same cocotb test file (test_skmap_module_recipe.py is a symlink of the vhdl
# one), simulated with verilator instead of nvc
description = \
    "System verilog twin of the vhdl test bench "                               \
    "fw/tb/vhdl/skmap/tb_py_skmap_module_recipe, running the same cocotb test "  \
    "file on the verilated module"

args = parse_run_args(description, server = True, sim_default = "verilator")

script_dir = Path(__file__).resolve().parent

name          = 'recipe_test_bench_module'
module_recipe = script_dir/f'{name}.toml'

if 1:
    skmap.generate_sv_module(module_recipe, script_dir/f'{name}.sv')
    # the python driver of the recipe, under the name the shim
    # recipe_test_bench_module.py re-exports (the shim adds the record views
    # of the plain verilated signals, see its header comment)
    skmap.generate_py_module(module_recipe, script_dir/f'{name}_autogen.py')
if 0:
    import sys
    sys.exit()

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

run_cocotb(
    script_dir    = script_dir,
    test_module   = 'test_skmap_module_recipe',
    args          = args,
    # the system verilog project of this test bench (the hdldepends.toml next to
    # this run.py, which subs the vhdl library of the repository)
    lookup_config = script_dir/'hdldepends.toml',
    # verilog has no libraries, the files of this project are in the default one
    # (the vhdl library hdlskel of the `sub` is not part of this simulation)
    lib           = None,
    generics      = parameters,
    plusargs      = {"run_server" : args.server},
)
