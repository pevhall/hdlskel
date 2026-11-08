"""Tests for the `fw_init` recipe option, the value a variable of the firmware
boots with (see skmap.code_generator_parse_recipe.FwInit).

The value comes either from the recipe itself -- an integer / a bool or a
`{...}` equation -- and then the firmware module needs no generic for it, or
from a generic of the firmware module, named `k` (a generic with the type of
the variable) or `k_int` (an integer / integer_vector generic). Without the
option the variable boots with 0.

The firmware side of it is the `get_REGS_VAR_WR_INIT` function of the generated
module, it maps every variable with its init value, so most tests look at that.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

import skmap                                                     # noqa: E402
from skmap.code_generator_parse_recipe import FwInit, FwInitMode, parse_recipe_file  # noqa: E402

RECIPE_HEAD = """
id = "TFwi"
version = 1
name = "fw_init_test_module"
sw_module = "FwInitTestModule"
fw_module = "fw_init_test_module"
desc = "fw_init test"
ipkg = [
  {name = "INT_1", value = 1},
  {name = "INT_4", value = 4},
]
k = []
"""

RECIPE_VARS = """
var = [
  {name = "v_zero", t = "u8",    acc = "rw", desc = "no fw_init"},
  {name = "v_word", t = "u8",    acc = "rw", desc = "fw_init named zero", fw_init = "zero"},
  {name = "v_int",  t = "u8",    acc = "rw", desc = "integer of the recipe", fw_init = 3},
  {name = "v_neg",  t = "s8",    acc = "rw", desc = "negative integer, signed", fw_init = -5},
  {name = "v_bool", t = "b1",    acc = "rw", desc = "bool of the recipe", fw_init = true},
  {name = "v_eq",   t = "u4",    acc = "rw", desc = "equation of the recipe", fw_init = "{INT_1 + INT_4}"},
  {name = "v_k",    t = "u8",    acc = "rw", desc = "generic of the type", fw_init = "k"},
  {name = "v_kint", t = "u8",    acc = "rw", desc = "integer generic", fw_init = "k_int"},
  {name = "v_vec",  t = "[2]u8", acc = "rw", desc = "integer vector generic", fw_init = "k_int"},
]
"""


def recipe_file(tmp_path : Path, var : str = RECIPE_VARS, head : str = RECIPE_HEAD) -> Path:
    file = tmp_path / 'fw_init_test_module.toml'
    file.write_text(head + var)
    return file


def vhdl_of(tmp_path : Path, var : str = RECIPE_VARS, head : str = RECIPE_HEAD) -> str:
    """The generated vhdl, the whole file."""
    vhd = tmp_path / 'fw_init_test_module.vhd'
    skmap.generate_vhdl_module(recipe_file(tmp_path, var, head), vhd)
    return vhd.read_text()


def generics_of(vhdl : str) -> str:
    """The generic list of the entity."""
    start = vhdl.index('generic (')
    return vhdl[start:vhdl.index('  port (', start)]


def wr_init_of(vhdl : str) -> str:
    """The body of get_REGS_VAR_WR_INIT, the init value of every variable."""
    start = vhdl.index('function get_REGS_VAR_WR_INIT')
    begin  = vhdl.index('  begin', start)
    return vhdl[begin:vhdl.index('return vec_int_0to', begin)]


def one_var(var : str) -> str:
    """A recipe with a single variable, `var` is its recipe line."""
    return f'var = [\n  {var}\n]\n'


# ---------------------------------------------------------------- the parse


def test_fw_init_of_the_recipe(tmp_path):
    """Every way of writing fw_init ends up in the mode and value it means."""
    recipe = parse_recipe_file(recipe_file(tmp_path))
    init = {v.name: v.fw_init for v in recipe.var}

    # no option, or the option named zero: the variable boots with 0
    assert init['v_zero'].mode is FwInitMode.zero
    assert init['v_word'].mode is FwInitMode.zero
    assert init['v_zero'].value is None

    # the value of the recipe itself, no generic
    assert init['v_int'].mode is FwInitMode.use_value
    assert init['v_int'].value == 3
    assert init['v_neg'].value == -5
    # a bool is the bit 1, not an integer generic
    assert init['v_bool'].mode is FwInitMode.use_value
    assert init['v_bool'].value == 1
    assert init['v_eq'].mode is FwInitMode.resolvable

    # the value comes from a generic, there is nothing to store here
    assert init['v_k'].mode is FwInitMode.k
    assert init['v_k'].value is None
    assert init['v_kint'].mode is FwInitMode.k_int
    assert init['v_vec'].mode is FwInitMode.k_int


def test_uses_fw_k_and_uses_recipe_value():
    """What the two properties of the mode say, the vhdl generator uses them to
    decide about the generic and the value."""
    assert FwInitMode.zero.uses_fw_k       is False
    assert FwInitMode.k.uses_fw_k          is True
    assert FwInitMode.k_int.uses_fw_k      is True
    assert FwInitMode.use_value.uses_fw_k  is False
    assert FwInitMode.resolvable.uses_fw_k is False

    assert FwInitMode.use_value.uses_recipe_value  is True
    assert FwInitMode.resolvable.uses_recipe_value is True
    assert FwInitMode.k.uses_recipe_value          is False
    assert FwInitMode.k_int.uses_recipe_value      is False
    assert FwInitMode.zero.uses_recipe_value       is False


def test_fw_init_directly():
    """The FwInit object does not need a recipe, the modes that name a generic
    do not use name_to_k."""
    assert FwInit(None, {}).mode is FwInitMode.zero
    assert FwInit(7, {}).mode is FwInitMode.use_value
    assert FwInit(7, {}).value == 7
    assert FwInit(True, {}).value == 1        # a bool before the int it derives from
    assert FwInit(False, {}).value == 0
    assert FwInit('k', {}).mode is FwInitMode.k
    assert FwInit('k_int', {}).mode is FwInitMode.k_int
    assert FwInit('zero', {}).mode is FwInitMode.zero


@pytest.mark.parametrize('value, error', [
    ('nope',        'is not one of'),
    ('1',           'without quotes'),          # an integer is written unquoted
    ('use_value',   'pass the value'),          # these two take the value itself
    ('resolvable',  'pass the value'),
    (1.5,           'is not an integer'),
    ('{1 + 1',      'does not end with'),
])
def test_bad_fw_init(value, error):
    with pytest.raises(RuntimeError, match=error):
        FwInit(value, {})


# ------------------------------------------------------------- the vhdl side


def test_only_the_generic_modes_get_a_generic(tmp_path):
    """`k` / `k_int` add a generic, the value of the recipe does not."""
    generics = generics_of(vhdl_of(tmp_path))
    assert 'V_K_INIT : unsigned(8-1 downto 0)' in generics
    assert 'V_KINT_INIT : integer' in generics
    assert 'V_VEC_INIT : integer_vector' in generics
    for name in ('V_ZERO_INIT', 'V_WORD_INIT', 'V_INT_INIT', 'V_NEG_INIT',
                 'V_BOOL_INIT', 'V_EQ_INIT'):
        assert name not in generics


def test_value_of_the_recipe_is_in_the_init_vector(tmp_path):
    """The value is written into the init vector of the module, the firmware
    needs no generic and no process for it."""
    wr_init = wr_init_of(vhdl_of(tmp_path))
    assert 'val_i=>3, w_i=>8, signed_i=>FALSE' in wr_init          # fw_init = 3
    assert 'val_i=>1, w_i=>1, signed_i=>FALSE' in wr_init          # fw_init = true
    assert 'val_i=>-5, w_i=>8, signed_i=>TRUE' in wr_init          # a signed variable
    assert 'val_i=>(INT_1 + INT_4), w_i=>4' in wr_init             # fw_init = "{...}"
    assert 'val_i=>V_K_INIT' in wr_init                            # the two generic modes
    assert 'val_i=>V_KINT_INIT, w_i=>8' in wr_init
    assert 'val_i=>V_VEC_INIT' in wr_init


def test_without_fw_init_there_is_no_init_vector(tmp_path):
    """A module without any fw_init does not get the init vector at all."""
    vhdl = vhdl_of(tmp_path, one_var('{name = "plain", t = "u8", acc = "rw", desc = "d"}'))
    assert 'get_REGS_VAR_WR_INIT' not in vhdl
    assert 'REGS_VAR_WR_INIT' not in vhdl


def test_named_zero_maps_like_no_option(tmp_path):
    """`fw_init = "zero"` maps the variable exactly like a variable without the
    option: a byte increment, no init value."""
    wr_init = wr_init_of(vhdl_of(tmp_path))
    def line_of(name):
        return [l for l in wr_init.splitlines() if l.strip().endswith(f'-- {name}')][0].strip()
    assert 'skmap_map_acc_byte_inc' in line_of('v_zero')
    assert line_of('v_zero')[:-len('v_zero')] == line_of('v_word')[:-len('v_word')]


def test_only_zero_init_has_no_init_vector(tmp_path):
    """A module whose variables all boot with 0 does not get the init vector,
    named `zero` counts as no option here too."""
    plain = vhdl_of(tmp_path, one_var('{name = "v", t = "u8", acc = "rw", desc = "d"}'))
    word  = vhdl_of(tmp_path, one_var('{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = "zero"}'))
    assert 'REGS_VAR_WR_INIT' not in plain
    assert 'REGS_VAR_WR_INIT' not in word


@pytest.mark.parametrize('var', [
    '{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = 255}',
    '{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = 0}',
    '{name = "v", t = "s4", acc = "rw", desc = "d", fw_init = 7}',
    '{name = "v", t = "s4", acc = "rw", desc = "d", fw_init = -8}',
    '{name = "v", t = "b1", acc = "rw", desc = "d", fw_init = 1}',
    '{name = "v", t = "u4", acc = "rw", desc = "d", fw_init = "{INT_4}"}',
])
def test_value_at_the_edge_fits(var, tmp_path):
    assert 'skmap_map_acc_k' in wr_init_of(vhdl_of(tmp_path, one_var(var)))


@pytest.mark.parametrize('var, width', [
    ('{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = 256}',   '0 .. 255'),
    ('{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = -1}',    '0 .. 255'),
    ('{name = "v", t = "s4", acc = "rw", desc = "d", fw_init = 8}',    '-8 .. 7'),
    ('{name = "v", t = "s4", acc = "rw", desc = "d", fw_init = -9}',   '-8 .. 7'),
    ('{name = "v", t = "b1", acc = "rw", desc = "d", fw_init = 2}',     '0 .. 1'),
    # an equation is checked with its value, not with its text
    ('{name = "v", t = "u4", acc = "rw", desc = "d", fw_init = "{INT_4 * INT_4 * INT_4}"}', '0 .. 15'),
])
def test_value_not_fitting_the_width_is_refused(var, width, tmp_path):
    """A value the firmware would cut off is refused while generating."""
    with pytest.raises(RuntimeError, match='does not fit'):
        vhdl_of(tmp_path, one_var(var))


def test_vector_with_a_value_of_the_recipe_is_refused(tmp_path):
    """Every lane would need its own value, for a vector the generic modes
    stay the way to go."""
    for fw_init in ('3', '"{INT_1}"'):
        with pytest.raises(RuntimeError, match='can not be used with a vector'):
            vhdl_of(tmp_path, one_var(f'{{name = "v", t = "[2]u8", acc = "rw", desc = "d", fw_init = {fw_init}}}'))


def test_value_using_a_k_register_is_not_checked(tmp_path):
    """The value of a `k` register comes from the firmware, an equation that
    uses one can not be checked here (and is not refused)."""
    head = RECIPE_HEAD.replace('k = []', 'k = [\n  {name = "K_W", t = "u8", desc = "a k register"}\n]')
    var = one_var('{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = "{K_W}"}')
    vhdl = vhdl_of(tmp_path, var, head)
    assert 'val_i=>(K_W)' in wr_init_of(vhdl)


@pytest.mark.parametrize('fw_init', ['"{10/4.0}"', '"2.5"'])
def test_value_has_to_be_a_whole_number(fw_init, tmp_path):
    """a float would be cut off by the width, it is refused with the value in
    the message (the equation is refused by the expression parser, the quoted
    number is not a mode and not an integer either)."""
    with pytest.raises((RuntimeError, TypeError), match = '2.5'):
        vhdl_of(tmp_path, one_var(f'{{name = "v", t = "u8", acc = "rw", desc = "d", fw_init = {fw_init}}}'))


# --------------------------------------------------------------- the checksum

ONE_VAR = '{name = "v", t = "s8", acc = "rw", desc = "d"}'


def checksum_of(tmp_path : Path, var : str, head : str = RECIPE_HEAD) -> str:
    return parse_recipe_file(recipe_file(tmp_path, var, head)).checksum_str()


@pytest.mark.parametrize('fw_init', [
    '"zero"', '3', '-5', '0', 'true', 'false', '"{INT_1 + INT_4}"', '"k"', '"k_int"',
])
def test_fw_init_does_not_change_the_checksum(fw_init, tmp_path):
    """The checksum is how the software and the firmware check that they agree
    on the register map (the names, the widths, the access types, the value
    checks and the value conversions). `fw_init` is the value a variable boots
    with in the firmware: the software reads the module the same way with it or
    without it, so no way of writing it is hashed."""
    without   = checksum_of(tmp_path, one_var(ONE_VAR))
    with_init = checksum_of(tmp_path, one_var(ONE_VAR[:-1] + f', fw_init = {fw_init}}}'))
    assert with_init == without


def test_two_different_init_values_have_the_same_checksum(tmp_path):
    """Only the boot value of a firmware variable changed, the software side is
    still valid (no regenerated file and no re-taken regio image because of
    it)."""
    first  = checksum_of(tmp_path, one_var(ONE_VAR[:-1] + ', fw_init = 3}'))
    second = checksum_of(tmp_path, one_var(ONE_VAR[:-1] + ', fw_init = -5}'))
    assert first == second


def test_the_software_side_does_not_know_fw_init(tmp_path):
    """The generated python module (the software side) has no trace of the
    option: two recipes that differ only in fw_init generate the same file, and
    the vhdl of both asks the firmware module for the same checksum."""
    def py_of(fw_init : str) -> str:
        py = tmp_path / 'fw_init_test_module.py'
        skmap.generate_py_module(recipe_file(tmp_path, one_var(ONE_VAR[:-1] + fw_init + '}')), py)
        return py.read_text()

    def vhdl_checksum(fw_init : str) -> str:
        vhdl = vhdl_of(tmp_path, one_var(ONE_VAR[:-1] + fw_init + '}'))
        return re.search(r'SKMAP_CHECKSUM\s*=>\s*(\S+),', vhdl).group(1)

    for fw_init in (', fw_init = 3', ', fw_init = -5', ', fw_init = "k"', ', fw_init = "k_int"'):
        assert py_of(fw_init)  == py_of('')
        assert vhdl_checksum(fw_init) == vhdl_checksum('')


# ------------------------------------------------- the value as a vhdl integer

@pytest.mark.parametrize('var, signed_i', [
    ('{name = "v", t = "u8",  acc = "rw", desc = "d", fw_init = 1}',  'FALSE'),
    ('{name = "v", t = "x1",  acc = "rw", desc = "d", fw_init = 1}',  'FALSE'),
    ('{name = "v", t = "s8",  acc = "rw", desc = "d", fw_init = -1}', 'TRUE'),
    ('{name = "v", t = "s16", acc = "rw", desc = "d", fw_init = 5}',  'TRUE'),
    # `skmap_map_acc_k` takes the value as a vhdl integer (signed, it stops at
    # 2**31-1) and can not do the negative wrap it describes for `signed_i =>
    # FALSE` on a value that fills the whole register, it refuses w_i > 31 then
    ('{name = "v", t = "u32", acc = "rw", desc = "d", fw_init = 1}',  'TRUE'),
    ('{name = "v", t = "x32", acc = "rw", desc = "d", fw_init = 1}',  'TRUE'),
    ('{name = "v", t = "s32", acc = "rw", desc = "d", fw_init = -1}', 'TRUE'),
])
def test_signed_i_of_an_init_value(var, signed_i, tmp_path):
    """A negative value needs the signed way, and so does a value that fills a
    whole 32 bit register."""
    assert f'signed_i=>{signed_i}' in wr_init_of(vhdl_of(tmp_path, one_var(var)))


def test_signed_i_of_a_k_int_init_value(tmp_path):
    """the integer generic of a 32 bit variable has the same constraint"""
    vhdl = vhdl_of(tmp_path, one_var('{name = "v", t = "u32", acc = "rw", desc = "d", fw_init = "k_int"}'))
    assert 'val_i=>V_INIT, w_i=>32, signed_i=>TRUE' in wr_init_of(vhdl)


def test_signed_i_of_a_k_register_value(tmp_path):
    """a `k` register of 32 bits is a vhdl integer too"""
    head = RECIPE_HEAD.replace('k = []', 'k = [\n  {name = "K_U32", t = "u32", desc = "a 32 bit k register"}\n]')
    vhdl = vhdl_of(tmp_path, one_var('{name = "v", t = "u8", acc = "rw", desc = "d"}'), head)
    assert 'val_i=>K_U32, w_i=>32, signed_i=>TRUE' in vhdl


@pytest.mark.parametrize('var, error', [
    # a value of the recipe goes to the firmware as a vhdl integer
    ('{name = "v", t = "u32", acc = "rw", desc = "d", fw_init = 2147483648}', 'vhdl integer'),
    ('{name = "v", t = "s32", acc = "rw", desc = "d", fw_init = -2147483649}', 'vhdl integer'),
    ('{name = "v", t = "u32", acc = "rw", desc = "d", fw_init = -1}', 'does not fit in unsigned'),
])
def test_value_the_firmware_can_not_carry_is_refused(var, error, tmp_path):
    with pytest.raises(RuntimeError, match = error):
        vhdl_of(tmp_path, one_var(var))


def test_biggest_vhdl_integer_is_still_a_value_of_the_recipe(tmp_path):
    """2**31-1 fits in the vhdl integer and in a 32 bit register"""
    vhdl = vhdl_of(tmp_path, one_var('{name = "v", t = "u32", acc = "rw", desc = "d", fw_init = 2147483647}'))
    assert 'val_i=>2147483647, w_i=>32, signed_i=>TRUE' in wr_init_of(vhdl)
