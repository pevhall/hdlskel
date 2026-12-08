from pathlib import Path

import skmap
from tbskel.cocotb_run import parse_run_args, run_cocotb

# the recipe test bench, the demo of every tool of the repository: the module of
# recipe_test_bench_module.toml is generated (vhdl for the design, python for the
# test), analysed with hdldepends and simulated by the cocotb runner with
# test_skmap_module_recipe.py
description = \
    "Skmap recipe test bench: generate the recipe module, analyse the design "  \
    "with hdldepends and run the cocotb test with the cocotb runner"

args = parse_run_args(description, server = True, sim_default="nvc")

script_dir = Path(__file__).resolve().parent
# the project config is at the repository root, reached from the directory of
# this script so the run does not depend on the current directory
root_dir   = script_dir.parents[4]

name          = 'recipe_test_bench_module'
module_recipe = script_dir/f'{name}.toml'

if 1:
    skmap.generate_vhdl_module(module_recipe, script_dir/f'{name}.vhd')
    skmap.generate_py_module  (module_recipe, script_dir/f'{name}.py')
if 0:
    import sys; sys.exit()

# the generics of the test bench (BIT_BOOL_RW_INIT keeps the quotes of the vhdl
# literal, nvc gets -gBIT_BOOL_RW_INIT='1')
generics = {
    "BASE_ADDR"        : 0,
    "RAMFACE_ADDR_W"   : 12,
    "RAMFACE_DATA_W"   : 32,
    "RO_LEN"           : 3,
    "RO_VAL_W"         : 12,
    "RW_LEN"           : 3,
    "RW_VAL_W"         : 12,
    "MEM_RW_VAL_W"     : 32,
    "MEM_RW_LEN"       : 32,
    "MEM_RW_LATENCY"   : 1,
    "MEM_RO_WIDTH"     : 32,
    "MEM_RO_ADDR_W"    : 3,
    "MEM_RO_LATENCY"   : 1,
    "FLAGK1"           : "false",
    "FLAGK2"           : "true",
    # a signed k register (t = "s{INT_11}"), the width travels as the recipe
    # constant INT_11, a negative value exercises the signed map_acc way
    "TEST_S11"          : -100,
    "SKMAP_BYTE_ALIGN" : 4,
    "BIT_BOOL_RW_INIT" : "'1'",
    "REGS_WT_INIT"     : 15,
}

run_cocotb(
    lookup_config =Path(root_dir)/'hdldepends.toml',
    script_dir  = script_dir,
    top_entity  = name,
    test_module = 'test_skmap_module_recipe',
    args        = args,
    generics    = generics,
    plusargs    = {"run_server" : args.server},
)
