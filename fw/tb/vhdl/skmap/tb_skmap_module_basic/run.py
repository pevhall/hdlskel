from hdldepends import analyse, output
from hdlworkflow import HdlWorkflow
from pathlib import Path

gui        : bool = True
script_dir = Path(__file__).resolve().parent
# the project config is at the repository root, reached from the directory of
# this script so the run does not depend on the current directory
root_dir   = script_dir.parents[4]

name = 'tb_skmap_module_basic'
top_entity = name
top_file = script_dir / f'{name}.vhd'
# every file of hdldepends.toml is analysed into the hdlskel library (the design
# refers to them as work.*, that is the current library of the simulator), so the
# top of the analysis has to be named in that library too
LIB = 'hdlskel'
dep = analyse(config_files = root_dir/'hdldepends.toml', top_file=top_file, top_lib=LIB)
dep.print_compile_order()
compile_order = dep.to_dict()['files']
if 0:
    with open('compile_order.txt', 'w') as f:
        for c in compile_order:
            f.write(c['path']+'\n')


if 1:
    sim = HdlWorkflow(
        eda_tool = "nvc",
        stop_time = (1000, 'ns'),
        top = top_entity,
        path_to_working_directory = script_dir/'build',
        compile_order = compile_order,
        gui = gui,
        # `work` is the default library of the simulator (the `--work` of nvc): the
        # design refers to the files of hdldepends.toml as `work.*`, so the default
        # library of the simulation has to be hdlskel too. Left to the nvc default
        # an old `work` library in the build directory is elaborated instead, which
        # simulates stale code without any error about it.
        work      = LIB,
        libraries = LIB,
    )
    sim.run()
