"""Run a cocotb test bench with the cocotb runner.

Every python driven test bench of the repository has a run.py that ends in a
call of run_cocotb() below, so the parts that are the same in all of them live
in one place:

  * the compile order comes from hdldepends, out of the hdldepends.toml given to
    the run (the api of the version installed here is
    hdldepends.hdldepends.make_lookup, the package __init__ exports nothing). A
    test bench of this repository has its own hdldepends.toml when it is not
    part of the vhdl library: the system verilog test benches `sub` the
    hdldepends.toml of the repository and add the files they generate
  * the top of the run is the entity named in the toml (or the one given here),
    the top of the compile order hdldepends works out
  * everything is analysed into one library, hdlskel for the vhdl of the
    repository: it is the --work of the analysis and the --work of the
    simulation, the design refers to the files of hdldepends.toml as work.*,
    which is the current library of the simulator
  * the choices cocotb makes by itself that this design does not work with are
    undone again, per simulator (--preserve-case and COCOTB_TRUST_INERTIAL_WRITES
    of nvc, the verilator harness of cocotb 2.0)
  * the wave of -g is opened in surfer/gtkwave after the run, because cocotb
    only opens a viewer itself when it runs under pytest

The library has to be reached without a pip install (tbskel is not installed),
every test bench directory holds a symlink to it, the same way it holds the
symlinks of skmap and regio.
"""

import sys
import shutil
import argparse
import subprocess
from pathlib import Path
from typing import Mapping, Optional, Union

from hdldepends.hdldepends import make_lookup, FileObjType
from cocotb_tools.runner import VHDL, Verilog, Nvc, get_runner

# the vhdl library of hdldepends.toml, every vhdl file of the design is analysed
# into it
LIB_HDLSKEL = 'hdlskel'
# the library of system verilog: verilog has no libraries, hdldepends keeps its
# files in the default library, and a top entity of a verilog module is looked up
# there as well
LIB_WORK = 'work'

# verilator 5.020 and cocotb 2.0.1: the verilator harness cocotb ships is written
# for the vpi api of verilator >= 5.024 (evalNeeded/doInertialPuts, the vpi
# callbacks are called by eval_step itself), so the verilated simulation of a
# cocotb 2.0 run never advances. cocotb_share holds a copy of that harness with
# the pre 5.024 main loop (the timed and the value change callbacks are called
# explicitly, the way cocotb 1.9 did), which run_cocotb below points
# cocotb_tools.config.share_dir at for a verilator run, see its comment
COCOTB_SHARE = Path(__file__).resolve().parent/'cocotb_share'


def parse_run_args(description : str, server : bool = False, sim_default : str = 'nvc') -> argparse.Namespace:
    """Command line of a run.py: -g wave+viewer, -t simulator, --clean rebuild,
    and -s for the test benches that can start a regio server (-s reaches the
    test bench as the run_server plusarg)."""

    parser = argparse.ArgumentParser(prog = "test bench run", description = description)

    parser.add_argument(
        "-g", "--gui",
        action = "store_true",
        help = "Dump a wave and open it in surfer/gtkwave afterwards"
    )

    parser.add_argument(
        "-t", "--sim",
        default = sim_default,
        help = f"Cocotb runner/simulator to use (default: {sim_default})"
    )

    parser.add_argument(
        "--clean",
        action = "store_true",
        help = "Wipe the build directory before analysing (no stale library)"
    )

    parser.add_argument(
        "-v", "--verbose",
        action = "store_true",
        help = "Log the commands of the simulator"
    )

    if server:
        parser.add_argument(
            "-s", "--server",
            action = "store_true",
            help = "Run the Regio server of the test bench (keeps the simulation open)"
        )
    else:
        parser.set_defaults(server = False)

    return parser.parse_args()


