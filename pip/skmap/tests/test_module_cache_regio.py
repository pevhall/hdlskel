"""Tests for the snapshot / restore of the modules with a `regio.cache.RegioCache`:

    read_cached_into_regio_cache        one module      (`include_const = False`
    read_cached_into_regio_cache_tree   the whole tree   for the variables alone)
    write_regio_cache_cached            one module back, the cache of sw only
    write_regio_cache_cached_tree       the whole tree back, the cache of sw only
    write_regio_cache                   one module back and in the device
    write_regio_cache_tree              the whole tree back and in the device

The use is to take the state of the modules before making changes and to put
them back afterwards. A snapshot can be the whole module or only its variables
(the head and the constants are not part of one), a restore only writes the
variables back. A cache that holds constants is checked against the module, they
can not change.

The modules are made from the cached regio images of `test/data`, so no
simulation is needed.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _path in (ROOT / 'pip' / 'skmap' / 'src',
              ROOT / 'pip' / 'regio' / 'src',
              ROOT / 'fw' / 'tb' / 'skmap' / 'tb_py_skmap_module_recipe'):
    sys.path.insert(0, str(_path))

from regio.cache import RegioCache            # noqa: E402
from skmap.module import Module, make_module  # noqa: E402

IMAGE_RECIPE = ROOT / 'test' / 'data' / 'test_recipe.skmap'
IMAGE_TREE   = ROOT / 'test' / 'data' / 'test_tree.skmap'


def image_regio(path : Path) -> RegioCache:
    """The image of a test bench as a regio, a module can be made of it without
    a simulation (nothing is written to it unless the test writes it)"""
    rio = RegioCache()
    rio.load_from_file(path)
    return rio

def modules_of(module : Module):
    """The module and all the modules under it"""
    yield module
    for kid in module.kids_cached():
        assert kid is not None
        yield from modules_of(kid)

def value_of_all_regs(module : Module) -> dict:
    return {reg.name : reg.read_value_cached() for reg in module.arr_reg_var}

def snapshot(module : Module, cache : RegioCache, tree : bool = False):
    """The variables of the module (and of its kids) in `cache`, the way a
    snapshot is taken without the head, the constants and the external memories
    (a snapshot of the whole module works as well, see
    `test_restore_takes_a_cache_of_the_whole_module`)"""
    if tree:
        module.read_cached_into_regio_cache_tree(cache, include_const = False,
                                                 include_external_mem = False)
    else:
        module.read_cached_into_regio_cache(cache, include_const = False,
                                            include_external_mem = False)


@pytest.fixture
def recipe_regio() -> RegioCache:
    return image_regio(IMAGE_RECIPE)

@pytest.fixture
def recipe_module(recipe_regio : RegioCache) -> Module:
    import recipe_test_bench_module  # noqa: F401  (registers the module class of the image)
    return asyncio.run(make_module(recipe_regio, 0))

@pytest.fixture
def tree_regio() -> RegioCache:
    return image_regio(IMAGE_TREE)

@pytest.fixture
def tree_root(tree_regio : RegioCache) -> Module:
    # the 30 modules of the image are of a class that is not registered here,
    # they are all made as ModuleUnkowen, enough to have a whole tree
    root = asyncio.run(make_module(tree_regio, 0, allow_unknowen = True))
    asyncio.run(root.make_tree())
    return root


# --- the regions of a module -------------------------------------------------

def test_the_variables_follow_the_constants(recipe_module : Module):
    assert recipe_module.base_addr_k + recipe_module.size_k == recipe_module.base_addr_var
    assert recipe_module.size_k == recipe_module._head.len_k * 4
    assert recipe_module.size_var == recipe_module._head.len_var * 4
    assert len(recipe_module.copy_cache_var()) == recipe_module.size_var

def test_the_tree_image_has_kids_with_the_same_layout(tree_root : Module):
    all_modules = list(modules_of(tree_root))
    assert len(all_modules) > 1
    for module in all_modules:
        assert module.base_addr_k + module.size_k == module.base_addr_var

def test_copy_cache_var_is_a_copy(recipe_module : Module):
    cache_var = recipe_module.copy_cache_var()
    cache_var[0] ^= 0xFF
    assert cache_var != recipe_module.copy_cache_var()

def test_set_cache_var_wants_the_whole_region(recipe_module : Module):
    cache_var = recipe_module.copy_cache_var()
    with pytest.raises(ValueError, match = 'the cache of the variables takes'):
        recipe_module.set_cache_var(cache_var[:-1])
    with pytest.raises(ValueError, match = 'the cache of the variables takes'):
        recipe_module.set_cache_var(cache_var + b'\0')
    cache_var[0] = 0xA5
    recipe_module.set_cache_var(cache_var)
    assert recipe_module.copy_cache_var() == cache_var


# --- snapshot ----------------------------------------------------------------

def test_snapshot_is_the_region_of_the_variables(recipe_module : Module):
    cache = RegioCache()
    snapshot(recipe_module, cache)

    assert cache.regions() == [(recipe_module.base_addr_var,
                                bytes(recipe_module.copy_cache_var()))]
    # the head and the constants are not in the snapshot
    with pytest.raises(ValueError):
        cache.cache_read(recipe_module.base_addr, recipe_module.size_k)

def test_snapshot_does_not_write_the_device(recipe_regio : RegioCache, recipe_module : Module):
    cache = RegioCache()
    snapshot(recipe_module, cache)
    assert recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var) \
        == cache.cache_read(recipe_module.base_addr_var, recipe_module.size_var)


# --- restore -----------------------------------------------------------------

def test_restore_puts_the_module_back(recipe_module : Module):
    cache = RegioCache()
    snapshot(recipe_module, cache)

    before = value_of_all_regs(recipe_module)
    assert any(b != 0 for b in recipe_module.copy_cache_var()), 'the image has values to come back to'

    recipe_module.set_cache_var(bytes(b ^ 0xFF for b in recipe_module.copy_cache_var()))
    assert value_of_all_regs(recipe_module) != before

    assert recipe_module.write_regio_cache_cached(cache) is True
    assert value_of_all_regs(recipe_module) == before

def test_restore_only_writes_the_cache(recipe_regio : RegioCache, recipe_module : Module):
    cache = RegioCache()
    snapshot(recipe_module, cache)
    in_device = recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var)

    recipe_module.set_cache_var(bytes(recipe_module.size_var))
    assert recipe_module.write_regio_cache_cached(cache) is True
    # the registers of the device are only written by write_cache
    assert recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var) == in_device

    recipe_module.set_cache_var(bytes(recipe_module.size_var))
    asyncio.run(recipe_module.write_cache())
    assert recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var) \
        == bytes(recipe_module.size_var)

def test_restore_without_the_module_in_the_cache(recipe_module : Module):
    before = recipe_module.copy_cache_var()
    assert recipe_module.write_regio_cache_cached(RegioCache()) is False
    assert recipe_module.copy_cache_var() == before

def test_restore_refuses_half_a_module(recipe_module : Module):
    cache = RegioCache()
    cache.cache_write(recipe_module.base_addr_var, bytes(recipe_module.size_var // 2))
    with pytest.raises(ValueError, match = 'it is not a snapshot of the module'):
        recipe_module.write_regio_cache_cached(cache)


def test_a_restore_only_touches_the_variables(recipe_module : Module):
    """The head, the kid addresses, the sub head and the constants of the module
    keep the bytes the firmware gave them, a restore writes the variable region
    and nothing else.

    The index in the cache of the module is not the index in the variable region
    (the cache of the module starts at the head), a restore that mixes the two
    writes the variables over the head.
    """
    cache = RegioCache()
    snapshot(recipe_module, cache)

    var_off = recipe_module.base_addr_var - recipe_module.base_addr
    def not_the_variables() -> bytes:
        return bytes(recipe_module.read_cached(recipe_module.base_addr, var_off))

    not_var = not_the_variables()
    # move the module away from the snapshot, without the restore having anything
    # to say about the rest of the module
    recipe_module.write_bytes_cached(recipe_module.base_addr_var,
                                    bytes(b ^ 0xFF for b in recipe_module.copy_cache_var()))
    assert not_the_variables() == not_var
    moved = recipe_module.copy_cache_var()

    assert recipe_module.write_regio_cache_cached(cache) is True
    assert recipe_module.copy_cache_var() != moved
    assert recipe_module.copy_cache_var() == cache.cache_read(recipe_module.base_addr_var,
                                                              recipe_module.size_var)
    assert not_the_variables() == not_var


# --- the constants can not change --------------------------------------------

def test_restore_takes_a_cache_of_the_whole_module(recipe_module : Module, tmp_path : Path):
    """`read_cache_tree_write_to_file` keeps more than the variables (head,
    constants, ...), it is a snapshot a restore accepts"""
    path = tmp_path / 'whole_module.skmap'
    recipe_module.read_cache_tree_write_to_file(path)
    cache = RegioCache()
    cache.load_from_file(path)
    assert recipe_module.write_regio_cache_cached(cache) is True

def test_restore_checks_the_constants_it_is_given(recipe_module : Module):
    """The constants come from the firmware, a cache with other ones is not a
    snapshot of this module (another module at the same address, a recipe that
    changed without regenerating the module, ...)"""
    own_k = recipe_module.read_cached(recipe_module.base_addr_k, recipe_module.size_k)

    cache = RegioCache()
    cache.cache_write(recipe_module.base_addr_k, bytes(b ^ 0xFF for b in own_k))
    cache.cache_write(recipe_module.base_addr_var, bytes(recipe_module.copy_cache_var()))

    before = recipe_module.copy_cache_var()
    with pytest.raises(ValueError, match = 'another constant than the module'):
        recipe_module.write_regio_cache_cached(cache)
    assert recipe_module.copy_cache_var() == before   # nothing was restored

def test_a_cache_that_covers_part_of_the_constants_is_checked(recipe_module : Module):
    """one byte of the constants is enough to say the cache is not this module"""
    cache = RegioCache()
    cache.cache_write(recipe_module.base_addr_var, bytes(recipe_module.copy_cache_var()))
    one_k = recipe_module.read_cached(recipe_module.base_addr_k, 1)
    cache.cache_write(recipe_module.base_addr_k, bytes([one_k[0] ^ 0xFF]))
    with pytest.raises(ValueError, match = 'The constants do not change'):
        recipe_module.write_regio_cache_cached(cache)

def test_constants_that_match_are_not_in_the_way(recipe_module : Module):
    cache = RegioCache()
    cache.cache_write(recipe_module.base_addr_k,
                      recipe_module.read_cached(recipe_module.base_addr_k, recipe_module.size_k))
    cache.cache_write(recipe_module.base_addr_var, bytes(recipe_module.copy_cache_var()))
    assert recipe_module.write_regio_cache_cached(cache) is True


# --- trees -------------------------------------------------------------------

def test_tree_snapshot_covers_every_module(tree_root : Module):
    cache = RegioCache()
    snapshot(tree_root, cache, tree = True)

    for module in modules_of(tree_root):
        assert cache.cache_read(module.base_addr_var, module.size_var) \
            == bytes(module.copy_cache_var())

def test_tree_restore_puts_every_module_back(tree_root : Module):
    cache = RegioCache()
    snapshot(tree_root, cache, tree = True)
    before = {m.base_addr : m.copy_cache_var() for m in modules_of(tree_root)}

    for module in modules_of(tree_root):
        module.set_cache_var(bytes(module.size_var))
    assert {m.base_addr : m.copy_cache_var() for m in modules_of(tree_root)} != before

    assert tree_root.write_regio_cache_cached_tree(cache) == len(before)
    assert {m.base_addr : m.copy_cache_var() for m in modules_of(tree_root)} == before

def test_tree_restore_skips_what_is_not_in_the_snapshot(tree_root : Module):
    """a module that is not in the snapshot is left as it is, the ones in it are
    restored"""
    kid = tree_root.kids_cached()[0]
    assert kid is not None
    cache = RegioCache()
    snapshot(kid, cache)

    # a pattern of the root that no snapshot would give it, to see that the root
    # is left alone
    tree_root.set_cache_var(bytes([0xA5]) * tree_root.size_var)
    before_other = {m.base_addr : m.copy_cache_var() for m in modules_of(tree_root)
                    if m is not kid}

    assert tree_root.write_regio_cache_cached_tree(cache) == 1
    # the root is not in the snapshot, it is left as it is
    assert tree_root.copy_cache_var() == bytes([0xA5]) * tree_root.size_var
    assert {m.base_addr : m.copy_cache_var() for m in modules_of(tree_root)
            if m is not kid} == before_other

def test_a_module_of_the_tree_with_another_constant_is_refused(tree_root : Module):
    cache = RegioCache()
    snapshot(tree_root, cache, tree = True)
    kid = tree_root.kids_cached()[0]
    assert kid is not None
    own_k = kid.read_cached(kid.base_addr_k, kid.size_k)
    cache.cache_write(kid.base_addr_k, bytes(b ^ 0xFF for b in own_k))
    with pytest.raises(ValueError, match = 'another constant than the module'):
        tree_root.write_regio_cache_cached_tree(cache)

def test_tree_warns_about_a_kid_that_was_not_made(caplog):
    root = asyncio.run(make_module(image_regio(IMAGE_TREE), 0, allow_unknowen = True))
    assert root.kids_cached() == [None]

    cache = RegioCache()
    with caplog.at_level(10, logger = 'skmap'):
        snapshot(root, cache, tree = True)
    assert 'kid not yet inialised wil not be in the regio cache' in caplog.text
    assert len(cache.regions()) == 1     # the root alone

    with caplog.at_level(10, logger = 'skmap'):
        assert root.write_regio_cache_cached_tree(cache) == 1
    assert 'kid not yet inialised wil not be written' in caplog.text


# --- restore in the module and in the device ---------------------------------

def test_write_regio_cache_writes_the_module_and_the_device(recipe_regio : RegioCache,
                                                            recipe_module : Module):
    """`write_regio_cache` is `write_regio_cache_cached` and `write_cache` in one
    call, the module and the device end in the state of the snapshot"""
    cache = RegioCache()
    snapshot(recipe_module, cache)
    in_device = recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var)

    recipe_module.set_cache_var(bytes(recipe_module.size_var))
    assert asyncio.run(recipe_module.write_regio_cache(cache)) is True

    assert recipe_module.copy_cache_var() \
        == cache.cache_read(recipe_module.base_addr_var, recipe_module.size_var)
    assert recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var) == in_device

def test_write_regio_cache_without_a_snapshot_leaves_the_device_alone(recipe_regio : RegioCache,
                                                                     recipe_module : Module):
    cache_absent = RegioCache()
    in_device = recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var)
    before = recipe_module.copy_cache_var()

    assert asyncio.run(recipe_module.write_regio_cache(cache_absent)) is False
    assert recipe_module.copy_cache_var() == before
    assert recipe_regio.cache_read(recipe_module.base_addr_var, recipe_module.size_var) == in_device

def test_write_regio_cache_tree_writes_every_module_and_the_device(tree_regio : RegioCache,
                                                                  tree_root : Module):
    cache = RegioCache()
    snapshot(tree_root, cache, tree = True)
    in_device = {m.base_addr : tree_regio.cache_read(m.base_addr_var, m.size_var)
                 for m in modules_of(tree_root)}
    assert len(in_device) > 1

    # move every module away from the snapshot, in the module and in the device
    for module in modules_of(tree_root):
        module.set_cache_var(bytes([0xA5]) * module.size_var)
        asyncio.run(module.write_cache())
    assert {m.base_addr : tree_regio.cache_read(m.base_addr_var, m.size_var)
            for m in modules_of(tree_root)} != in_device

    assert asyncio.run(tree_root.write_regio_cache_tree(cache)) == len(in_device)
    assert {m.base_addr : tree_regio.cache_read(m.base_addr_var, m.size_var)
            for m in modules_of(tree_root)} == in_device

def test_write_regio_cache_tree_only_writes_what_is_in_the_snapshot(tree_regio : RegioCache,
                                                                   tree_root : Module):
    """the device of a module that is not in the snapshot is not written"""
    kid = tree_root.kids_cached()[0]
    assert kid is not None
    cache = RegioCache()
    snapshot(kid, cache)
    in_device = tree_regio.cache_read(kid.base_addr_var, kid.size_var)
    root_in_device = tree_regio.cache_read(tree_root.base_addr_var, tree_root.size_var)

    tree_root.set_cache_var(bytes([0xA5]) * tree_root.size_var)
    assert asyncio.run(tree_root.write_regio_cache_tree(cache)) == 1

    assert tree_regio.cache_read(kid.base_addr_var, kid.size_var) == in_device
    assert tree_regio.cache_read(tree_root.base_addr_var, tree_root.size_var) == root_in_device
    # the cache of the root still holds the pattern, only the device of the kid
    # was written
    assert tree_root.copy_cache_var() == bytes([0xA5]) * tree_root.size_var


# --- what goes in a snapshot -------------------------------------------------

def test_a_snapshot_of_the_whole_module_restores_the_variables(recipe_module : Module):
    """the default snapshot is the whole module (head, constants, variables), the
    restore writes the variables and checks the constants, it leaves the rest of
    the bytes of the module as they are"""
    cache = RegioCache()
    recipe_module.read_cached_into_regio_cache(cache, include_external_mem = False)
    var_off = recipe_module.base_addr_var - recipe_module.base_addr
    assert cache.region_ranges() == [(recipe_module.base_addr, var_off + recipe_module.size_var)]
    def not_the_variables() -> bytes:
        return bytes(recipe_module.read_cached(recipe_module.base_addr, var_off))
    not_var = not_the_variables()

    recipe_module.set_cache_var(bytes(recipe_module.size_var))
    assert recipe_module.write_regio_cache_cached(cache) is True
    assert recipe_module.copy_cache_var() \
        == cache.cache_read(recipe_module.base_addr_var, recipe_module.size_var)
    assert not_the_variables() == not_var

def test_a_snapshot_can_leave_the_memories_out(recipe_module : Module):
    """the memories are not part of the module, they are the interfaces the head
    declares, `include_external_mem` says whether they go in the snapshot too"""
    mems = recipe_module.arr_external_mem
    assert len(mems) > 0, 'the recipe module has memories'

    with_mem = RegioCache()
    recipe_module.read_cached_into_regio_cache(with_mem, include_const = False)
    only_vars = RegioCache()
    recipe_module.read_cached_into_regio_cache(only_vars, include_const = False,
                                              include_external_mem = False)

    assert only_vars.region_ranges() == [(recipe_module.base_addr_var, recipe_module.size_var)]
    for mem in mems:
        assert with_mem.region_parts(mem.base_addr, mem.size) \
            == [(mem.base_addr, mem.read_cached(0, mem.size))]
        assert only_vars.region_parts(mem.base_addr, mem.size) == []
