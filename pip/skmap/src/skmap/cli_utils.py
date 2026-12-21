import argparse
import logging
import sys
# import importlib
from typing import Optional, Union

from regio.tcp import PORT_DEFAULT
from regio import RegioOptions
from regio.cache import RegioCache
import regio.cli_utils

from skmap.basic import to_rich_str 
from . import logging as skmap_logging
from .basic_types import Ass
from .module import make_module, Module
from . import print_table_reg_list
from pathlib import Path


# def import_py_files( files : list[Path] ):
#     for f in files:
#         importlib.import_module(str(f))

def auto_int(s : str) -> int:
    return int(s, 0)

def add_parser_args_make_module(parser : argparse.ArgumentParser, add_addr : bool = True) -> argparse.ArgumentParser:

    regio.cli_utils.add_parser_args(parser)

    if add_addr:
        parser.add_argument(
            "-a", "--addr",
            type=auto_int,
            default=0,
            help="Regio Address # (defaults to 0)"
        )

    return parser

def parse_args_skmap_cli_main(parser : Optional[argparse.ArgumentParser] = None, return_parser : bool = False)  -> Union[argparse.Namespace, argparse.ArgumentParser]:
    if parser is None:
        parser = argparse.ArgumentParser(
            prog="Skmap Utility",
            description="Interact with skmap regio server or cached skmap files"
        )

    parser = add_parser_args_make_module(parser=parser, add_addr=True)
    assert(isinstance(parser, argparse.ArgumentParser))

    parser.add_argument(
        "-m", "--map",
        action="store_true",
        help="Print SKMap reg map"
    )

    parser.add_argument(
        "-t", "--tree",
        action="store_true",
        help="Traverse tree"
    )

    parser.add_argument(
        "--tree-all",
        action="store_true",
        help="Traverse the tree AND all the ExternalMem under the modules: the "
             "external memories are read into the module caches, so in "
             "conjunction with --read-into-regio-cache-file their regions are "
             "written into the cache file too (without it, only the heads, "
             "constants and variables go in)"
    )

    parser.add_argument(
        "-s", "--asserts",
        action="store_true",
        help="print asserts"
    )
    parser.add_argument(
        "-x", "--allow-unknown", "--allow-unknowen",  # the old spelling stays accepted
        dest="allow_unknown",
        action="store_true",
        help="Make unknown modules (head not matching a recipe) as ModuleUnkowen instead of failing"
    )
    # parser.add_argument(
    #     "-l", "--asserts-level",
    #     type=lambda x: Ass[x],
    #     default=Ass.info
    #     help="Level of asserts that are printed"
    # )

    parser.add_argument(
        "-c", "--clear",
        action="store_true",
        help="Clear all `read clear` registers"
    )

    parser.add_argument(
        "--read-into-regio-cache-file",
        type=str,
        metavar="FILE",
        help="Read the modules into a regio cache file (the state of every "
             "module: head, constants, variables and external memories), the "
             "other way of --write-from-regio-cache-file. Reads the tree. The "
             "external memories only go in when they have been read, add "
             "--tree-all to read them too and have their regions in the file"
    )

    parser.add_argument(
        "--write-from-regio-cache-file",
        type=str,
        metavar="FILE",
        help="Write the modules from a regio cache file, the other way of "
             "--read-into-regio-cache-file. Reads the tree, then writes every "
             "module the file has bytes for: the variables and the external "
             "memories, only those the software can write (Acc.sw_writable, so "
             "acc rw and wt: a read clear register only takes a clear) are "
             "written. A module is "
             "only written when the constants the file "
             "has are the constants of the module, another constant (or only "
             "part of the variables of a module) raises an exception and no "
             "module is written at all"
    )

    # -v, -vv, -vvv
    parser.add_argument(
        "-v",
        dest='verbose',
        action="count",
        default=0,
        help="Increase logging verbosity (repeat up to -vv)"
    )
    if return_parser:
        return parser

    args =  parser.parse_args()
    args.asserts_level = Ass.debug
    return args

def setup_logging(args):
    """Logging of an skmap command line: where the messages go (the handlers of
    the application) and how much the skmap library says (`skmap.logging`, the
    level of the rest of the application is left alone).

    Has to be called before the modules are made, that is where skmap logs (the
    modules it does not know, the check sums that do not match, ...).
    """
    logging.basicConfig()
    skmap_logging.set_verbosity(getattr(args, 'verbose', 0))

