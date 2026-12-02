from pathlib import Path

import skmap
import argparse
from hdldepends import analyse
from hdlworkflow import HdlWorkflow

def parse_args():
    parser = argparse.ArgumentParser(
        prog="Skmap Utility",
        description="Interact with skamp regio server or cached skmap files"
    )

    parser.add_argument(
        "-g", "--gui",
        action="store_true",
        help="Run GUI"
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

name = 'recipe_test_bench_module'
module_recipe = script_dir / f'{name}.toml'

if 1:
    skmap.generate_vhdl_module(module_recipe, script_dir/f'{name}.vhd')
    skmap.generate_py_module(module_recipe, script_dir/f'{name}.py')
if 0:
    import sys
    sys.exit()

# every file of hdldepends.toml is analysed into the hdlskel library (the design
# refers to them as work.*, that is the current library of the simulator), so the
# top of the analysis has to be named in that library too
LIB        = 'hdlskel'
top_entity = name
dep = analyse(config_files = root_dir/'hdldepends.toml', top_entity=top_entity, top_lib=LIB)
compile_order = dep.to_dict()['files']
# print(f'{compile_order=}')
# print(f'{script_dir=}')

sim = HdlWorkflow(
    eda_tool = "nvc",
    top = top_entity,
    path_to_working_directory = script_dir/'build',
    compile_order = compile_order,
    gui = gui,
    wave = 'surfer',
    plusargs = [f"{run_server=}"],
    generics = [
           "BASE_ADDR=0" ,
           "RAMFACE_ADDR_W=12" ,
           "RAMFACE_DATA_W=32" ,
           "RO_LEN=3" ,
           "RO_VAL_W=12" ,
           "RW_LEN=3" ,
           "RW_VAL_W=12" ,
           "MEM_RW_VAL_W=32",
           "MEM_RW_LEN=32",
           "MEM_RW_LATENCY=1",
           "MEM_RO_WIDTH=32",
           "MEM_RO_ADDR_W=3",
           "MEM_RO_LATENCY=1",
           "FLAGK1=false" ,
           "FLAGK2=true" ,
           "SKMAP_BYTE_ALIGN=4",
           "BIT_BOOL_RW_INIT='1'",
           "REGS_WT_INIT=15",
    ],
        # `work` is the default library of the simulator (the `--work` of nvc): the
        # design refers to the files of hdldepends.toml as `work.*`, so the default
        # library of the simulation has to be hdlskel too. Left to the nvc default
        # an old `work` library in the build directory is elaborated instead, which
        # simulates stale code without any error about it.
        work      = LIB,
    libraries = LIB,
    cocotb=f'test_skmap_module_recipe',
    pythonpaths=[script_dir]
)
sim.run()

