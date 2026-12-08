"""Tests for the `$max` / `$min` recipe built-ins and the `derived` section.

A `derived` recipe constant is a value defined from other recipe constants
(ipkg, k, other derived constants declared before it). On the software side
it looks like a `k` constant (a read-only python property, a read-only c++
const method), in the firmware it is an internal constant of the generated
module (a vhdl entity constant, a system verilog localparam), never a
generic / parameter: a firmware instance can not override its value.

In vhdl the entity constants are declared after the port list, so a derived
constant can not enter a vhdl port width (var widths, mem fw_depth /
fw_width), the vhdl generator raises an error when one is used there; in
system verilog the localparams are usable in the port list (elaboration
resolves the module declarations first).

A derived constant with a float value (v_type = "f") is software side only,
a float has no meaning in the firmware map geometry.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

import skmap                                                     # noqa: E402
import skmap.recipe_functions as recipe_functions                # noqa: E402
from skmap.code_generator_parse_recipe import (                  # noqa: E402
    parse_recipe_file, derived_is_hdl_constant)
from skmap.code_generator_parse_resolvable import (              # noqa: E402
    parse_resolvable, resolvable_to_int)

RECIPE_HEAD = """
id = "TDerv"
version = 1
name = "derived_test_module"
sw_module = "DerivedTestModule"
fw_module = "derived_test_module"
"""

RECIPE_IPKG = """
ipkg = [
  {name = "W2", value = 2 },
]
"""

RECIPE_K = """
k = [
  {name = "K_LEN", t = "u8", desc = "a k length"},
  {name = "K_W",   t = "u8", desc = "a k width"},
]
"""

RECIPE_DERIVED = """
derived = [
  {name = "N_NEG", value = "{-1*W2}" },
  {name = "D_K",   value = "{$max(K_W, W2)}", desc = "the larger of a k and an ipkg" },
  {name = "D_D",   value = "{$max(D_K, $min(K_LEN, 40))}" },
  {name = "D_F",   v_type = "f", value = "{$float(D_K)/1024}" },
]
"""

RECIPE_VAR = """
var = [
  {name = "v", t = "u{W2}", acc = "rw", desc = "width from an ipkg constant", v_check = "{ (v >= N_NEG) && (v <= D_D) }"},
]
"""

# the vector length of the mem `t` is a derived constant: the vhdl mem ports
# are sized by fw_depth / fw_width, the vector length of `t` only appears in
# the architecture, where the entity constants are visible
RECIPE_MEM = """
mem = [
  {name = "m", t = "[{D_D}]u8", acc = "ro", desc = "mem with a derived length", fw_depth = "8", fw_width = "8", fw_latency = "1"},
]
"""

# a var width reaches the vhdl entity ports: allowed in system verilog (the
# localparams resolve before the port list), an error in vhdl
RECIPE_VAR_DERIVED_WIDTH = """
var = [
  {name = "v", t = "u{D_K}", acc = "rw", desc = "width from a derived constant", v_check = "{ (v >= N_NEG) && (v <= D_D) }"},
]
"""

RECIPE = RECIPE_HEAD + RECIPE_IPKG + RECIPE_K + RECIPE_DERIVED + RECIPE_VAR + RECIPE_MEM


def recipe_file(tmp_path : Path, body : str) -> Path:
    file = tmp_path / 'derived_test_module.toml'
    file.write_text(body)
    return file

def vhdl_of(tmp_path : Path, body : str) -> str:
    vhd = tmp_path / 'derived_test_module.vhd'
    skmap.generate_vhdl_module(recipe_file(tmp_path, body), vhd)
    return vhd.read_text()

def sv_of(tmp_path : Path, body : str) -> str:
    sv = tmp_path / 'derived_test_module.sv'
    skmap.generate_sv_module(recipe_file(tmp_path, body), sv)
    return sv.read_text()

def py_of(tmp_path : Path, body : str) -> str:
    py = tmp_path / 'derived_test_module.py'
    skmap.generate_py_module(recipe_file(tmp_path, body), py)
    return py.read_text()

def cpp_of(tmp_path : Path, body : str) -> str:
    hpp = tmp_path / 'derived_test_module.hpp'
    cpp = tmp_path / 'derived_test_module.cpp'
    skmap.generate_cpp_module(recipe_file(tmp_path, body), hpp, cpp)
    return hpp.read_text()


# ---------------------------------------------------------------------------
# $max / $min
# ---------------------------------------------------------------------------

def test_max_min_evaluate_at_parse_time():
    name_to_k = {}
    assert resolvable_to_int(parse_resolvable('$max(3, 5)', name_to_k))     == 5
    assert resolvable_to_int(parse_resolvable('$max(5, 3)', name_to_k))     == 5
    assert resolvable_to_int(parse_resolvable('$min(3, 5)', name_to_k))     == 3
    assert resolvable_to_int(parse_resolvable('$min(-2, 1)', name_to_k))    == -2
    assert resolvable_to_int(parse_resolvable('$max(1+1, 3-2)', name_to_k)) == 2
    # nested with the other built-ins
    assert resolvable_to_int(parse_resolvable('$max($min(8, 9), $cdiv(5, 2))', name_to_k)) == 8

def test_max_min_wrong_argument_count():
    with pytest.raises(Exception):
        parse_resolvable('$max(1)', {})
    with pytest.raises(Exception):
        parse_resolvable('$min(1, 2, 3)', {})

def test_runtime_max_min_match_the_builtins():
    # the python runtime function of a $max whose value is only known at
    # runtime (a k register parameter), the same result as the parse time one
    assert recipe_functions.max(3, 5) == resolvable_to_int(parse_resolvable('$max(3, 5)', {}))
    assert recipe_functions.min(3, 5) == resolvable_to_int(parse_resolvable('$min(3, 5)', {}))
    assert recipe_functions.max(-1, -2)   == -1
    assert recipe_functions.min(2.5, 2.7) == 2.5


# ---------------------------------------------------------------------------
# the derived constants in the four generators
# ---------------------------------------------------------------------------

def test_python_derived_is_a_read_only_property(tmp_path):
    src = py_of(tmp_path, RECIPE)
    assert '''    @property
    def D_K(self) -> int:
        return skmap.recipe_functions.max(self.K_W, self.W2)''' in src
    # a derived constant reads instance values (a k register), it is a
    # property of the instance, not a @classproperty of the class
    assert 'def D_K(cls)' not in src
    # the float one has a float return type
    assert '''    @property
    def D_F(self) -> float:''' in src

def test_cpp_derived_is_a_read_only_const_method(tmp_path):
    src = cpp_of(tmp_path, RECIPE)
    assert 'int D_K() const { return recipe_functions::max(K_W(), W2()); }' in src
    assert 'float_t D_F() const' in src
    # an instance method (it can read a k register), not a static one
    assert 'static int D_K()' not in src

def test_vhdl_derived_is_an_entity_constant(tmp_path):
    src = vhdl_of(tmp_path, RECIPE)
    assert 'constant N_NEG : integer := ((-1 * W2));' in src
    assert 'constant D_K : integer := (skmap_recipe_max(K_W, W2));' in src
    # not a generic: a firmware instance can not override the value
    assert 'D_K' not in src.split('generic (')[1].split('port (')[0]
    # an entity declarative part constant: after the port list (vhdl
    # declares the ports before the entity constants), visible in the
    # architecture below
    assert src.index('port (') < src.index('constant D_K') < src.index('end entity')
    assert src.index('constant D_K') < src.index('architecture rtl')

def test_sv_derived_is_a_localparam(tmp_path):
    src = sv_of(tmp_path, RECIPE)
    assert 'localparam int N_NEG = (-1 * W2);' in src
    assert 'localparam int D_K = sksv_basic_pkg::max(K_W, W2);' in src
    # not a parameter: a firmware instance can not override the value
    assert 'parameter int D_K' not in src
    assert src.index('parameter int unsigned K_W') < src.index('localparam int D_K')

def test_float_derived_is_software_side_only(tmp_path):
    py = py_of(tmp_path, RECIPE)
    hpp = cpp_of(tmp_path, RECIPE)
    assert 'def D_F(self)' in py
    assert 'D_F() const' in hpp
    assert 'D_F' not in vhdl_of(tmp_path, RECIPE)
    assert 'D_F' not in sv_of(tmp_path, RECIPE)
    rec = parse_recipe_file(recipe_file(tmp_path, RECIPE))
    by_name = {d.name : d for d in rec.derived}
    assert not derived_is_hdl_constant(by_name['D_F'])
    assert     derived_is_hdl_constant(by_name['D_K'])
    # a derived constant that uses a float one is not a firmware constant
    # either (the dependency is transitive)
    rec.derived.append(type(by_name['D_F'])(
        {'name' : 'D_F_KID', 'value' : '{$max(D_F, 1)}'}, dict(rec.name_to_k)))
    assert not derived_is_hdl_constant(rec.derived[-1])

def test_derived_in_a_var_width_reaches_the_sv_ports_but_not_the_vhdl_ones(tmp_path):
    body = RECIPE_HEAD + RECIPE_IPKG + RECIPE_K + RECIPE_DERIVED + RECIPE_VAR_DERIVED_WIDTH
    # system verilog: the localparam is visible in the port list (the
    # elaboration resolves the declarations of the module before the ports)
    assert 'D_K-1' in sv_of(tmp_path, body)
    # python is not affected by the firmware placement
    assert 'width=self.D_K' in py_of(tmp_path, body)
    # vhdl: the entity constants are declared after the port list, the
    # generator refuses instead of writing an uncompilable port
    with pytest.raises(ValueError, match='D_K'):
        vhdl_of(tmp_path, body)

def test_derived_in_a_mem_vector_length_is_ok_everywhere(tmp_path):
    # the mem of RECIPE has t = "[{D_D}]u8": the vhdl mem ports are sized by
    # fw_depth / fw_width, the vector length of t only appears in the
    # architecture, where the entity constants are visible
    src = vhdl_of(tmp_path, RECIPE)
    assert 'constant D_D : integer := (skmap_recipe_max(D_K, skmap_recipe_min(K_LEN, 40)));' in src

def test_float_derived_in_a_width_is_an_error(tmp_path):
    body = (RECIPE_HEAD + RECIPE_IPKG + RECIPE_K
            + '\nderived = [\n  {name = "D_F", v_type = "f", value = "{W2}" },\n]\n'
            + '\nvar = [\n  {name = "v", t = "u{D_F}", acc = "rw", desc = "float width"},\n]\n')
    with pytest.raises(Exception, match='D_F'):
        vhdl_of(tmp_path, body)
    with pytest.raises(Exception, match='D_F'):
        sv_of(tmp_path, body)


# ---------------------------------------------------------------------------
# parse rules
# ---------------------------------------------------------------------------

def test_derived_may_only_use_earlier_names(tmp_path):
    # a derived constant uses D_K, which is declared after it
    body = (RECIPE_HEAD + RECIPE_IPKG + RECIPE_K
            + '\nderived = [\n  {name = "A", value = "{D_K}" },\n'
            + '  {name = "D_K", value = "{W2}" },\n]\n' + RECIPE_VAR)
    with pytest.raises(Exception):
        parse_recipe_file(recipe_file(tmp_path, body))

def test_derived_name_must_be_unique(tmp_path):
    body = (RECIPE_HEAD + RECIPE_IPKG + RECIPE_K
            + '\nderived = [\n  {name = "W2", value = "1" },\n]\n' + RECIPE_VAR)
    with pytest.raises(Exception, match='W2'):
        parse_recipe_file(recipe_file(tmp_path, body))

def test_static_guard_rejects_instance_values_in_ipkg(tmp_path):
    # the ipkg values are class / static constants, a derived constant can
    # read a k register, an ipkg may not depend on that (the generator
    # guards it, see the assert in the c++ ipkg function and the scope
    # assert of the python to_python_source)
    body = (RECIPE_HEAD + RECIPE_IPKG + RECIPE_K
            + '\nderived = [\n  {name = "D_K", value = "{W2}" },\n]\n'
            + '\nvar = [\n  {name = "v", t = "u{D_K}", acc = "rw", desc = "v"},\n]\n')
    rec = parse_recipe_file(recipe_file(tmp_path, body))
    from skmap.code_generator_parse_resolvable import parse_resolvable
    from skmap.code_generator_cpp import _value_references_k
    assert not _value_references_k(parse_resolvable('W2', rec.name_to_k))
    assert     _value_references_k(parse_resolvable('D_K', rec.name_to_k))

def test_derived_value_is_not_hashed_but_its_name_is(tmp_path):
    # changing the value expression of a derived constant does not change
    # the checksum (the value of a constant is not hashed, the names that
    # use it are), renaming it does
    base = parse_recipe_file(recipe_file(tmp_path, RECIPE)).checksum()
    same = parse_recipe_file(recipe_file(
        tmp_path, RECIPE.replace('value = "{$max(K_W, W2)}"',
                                 'value = "{$max(K_W, $min(K_LEN, 7))}"'))).checksum()
    assert base == same
    other = parse_recipe_file(recipe_file(
        tmp_path, RECIPE.replace('{name = "D_D",', '{name = "D_D2",')
                               .replace('<= D_D)', '<= D_D2)')
                               .replace('[{D_D}]', '[{D_D2}]'))).checksum()
    assert base != other