async def make_module_from_args(args, read_tree = True, allow_unknowen = False, read_external_mem_cache = False):
    rio = await regio.cli_utils.make_regio_from_args(args)
    addr = 0
    if hasattr(args, 'addr'):
        addr = args.addr
    module = await make_module(rio, addr=addr, allow_unknowen=allow_unknowen)
    if read_tree:
        await module.read_all_tree(skip_self=True, read_external_mem_cache=read_external_mem_cache)
    return module

def print_regio_cache_overlap(module : Module, cache : RegioCache, tree : bool = True) -> int:
    """Print for the module (and for its kids, with *tree*) the regions a regio
    cache has bytes for, and return the number of bytes the two have in common.

    This is what a write from a cache file works out, module by module: the
    variables it replaces, the constants it has to agree with and the memories it
    writes. A module the cache has nothing for is shown with 0 B, it is left as it
    is (see `Module.write_regio_cache_cached`).
    """
    total = 0
    for mod in _walk_modules(module, tree):
        def size_in_cache(addr : int, size : int) -> int:
            return sum(len(data) for _, data in cache.region_parts(addr, size))

        var_b = size_in_cache(mod.base_addr_var, mod.size_var)
        k_b   = size_in_cache(mod.base_addr_k, mod.size_k)
        lines = [f"variables {var_b} of {mod.size_var} B at {hex(mod.base_addr_var)}",
                 f"constants {k_b} of {mod.size_k} B at {hex(mod.base_addr_k)}"]
        total += var_b + k_b
        for mem in mod.arr_external_mem:
            mem_b = size_in_cache(mem.base_addr, mem.size)
            total += mem_b
            lines.append(f"ext mem {mem.name} {mem_b} of {mem.size} B at {hex(mem.base_addr)}")
        print(f"  {hex(mod.base_addr)} {mod.name()}: " + ", ".join(lines))
    return total

def _walk_modules(module : Module, tree : bool) -> list[Module]:
    """The module, with all its kids when *tree* (the kids have to be made, see
    `Module.make_tree`)."""
    if not tree:
        return [module]
    mods = [module]
    for kid in module.kids_cached():
        if kid is None:
            continue
        mods += _walk_modules(kid, tree)
    return mods

async def main(args):

    setup_logging(args)

    # --tree-all is --tree and more: the tree is traversed and every external
    # memory under the modules is read into the module caches, so the cache
    # file made by --read-into-regio-cache-file has their bytes to write too
    if getattr(args, 'tree_all', False):
        args.tree = True

    # both cache file options work on every module of the tree
    tree = args.tree \
        or args.read_into_regio_cache_file is not None \
        or args.write_from_regio_cache_file is not None

    module = await make_module_from_args(args, tree, allow_unknowen=args.allow_unknown,
                                         read_external_mem_cache=getattr(args, 'tree_all', False))

    if tree:
        await module.make_tree()

    if args.tree:
        module.print_tree_cached()

    if args.map:
        module.print_reg_map_cached()

    if args.asserts:
        list_reg = []
        if args.tree:
            ass = module.check_assert_tree_cached(args.asserts_level, list_reg)
        else:
            ass = module.check_assert_cached(args.asserts_level, list_reg)
        print_table_reg_list(list_reg, title=f'Asserts (max {to_rich_str(ass.to_str(), ass.color)})')

    if args.clear:
        if args.tree:
            print('Clearing all RC regs in tree')
            await module.clear_reg_rc_tree()
        else:
            print('Clearing all RC regs in module')
            await module.clear_reg_rc()

    if args.read_into_regio_cache_file is not None:
        module.read_cache_tree_write_to_file(Path(args.read_into_regio_cache_file))
        print(f'Write skmap file: {args.read_into_regio_cache_file}')

    if args.write_from_regio_cache_file is not None:
        cache = RegioCache()
        cache.load_from_file(Path(args.write_from_regio_cache_file))
        print(f'Write modules from skmap file: {args.write_from_regio_cache_file}')
        print('  regions of the tree the file has bytes for:')
        print(f'  {print_regio_cache_overlap(module, cache)} B in common with the tree')
        try:
            # the constants of every module are checked before anything is written
            done_n = await module.write_regio_cache_tree(cache)
        except ValueError as e:
            # the file is not a snapshot of this tree: another constant, or only
            # part of the variables of a module, nothing was written
            print(f'error: {e}', file=sys.stderr)
            sys.exit(1)
        print(f'  wrote {done_n} module(s) of the tree')

