"""Tests for the k register build time checks and for the moved
fw_opts.ports_use_basic_types option.

The `k` section of a recipe adds a generic / parameter per k register; the
generated vhdl and system verilog modules check those values at build time
(elaboration): a value that does not fit the bit width of its register stops
the run (a vhdl `assert ... severity FAILURE` in the architecture, a `$fatal`
in a system verilog `final` block).

fw_opts.ports_use_basic_types left the recipe file and became the
--ports-use-basic-types command line flag of generate_vhdl.py, i.e. the
`ports_use_basic_types` argument of skmap.generate_vhdl_module.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

import skmap                                                     # noqa: E402
from skmap.code_generator_parse_recipe import parse_recipe_file  # noqa: E402

RECIPE_HEAD = """
id = "TKchk"
version = 1
name = "k_check_test_module"
sw_module = "KCheckTestModule"
fw_module = "k_check_test_module"
desc = "k check test"
"""

RECIPE_IPKG = """
ipkg = [
  {name = "W11", value = 11 },
]
"""

RECIPE_K = """
k = [
  {name = "K_U8",  t = "u8",         desc = "8 bit unsigned"},
  {name = "K_S16", t = "s16",        desc = "16 bit signed"},
  {name = "K_U32", t = "u32",        desc = "32 bit, no build time check possible"},
  {name = "K_B",   t = "b", desc = "flag, no build time check", flags = [
     {name = "K_FLAG0", desc = "flag 0"},
  ]},
  {name = "K_EQ",  t = "s{W11}", desc = "width from a recipe constant"},
]
"""

RECIPE_K = RECIPE_IPKG + RECIPE_K

RECIPE_VAR = """
var = [
  {name = "v", t = "u8", acc = "rw", desc = "one variable"},
]
"""


def recipe_file(tmp_path: Path, body: str) -> Path:
    file = tmp_path / 'k_check_test_module.toml'
    file.write_text(RECIPE_HEAD + body)
    return file


def vhdl_of(tmp_path: Path, body: str) -> str:
    vhd = tmp_path / 'k_check_test_module.vhd'
    skmap.generate_vhdl_module(recipe_file(tmp_path, body), vhd)
    return vhd.read_text()


def sv_of(tmp_path: Path, body: str) -> str:
    sv = tmp_path / 'k_check_test_module.sv'
    skmap.generate_sv_module(recipe_file(tmp_path, body), sv)
    return sv.read_text()


# ---------------------------------------------------------- k build time checks


def test_k_value_checks_in_the_generated_vhdl(tmp_path):
    """Every k register with a checkable width gets a vhdl assert (the
    natural / integer kinds of the u / s types, checked at elaboration)."""
    vhdl = vhdl_of(tmp_path, RECIPE_K + RECIPE_VAR)
    assert 'assert K_U8 < 2**8 severity FAILURE;' in vhdl
    assert 'assert K_S16 <   2**(' + '16-1) severity FAILURE;' in vhdl
    assert 'assert K_S16 >= -2**(16-1) severity FAILURE;' in vhdl
    # u32 is the range of the vhdl integer generic itself, nothing to check;
    # a flag has no numeric range either
    assert 'K_U32 <' not in vhdl
    assert 'assert K_B' not in vhdl


def test_k_value_checks_in_the_generated_sv(tmp_path):
    """The system verilog generator keeps its replica of the checks: a
    $fatal of a final block for every k register with a static width < 32."""
    sv = sv_of(tmp_path, RECIPE_K + RECIPE_VAR)
    assert 'final begin' in sv
    assert 'if (K_U8 >= (32\'h1 << 8)) $fatal' in sv
    assert '$signed(K_S16)' in sv
    assert 'K_U32 >=' not in sv
    assert 'K_B >=' not in sv


def test_k_width_from_a_recipe_constant(tmp_path):
    """A k register can have its width in a recipe constant (t = "s{W11}").
    The vhdl generator passed to compare that width with a number and crashed
    on the constant (both generators now write the vhdl / sv name of the
    constant and evaluate it only for the build time checks)."""
    vhdl = vhdl_of(tmp_path, RECIPE_K + RECIPE_VAR)
    assert 'val_i=>K_EQ, w_i=>W11, signed_i=>TRUE' in vhdl
    assert 'assert K_EQ <   2**(W11-1) severity FAILURE;' in vhdl
    assert 'assert K_EQ >= -2**(W11-1) severity FAILURE;' in vhdl
    sv = sv_of(tmp_path, RECIPE_K + RECIPE_VAR)
    assert 'W11' in sv


# ------------------------------------------------- SKMAP_KIDS int array parameter


def test_skmap_kids_is_an_int_array_parameter(tmp_path):
    """The kid addresses travel as an int array parameter (one address per
    element), not as a flattened bit vector."""
    sv = sv_of(tmp_path, RECIPE_K + RECIPE_VAR)
    assert 'parameter int          SKMAP_KIDS[max(1,SKMAP_KIDS_LEN)]' in sv
    assert '.SKMAP_KIDS            (SKMAP_KIDS),' in sv
    assert 'SKMAP_KIDS_FLAT' not in sv


# --------------------------------------------- ports_use_basic_types left the toml


def test_ports_use_basic_types_is_rejected_in_the_recipe(tmp_path):
    """The recipe option was removed, a recipe that still sets it names the
    command line flag that replaced it."""
    body = 'fw_opts = { ports_use_basic_types = true }\n' + RECIPE_VAR
    with pytest.raises(ValueError, match='--ports-use-basic-types'):
        parse_recipe_file(recipe_file(tmp_path, body))


def test_ports_use_basic_types_flag_of_the_vhdl_generator(tmp_path):
    """The flag switches the ports to the plain std_logic[_vector] view, the
    default keeps the typed one."""
    vhd = tmp_path / 'k_check_test_module.vhd'
    recipe = recipe_file(tmp_path, 'ipkg = []\nk = []\n' + RECIPE_VAR)

    skmap.generate_vhdl_module(recipe, vhd)
    assert 'ramface_rqst_i : in ramface_rqst_t' in vhd.read_text()

    skmap.generate_vhdl_module(recipe, vhd, ports_use_basic_types=True)
    vhdl = vhd.read_text()
    # the entity port list uses the plain std_logic[_vector] view (the
    # ramface_rqst_i record only shows up in the child port map, not here)
    ports = vhdl[vhdl.index('port ('):vhdl.index('end entity')]
    assert 'ramface_rqst_i : in ramface_rqst_t' not in ports
    assert 'ramface_rqst_en_i' in ports
    assert 'ramface_rqst_addr_i : in  std_ulogic_vector' in ports
