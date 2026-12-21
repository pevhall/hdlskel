"""Tests for the two regio cache file options of the skmap command line:

    --read-into-regio-cache-file    the state of the tree into a file
    --write-from-regio-cache-file   the file back into the modules

They are the two directions of the same snapshot (see
`test_module_cache_regio.py` for the module functions behind them).  The tests
run `skmap.cli_utils.main` on the cached regio image of `test/data`, so no
simulation is needed: `--load-cache-file FILE` makes a `regio.cache.RegioCache` out of
the image and everything the modules write goes in that cache.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import argparse
import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _path in (ROOT / 'pip' / 'skmap' / 'src',
              ROOT / 'pip' / 'regio' / 'src',
              ROOT / 'fw' / 'tb' / 'vhdl' / 'skmap' / 'tb_py_skmap_module_recipe'):
    sys.path.insert(0, str(_path))

import skmap.cli_utils                          # noqa: E402
from regio.cache import RegioCache              # noqa: E402
from skmap.module import make_module            # noqa: E402

IMAGE_RECIPE = ROOT / 'test' / 'data' / 'test_recipe.skmap'


def cli_args(extra : list[str]) -> argparse.Namespace:
    """The arguments of the command line, the way the app makes them (so the
    options of the two cache files are tested as they are declared)"""
    parser = skmap.cli_utils.parse_args_skmap_cli_main(return_parser=True)
    parser.set_defaults(func=skmap.cli_utils.main)
    return parser.parse_args(['--load-cache-file', str(IMAGE_RECIPE), *extra])


def load_cache(path : Path) -> RegioCache:
    cache = RegioCache()
    cache.load_from_file(path)
    return cache


def run(extra : list[str]):
    """Run the command line, return what it printed (a `SystemExit` of an error
    is left to the test)"""
    import recipe_test_bench_module  # noqa: F401  (registers the module class of the image)
    asyncio.run(skmap.cli_utils.main(cli_args(extra)))


def test_the_read_option_writes_a_file_of_the_whole_tree(tmp_path : Path, capsys):
    out = tmp_path / 'snapshot.skmapcache'
    run(['--read-into-regio-cache-file', str(out)])

    printed = capsys.readouterr().out
    assert f'Write skmap file: {out}' in printed
    assert out.is_file()
    # the file holds the whole module: head, constants, variables and memories
    cache = load_cache(out)
    assert cache.region_ranges(), 'the file has regions'


def test_tree_all_adds_the_external_memories_to_the_file(tmp_path : Path, capsys):
    """--tree-all reads the tree AND the external memories, so their regions
    go into the cache file too (without it they are skipped with a warning)"""
    plain = tmp_path / 'plain.skmapcache'
    run(['--read-into-regio-cache-file', str(plain)])
    capsys.readouterr()

    full = tmp_path / 'full.skmapcache'
    run(['--tree-all', '--read-into-regio-cache-file', str(full)])
    printed = capsys.readouterr().out
    assert f'Write skmap file: {full}' in printed
    assert 'mem_rw' in printed, '--tree-all traverses the memories too'

    # the memories of the module (mem_rw rw at 0x100, 128 B, and mem_ro ro
    # at 0x200, 32 B) are in the --tree-all file and not in the plain one
    def covers(path : Path, addr : int, size : int) -> bool:
        return any(a <= addr and addr + size <= a + s for a, s in load_cache(path).region_ranges())

    assert not covers(plain, 0x100, 128), 'without --tree-all the memory is skipped'
    assert covers(full, 0x100, 128), 'mem_rw is in the --tree-all file'
    assert covers(full, 0x200, 32),  'mem_ro is in the --tree-all file'


def test_the_write_option_reports_the_overlap_and_writes(tmp_path : Path, capsys):
    snapshot = tmp_path / 'snapshot.skmapcache'
    run(['--read-into-regio-cache-file', str(snapshot)])
    capsys.readouterr()

    run(['--write-from-regio-cache-file', str(snapshot)])

    printed = capsys.readouterr().out
    assert 'regions of the tree the file has bytes for' in printed
    # the file was made of this very tree, so it has every byte of it
    assert 'recipe_test_bench_module' in printed
    assert 'ext mem mem_rw' in printed, 'the memories are part of the report'
    assert 'wrote 1 module(s) of the tree' in printed


@pytest.fixture
def addr_k() -> int:
    """Where the constants of the module of the image are (the file holds the head
    too, which is not part of the check, so the byte to flip has to be found)"""
    import recipe_test_bench_module  # noqa: F401
    module = asyncio.run(make_module(load_cache(IMAGE_RECIPE), 0))
    return module.base_addr_k


def test_a_file_with_another_constant_writes_nothing(tmp_path : Path, capsys, addr_k : int):
    """the constants are checked before anything is written, a file that does not
    agree with the modules is refused with an error"""
    snapshot = tmp_path / 'snapshot.skmapcache'
    run(['--read-into-regio-cache-file', str(snapshot)])
    capsys.readouterr()

    # one byte of the constants of the file changed
    cache = load_cache(snapshot)
    cache.cache_write(addr_k, bytes([cache.cache_read(addr_k, 1)[0] ^ 0xFF]))
    cache.save_to_file(snapshot)

    with pytest.raises(SystemExit) as e:
        run(['--write-from-regio-cache-file', str(snapshot)])
    assert e.value.code == 1

    err = capsys.readouterr().err
    assert 'constant' in err, err


def test_the_old_write_option_is_gone():
    """`-w` said nothing about which way the bytes went, the two options do"""
    with pytest.raises(SystemExit):
        cli_args(['-w', 'whatever.skmapcache'])
