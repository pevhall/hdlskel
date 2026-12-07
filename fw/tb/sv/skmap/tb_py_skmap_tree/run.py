from pathlib import Path

import skmap
from tbskel.cocotb_run import parse_run_args, run_cocotb

# the system verilog twin of the vhdl tree test bench: the same module tree
# (test_skmap_tree_module.toml), the same cocotb test file
# (test_skmap_tree.py is a symlink of the vhdl one), simulated with verilator
# instead of nvc
description = \
    "System verilog twin of the vhdl test bench "                                 \
    "fw/tb/vhdl/skmap/tb_py_skmap_tree, running the same cocotb test on the "     \
    "verilated module tree"

args = parse_run_args(description, server = True, sim_default = "verilator")

script_dir = Path(__file__).resolve().parent

name          = 'test_skmap_tree_module'
module_recipe = script_dir/f'{name}.toml'

if 1:
    skmap.generate_sv_module(module_recipe, script_dir/f'{name}.sv')
    # the python driver of the recipe, under the name the shim
    # test_skmap_tree_module.py re-exports (the shim adds the record views of the
    # plain verilated signals, see its header comment)
    skmap.generate_py_module(module_recipe, script_dir/f'{name}_autogen.py')
if 0:
    import sys
    sys.exit()

# the -G parameters are the parameters of the vhdl testbench generics, with the
# names of the system verilog library (ramface became ramface). The latency of the
# tree is left to the default of the top, which works it out of the module and
# reply combine latencies the way the RAMFACE_LATENCY generic of the vhdl top
# does, and tbskel.ramface reads it from the dut
parameters = {
    "TREE_DEPTH"       : 16,
    "TREE_WIDTH"       : 15,
    # "TREE_DEPTH"     : 3,
    # "TREE_WIDTH"     : 1,
    "SKMAP_BYTE_ALIGN" : 1,
    "RAMFACE_ADDR_W"    : 30,
    "RAMFACE_DATA_W"    : 32,
}

run_cocotb(
    script_dir    = script_dir,
    test_module   = 'test_skmap_tree',
    args          = args,
    # the system verilog project of this test bench (the hdldepends.toml next to
    # this run.py, which subs the vhdl library of the repository)
    lookup_config = script_dir/'hdldepends.toml',
    # verilog has no libraries, the files of this project are in the default one
    # (the vhdl library hdlskel of the `sub` is not part of this simulation)
    lib           = None,
    generics      = parameters,
    plusargs      = {"run_server" : args.server},
    # -g of this design crashes the verilated simulation without it (the trace
    # init of verilator 5.020 writes the parameters of the sksv_ramface_pkg::Ramface
    # class scopes past the table it allocated for them), the depth stops the
    # wave before those scopes, which hold no signal, see run_cocotb
    verilator_trace_depth = 7,
)