def compile_order_sources(
    lookup_config : Union[str, Path],
    top_entity    : Optional[str] = None,
    lib           : Optional[str] = None,
    top_file      : Optional[Union[str, Path]] = None,
    verbose       : bool = False,
) -> tuple[str, list]:
    """The compile order of the project as (top entity name, cocotb sources).

    The top is the entity given here (looked up in `lib`) or the file given
    here, otherwise the one named by the toml itself. `lib` is None by default,
    the library hdldepends itself uses (work): a toml that names the library of
    its files and of its top entity needs no `lib` at all, the vhdl of this
    repository needs LIB_HDLSKEL to name a top entity, a system verilog project
    LIB_WORK. Files that are not HDL (the iproj/BD files of hdldepends, its
    include and direct dependencies) are dropped, there is nothing for the
    simulator to analyse in them.
    """

    lookup = make_lookup(
        lookup_config = lookup_config,
        top_entity    = top_entity,
        # the library is the default of a toml that names no library for its files
        # and the library a top entity is looked up in; None leaves it to
        # hdldepends (work), which is where the files of a verilog project are
        top_vhdl_lib  = lib,
        top_file      = None if top_file is None else str(top_file),
    )

    if verbose:
        lookup.print_compile_order()

    # hdldepends keeps the top as a Name (library and entity, in lower case), the
    # simulator wants the plain entity name
    name = lookup.top_entity
    if name is None:
        raise RuntimeError(
            f"no top entity for {lookup_config}, name it in the toml (top_entity) "
            "or give it to run_cocotb (top_entity=...) or as the top file (top_file=...)"
        )
    top_entity = name.name

    sources = []
    for f_obj in lookup.compile_order:
        if f_obj.f_type == FileObjType.VHDL:
            sources.append(VHDL(f_obj.path))
        elif f_obj.f_type == FileObjType.VERILOG:
            sources.append(Verilog(f_obj.path))
        else:
            print(f'skipping {f_obj.f_type.name} file of the compile order: {f_obj.path}')
    return top_entity, sources


