from pathlib import Path

import skmap
from tbskel.cocotb_run import parse_run_args, run_cocotb

# the module tree test bench: test_skmap_tree_top wires the generated module of
# test_skmap_tree_module.toml into a tree of skmap modules, the cocotb test
# walks the tree over the register face (test_skmap_tree.py)
description = \
    "Skmap module tree test bench: generate the module of the recipe, analyse "  \
    "the design with hdldepends and run the cocotb test with the cocotb runner"

args = parse_run_args(description, server = True)

script_dir = Path(__file__).resolve().parent
# the project config is at the repository root, reached from the directory of
# this script so the run does not depend on the current directory
root_dir   = script_dir.parents[4]

module_recipe = script_dir/'test_skmap_tree_module.toml'
skmap.generate_vhdl_module(module_recipe, script_dir/'test_skmap_tree_module.vhd')
skmap.generate_py_module  (module_recipe, script_dir/'test_skmap_tree_module.py')

# the generics of the test bench top (test_skmap_tree_top.vhd)
generics = {
    "RAMFACE_ADDR_W"   : 30,
    "RAMFACE_DATA_W"   : 32,
    "SKMAP_BYTE_ALIGN" : 1,
    # "TREE_DEPTH"       : 3,
    # "TREE_WIDTH"       : 1,
    "TREE_DEPTH"       : 16,
    "TREE_WIDTH"       : 15,
}

run_cocotb(
    script_dir    = script_dir,
    test_module   = 'test_skmap_tree',
    args          = args,
    lookup_config = root_dir/'hdldepends.toml',
    top_entity    = 'test_skmap_tree_top',
    generics      = generics,
    plusargs      = {"run_server" : args.server},
)
