"""Tests for the RegVec char vector string access and the recipe runtime
functions shared by the generators.

* `RegVec.write_str` / `write_str_cached` (the functions the code generators
  emit for a rw char vector, the twin of RegVec::write_str_cached in the C++
  library)
* `recipe_functions.clog2` matches the generator side eval of `$clog2`
  (code_generator_parse_resolvable.resolvable_to_int) for every argument,
  including 0
* the recipe `/` of a static eval (resolvable_to_int, `_eval_with`) folds to
  the same floor division as constant folding and the generated python `//`

Run with: python3 -m pytest pip/skmap/tests -q
"""

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

import skmap                                                     # noqa: E402
from skmap.basic_types import ValueKind, promote_to_sw_w         # noqa: E402
from skmap import recipe_functions                               # noqa: E402
from skmap.code_generator_parse_resolvable import (               # noqa: E402
    parse_resolvable, resolvable_to_int,
)


class ModuleStub:
    """Enough of a skmap.Module for a standalone Reg."""

    def __init__(self):
        self._byte_align = 1
        self._cache = bytearray(1024)
        self.base_addr = 0
        self.arr_reg_k = []

    def _byte_aligment_from_val_width(self, width):
        return max(self._byte_align, promote_to_sw_w(width) // 8)

    def read_cached(self, addr : int, size : int) -> bytes:
        return bytes(self._cache[addr:addr+size])

    def write_bytes_cached(self, addr : int, data : bytes):
        self._cache[addr:addr+len(data)] = data

    async def read_bytes(self, addr : int, size : int) -> bytes:
        return bytes(self._cache[addr:addr+size])

    async def write_bytes(self, addr : int, data : bytes):
        self._cache[addr:addr+len(data)] = data


def make_reg_vec_char(vec_len : int, width : int = 8) -> skmap.RegVec:
    reg = skmap.RegVec(ModuleStub(), name='test_str',
                       value_type=skmap.ValueType(kind=ValueKind.char, width=width,
                                                  vec_len=vec_len),
                       acc=skmap.Acc.rw, desc='test char vector')
    reg.addr = 0
    return reg


# ---------- RegVec string access ----------

def test_reg_vec_write_str_cached_round_trip():
    reg = make_reg_vec_char(4)
    reg.write_str_cached('abcd')
    assert reg.read_str_cached() == 'abcd'

def test_reg_vec_write_str_cached_one_char_per_element():
    # every character lives in the low byte of its element
    reg = make_reg_vec_char(3)
    reg.write_str_cached('xyz')
    assert reg.read_list_uint_cached() == [ord('x'), ord('y'), ord('z')]

def test_reg_vec_write_str_wide_elements():
    # a char element wider than 8 bits keeps the char in its low byte
    reg = make_reg_vec_char(2, width=16)
    reg.write_str_cached('hi')
    assert reg.read_str_cached() == 'hi'

def test_reg_vec_write_str_wrong_length():
    reg = make_reg_vec_char(4)
    with pytest.raises(AssertionError):
        reg.write_str_cached('abc')

def test_reg_vec_write_str_writes_through_the_device():
    # write_str (non cached) goes through the module device functions
    reg = make_reg_vec_char(2)
    asyncio.run(reg.write_str('ok'))
    assert reg.read_str_cached() == 'ok'


# ---------- recipe_functions.clog2 ----------

def test_clog2_matches_generator_eval():
    # the runtime $clog2 (python runtime == generator == $clog2 == vhdl
    # ceil_log_base, they used to differ for the argument 0)
    for x in [0, 1, 2, 3, 4, 5, 8, 1024]:
        node = parse_resolvable(f'$clog2({x})', {})
        assert recipe_functions.clog2(x) == resolvable_to_int(node)

def test_clog2_values():
    assert recipe_functions.clog2(0) == 0
    assert recipe_functions.clog2(1) == 0
    assert recipe_functions.clog2(2) == 1
    assert recipe_functions.clog2(3) == 2
    assert recipe_functions.clog2(4) == 2
    assert recipe_functions.clog2(5) == 3
    assert recipe_functions.clog2(8) == 3


# ---------- the recipe `/` and `%` static eval ----------

def test_div_static_eval_truncates_everywhere():
    # a k / ipkg leaf is evaluated through resolvable_to_int, two constants
    # fold in make_resolvable_function: `{RO_LEN/2}` with RO_LEN=7 and the
    # literal `7/2` must give the same number (they used to be 4 and 3).
    # Both truncate towards zero, like the generated vhdl / c++ and like the
    # generated python (which renders recipe_functions.trunc_div)
    from skmap.code_generator_parse_resolvable import make_resolvable_function, BultiInOperation, ResolvableFunctionOperation
    class Leaf:
        def __init__(self, name, value):
            self.name = name
            self.value = value
    assert make_resolvable_function(7, BultiInOperation.div, 2) == 3
    via_leaf = resolvable_to_int(ResolvableFunctionOperation(Leaf('RO_LEN', 7), BultiInOperation.div, 2))
    assert via_leaf == 3
    # negative operands truncate (python `//` would floor to -4)
    assert make_resolvable_function(-7, BultiInOperation.div, 2) == -3
    via_leaf = resolvable_to_int(ResolvableFunctionOperation(Leaf('NEG', -7), BultiInOperation.div, 2))
    assert via_leaf == -3
    # the remainder follows the truncated division (c++ `%`, vhdl `rem`)
    assert resolvable_to_int(ResolvableFunctionOperation(Leaf('NEG', -7), BultiInOperation.mod, 2)) == -1

def test_trunc_div_mod_functions():
    # matches the c++ `/` and `%` on every sign combination
    assert recipe_functions.trunc_div(7, 2) == 3
    assert recipe_functions.trunc_div(-7, 2) == -3
    assert recipe_functions.trunc_div(7, -2) == -3
    assert recipe_functions.trunc_div(-7, -2) == 3
    assert recipe_functions.trunc_mod(7, 2) == 1
    assert recipe_functions.trunc_mod(-7, 2) == -1
    assert recipe_functions.trunc_mod(7, -2) == 1
    assert recipe_functions.trunc_mod(-7, -2) == -1
    assert recipe_functions.trunc_div(0, 5) == 0
    assert recipe_functions.trunc_mod(0, 5) == 0

def test_generated_python_div_mod_truncate():
    # the generated python renders int `/` and `%` as the truncating runtime
    # functions (its native `//` / `%` floor, the vhdl / c++ operators truncate)
    from skmap.code_generator_py import to_python_source
    from skmap.code_generator_parse_resolvable import parse_resolvable
    src = to_python_source(parse_resolvable('v / 2', {}, params={'v': skmap.VType.s}))
    assert 'trunc_div' in src and '//' not in src
    src = to_python_source(parse_resolvable('v % 2', {}, params={'v': skmap.VType.s}))
    assert 'trunc_mod' in src
    env = {'skmap': skmap, 'v': -7}
    assert eval(to_python_source(parse_resolvable('v / 2', {}, params={'v': skmap.VType.s})), env) == -3
    assert eval(to_python_source(parse_resolvable('v % 2', {}, params={'v': skmap.VType.s})), env) == -1