def run_cocotb(
    script_dir    : Union[str, Path],
    test_module   : str,
    args          : argparse.Namespace,
    lookup_config : Union[str, Path],
    top_entity    : Optional[str] = None,
    generics      : Mapping[str, object] = {},
    plusargs      : Mapping[str, object] = {},
    lib           : Optional[str] = LIB_HDLSKEL,
    top_file      : Optional[Union[str, Path]] = None,
    test_dir      : Optional[Union[str, Path]] = None,
    build_dir     : Optional[Union[str, Path]] = None,
    verilator_trace_depth : Optional[int] = None,
):
    """Analyse the design of a hdldepends.toml and run the cocotb test in it.

    script_dir is the directory of the run.py: the build directory, the wave and
    the simulation itself are put in it. lookup_config is the hdldepends.toml of
    the test bench (the relative paths of a toml are resolved from the directory
    of the toml, so where the run starts does not matter). `lib` is the library of
    the design, hdlskel for the vhdl of the repository and LIB_WORK for a system
    verilog project. The generics are the generics/parameters of the top, the
    plusargs reach the test as cocotb.plusargs.

    verilator_trace_depth is the --trace-depth verilator gets with -g, a
    workaround for a verilator that corrupts its own memory while it writes the
    trace model of a design: the trace init of verilator 5.020 declares the
    parameters of every *class* scope of the design (the sksv_ramface_pkg::Ramface class
    of this repository, one scope per parameterisation) with codes beyond the table
    it allocated for them, and the simulation dies of the corruption (free():
    invalid next size, or a segfault in a callback of cocotb, with a wave that
    holds nothing but its header). The class scopes are the last scopes of the
    hierarchy and they hold no signal, so a depth below them gives the very same
    wave (checked on the tree test bench, the variables of the two waves are the
    same). Only verilator is asked for it, and only when a wave is wanted, nvc does
    not know the option.
    """

    script_dir = Path(script_dir).resolve()
    build_dir  = Path(script_dir/'build') if build_dir  is None else Path(build_dir).resolve()
    # the test_dir is the directory of the run: the python of the test bench (the
    # generated module driver, the tbskel/skmap/regio symlinks) sits there
    test_dir   = script_dir              if test_dir   is None else Path(test_dir).resolve()

    # the runner hands the PYTHONPATH of the simulation from sys.path, so the
    # directory of the test bench has to be on it
    if str(test_dir) not in sys.path:
        sys.path.insert(0, str(test_dir))

    top_entity, sources = compile_order_sources(
        lookup_config, top_entity = top_entity, lib = lib, top_file = top_file,
        verbose = args.verbose,
    )

    runner = get_runner(args.sim)
    is_vhdl = isinstance(runner, Nvc)

    # the verilated simulation of every test bench of this repository needs the
    # patched harness (COCOTB_SHARE above), the installed one needs a verilator
    # this machine does not have; the patch is in tbskel because it is a version
    # combination of the tools, not something a test bench decides
    if not is_vhdl and COCOTB_SHARE.is_dir():
        import cocotb_tools.config
        cocotb_tools.config.share_dir = COCOTB_SHARE
        if args.verbose:
            print(f'{cocotb_tools.config.share_dir = }')

    # cocotb analyses with nvc --preserve-case (nvc > 1.16), which makes the vhdl
    # identifiers case sensitive. The design is written the normal vhdl way, with
    # the names case insensitive (sksv_skmap_pkg declares
    # make_vec_skmap_sub_external_mem with vec_base_addr, the generated modules
    # name the association VEC_BASE_ADDR), so the option is dropped again
    if hasattr(runner, '_preserve_case'):
        runner._preserve_case = []

    runner.build(
        sources      = sources,
        hdl_toplevel = top_entity,
        # with -g the wave of a verilated simulation is limited to the hierarchy
        # depth given above, nvc does not know the option
        build_args   = (['--trace-depth', str(verilator_trace_depth)]
                        if (verilator_trace_depth is not None) and (not is_vhdl) and args.gui
                        else []),
        # the parameters of a verilated simulation are set by verilator itself, so
        # they have to be given to the build; nvc only elaborates in the run
        # command of cocotb, there it gets them from the parameters of the test
        parameters   = generics,
        # nvc analyses everything into a single library: hdl_library is the
        # --work of the analysis, and the same library is the --work of the
        # simulation below (hdl_toplevel_library). Left to the nvc default an old
        # `work` library in the build directory is elaborated instead, which
        # simulates stale code without any error about it.
        hdl_library  = lib,
        build_dir    = build_dir,
        clean        = args.clean,
        # a verilated simulation only dumps a wave when it was verilated with
        # --trace, so the wave option of -g belongs to the build as well
        waves        = args.gui,
        verbose      = args.verbose,
    )

    runner.test(
        hdl_toplevel         = top_entity,
        hdl_toplevel_library = lib,
        test_module          = test_module,
        build_dir            = build_dir,
        test_dir             = test_dir,
        parameters           = generics,
        # the leading + marks a plusarg, the test reads them out of cocotb.plusargs
        plusargs             = [f"+{name}={value}" for name, value in plusargs.items()],
        # the records of the design are arrays of composite types, nvc only dumps
        # them into the wave with this run time option (it is no option of the
        # verilated simulation, which knows its own -- arguments only)
        test_args            = ["--dump-arrays"] if is_vhdl else [],
        results_xml          = str(build_dir/'results.xml'),
        waves                = args.gui,
        gui                  = args.gui,
        verbose              = args.verbose,
        # both runners of cocotb set COCOTB_TRUST_INERTIAL_WRITES=1, which lets a
        # write of the test land a delta later than the time it was issued at. On
        # nvc that makes the first clock edge of the simulation be seen at time 0
        # with the design still undriven (the test reads the 'U' of an output
        # then), on verilator it moves a reply of the design one cycle earlier
        # against the sampling of tbskel/ramface.py, which then reads the reply of
        # the request before it. Back to 0 the write lands in the current time
        # step, the edge comes at half a clock period and the reply arrives in the
        # cycle the bus protocol counts it in.
        extra_env            = {"COCOTB_TRUST_INERTIAL_WRITES" : "0"},
    )

    # only -g asks for a wave, without it there is nothing to open
    if args.gui:
        open_wave(wave_file(runner, test_dir, top_entity), verbose = args.verbose)


def wave_file(runner, test_dir : Path, top_entity : str) -> Optional[Path]:
    """The wave the run leaves in the directory it ran in (cocotb names it, the
    nvc one is named after the toplevel, the verilated one is dump.vcd)."""

    if not hasattr(runner, '_waves_file'):
        return None
    name = runner._waves_file()
    return None if name is None else Path(test_dir)/name


def open_wave(wave_file : Optional[Path], verbose : bool = False) -> None:
    """Open the wave of the run in surfer (gtkwave when there is no surfer).

    Only under pytest cocotb opens a viewer itself, so -g of a run.py opens it
    here once the simulation is done.
    """

    if wave_file is None:
        return
    viewer = shutil.which("surfer") or shutil.which("gtkwave")
    if not Path(wave_file).exists():
        print(f'no wave file to open: {wave_file}')
        return
    if viewer is None:
        print(f'no surfer/gtkwave in the path to open {wave_file}')
        return
    if verbose:
        print(f'{viewer} {wave_file}')
    subprocess.run([viewer, str(wave_file)])
