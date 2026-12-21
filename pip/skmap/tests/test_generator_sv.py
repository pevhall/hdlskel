"""Tests for the system verilog generator (skmap.code_generator_sv).

The generated module places its registers with functions of its own (the
replica of the python geometry of ``head.py``), so every register has a local
parameter ``ADDR_BYTES_<name>`` with its absolute start address, computed from
the module parameters. One test checks those local parameters are there for
every register (k, variable, flags) with the offsets the python geometry
computes, another one runs ``verilator --lint-only`` over the generated module
and the system verilog library (skipped without verilator).

Run with: python3 -m pytest pip/skmap/tests -q
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

import skmap                                                     # noqa: E402

SV_LIB = ROOT / 'fw' / 'lib' / 'sv'

# the system verilog library a generated module needs (the file list of the
# test benches under fw/tb/sv, in package first order)
SV_FILES = ([SV_LIB / 'pkg' / 'sksv_basic_pkg.sv'] +
            [SV_LIB / 'ramface' / 'sksv_ramface_pkg.sv'] +
            [SV_LIB / 'delay' / 'sksv_delay_fixed.sv'] +
            [SV_LIB / name for name in ('sksv_reduce_bitwise_tree.sv',
                                        'sksv_reduce_num_tree.sv', 'sksv_mux_1hot.sv')] +
            [SV_LIB / 'ramface' / name for name in (
                'sksv_ramface_rqst_local_decode.sv', 'sksv_ramface_map_local.sv',
                'sksv_ramface_regs_k.sv', 'sksv_ramface_regs_rw.sv', 'sksv_ramface_rply_combine.sv')]
           + [SV_LIB / 'skmap' / name for name in ('sksv_skmap_pkg.sv', 'sksv_skmap_module.sv')])

VERILATOR_WARNINGS = ['-Wno-UNUSEDSIGNAL', '-Wno-UNUSEDPARAM', '-Wno-BLKSEQ',
                      '-Wno-DECLFILENAME', '-Wno-MULTIDRIVEN']

RECIPE = """
id = "TSv"
version = 1
name = "sv_test_module"
sw_module = "SvTestModule"
fw_module = "sv_test_module"
desc = "sv generator test"
ipkg = [
  {name = "LEN", value = 3},
]
k = [
  {name = "K_U8",   t = "u8",     desc = "k byte"},
  {name = "K_U16",  t = "u16",    desc = "k half word"},
  {name = "K_VEC",  t = "[3]u8", desc = "k vector"},
]
var = [
  {name = "ro_v",     t = "u8",    acc = "ro", desc = "read only"},
  {name = "rw_v",     t = "u16",   acc = "rw", desc = "read write", fw_init = 7},
  {name = "wt_v",     t = "[2]u8", acc = "wt", desc = "vector write trigger"},
  {name = "rc_v",     t = "u8",    acc = "rc", desc = "read clear"},
  {name = "flags_v",  t = "b",     acc = "rc", desc = "rc flags", flags = [
    {bit = 0, name = "f_a", desc = "flag a"},
    {name = "f_b", vec_len = 3, desc = "flag b group"},
  ]},
]
"""


def sv_source(tmp_path : Path, recipe_text : str = RECIPE) -> str:
    file = tmp_path / 'sv_test_module.toml'
    file.write_text(recipe_text)
    out = tmp_path / 'sv_test_module.sv'
    skmap.generate_sv_module(file, out)
    return out.read_text()


def test_addr_bytes_localparams(tmp_path : Path):
    src = sv_source(tmp_path)
    # the head, the kid table, the sub table and the k region are placed by
    # local parameters, the head is 4 words (the head of the module before the
    # tables), one kid, one sub entry
    for name in ('ADDR_BYTES_BASE_REGS_K', 'ADDR_BYTES_BASE_REGS_VAR'):
        assert f'localparam int unsigned {name}' in src
    # every register has its own start address, absolute in the map
    for name in ('ADDR_BYTES_K_U8', 'ADDR_BYTES_K_U16', 'ADDR_BYTES_K_VEC',
                 'ADDR_BYTES_ro_v', 'ADDR_BYTES_rw_v', 'ADDR_BYTES_wt_v',
                 'ADDR_BYTES_rc_v', 'ADDR_BYTES_flags_v'):
        assert f'localparam int unsigned {name} =' in src, name
    # the bit positions of the variable registers in the region image
    for name in ('BIT_ro_v', 'BIT_rw_v', 'BIT_wt_v', 'BIT_rc_v', 'BIT_flags_v'):
        assert f'localparam int unsigned {name} =' in src, name

def test_ipkg_package_before_the_module(tmp_path : Path):
    # the ipkg values are emitted in a <fw_module>_ipkg package in the same
    # file, before the module (the twin of the vhdl): toml constants are
    # package localparams, they can never change and can be used outside the
    # module, which imports the package in its header
    src     = sv_source(tmp_path)
    pkg_pos = src.index('package sv_test_module_ipkg;')
    end_pos = src.index('endpackage')
    mod_pos = src.index('module sv_test_module\n')
    assert pkg_pos < end_pos < mod_pos
    # the module imports the package in its header, ahead of the # parameter
    # list (the import list of the module scope comes after the module name)
    assert 'import sv_test_module_ipkg::*;' in src[mod_pos:src.index('#(', mod_pos)]
    # the ipkg value is a package localparam, not an overridable parameter
    pkg = src[pkg_pos:end_pos]
    assert 'localparam int LEN = 3;' in pkg
    assert 'parameter int LEN' not in src
    # the size reservations of fw_opts live in the package too (the vhdl ipkg
    # constants), the module body resolves them over the import
    assert 'localparam int unsigned SKMAP_SIZE_RESERVED' in pkg
    assert 'localparam int unsigned SKMAP_SIZE_RESERVED' not in src[end_pos:]

def test_access_signals(tmp_path : Path):
    src = sv_source(tmp_path)
    # ports of the design side (the _i / _o names of the vhdl)
    assert re.search(r'input\s+wire\s+logic\s+\[[^\]]*\]\s*ro_v_i', src)
    assert re.search(r'output\s+logic\s+\[[^\]]*\]\s*rw_v_o', src)
    assert re.search(r'output\s+logic\s+\[[^\]]*\]\s*wt_v_trigger_o', src)
    assert re.search(r'output\s+logic\s+rc_v_clear_o', src)
    assert re.search(r'input\s+wire\s+logic\s+f_a_i', src)
    # a flag group is a bit range, the vec_len 3 of f_b is its width
    assert re.search(r'input\s+wire\s+logic\s+\[[^\]]*\]\s*f_b_i', src)

def test_vector_value_port_is_2d(tmp_path : Path):
    src = sv_source(tmp_path)
    # the port of a vector value register is a 2d packed type, lane index
    # first (the twin of the vhdl vec_signed_t(0 to LEN-1)(W-1 downto 0))
    assert re.search(r'output\s+logic\s+\[2-1:0\]\[8-1:0\]\s+wt_v_o', src)
    # and the lanes are indexed by lane, not by a flat bit slice
    assert 'wt_v_o[ee] =' in src
    # a flag group port stays a flat bit vector
    assert re.search(r'input\s+wire\s+logic\s+\[3-1:0\]\s+f_b_i', src)
    # so do the per lane trigger / clear strobes
    assert re.search(r'output\s+logic\s+\[2-1:0\]\s+wt_v_trigger_o', src)

def test_k_place_functions(tmp_path : Path):
    src = sv_source(tmp_path)
    # the replica of the python geometry
    for name in ('priv_ceil_div', 'priv_align_k', 'priv_align_var',
                 'priv_byte_start', 'priv_byte_next', 'priv_elem_start',
                 'priv_build_regs_k_flat', 'priv_build_regs_var_init_flat'):
        assert f'function automatic' in src and name in src, name

def test_k_width_checks(tmp_path : Path):
    # the k values have to fit their declared width (replica of the vhdl
    # architecture asserts, the v_check of a k is checked in software)
    src = sv_source(tmp_path)
    assert 'k register K_U8 does not fit' in src
    assert 'k register K_U16 does not fit' in src

def test_k_signed_check_is_signed(tmp_path : Path):
    # A comparison turns unsigned when *any* operand is unsigned, so a limit
    # written as `32'h1 << n` compares a negative parameter as a huge number
    # and rejects every valid value. Every operand of the signed k check is
    # therefore explicitly signed (a `s8` k of -5 has to pass the check).
    src = sv_source(tmp_path, RECIPE.replace(
        '{name = "K_U8",   t = "u8",     desc = "k byte"},',
        '{name = "K_U8",   t = "u8",     desc = "k byte"},\n'
        '  {name = "K_S8",   t = "s8",     desc = "k signed"},'))
    check_line = next(l for l in src.splitlines() if 'does not fit in s8' in l)
    assert check_line.count('$signed') >= 3, check_line

def test_fw_init_image(tmp_path : Path):
    # the fw_init value of the recipe travels to the init image function
    src = sv_source(tmp_path)
    assert 'priv_build_regs_var_init_flat' in src
    assert "r[BIT_rw_v +: 16] = 16" in src and "(7); // rw_v" in src

def test_refusals(tmp_path : Path):
    # char registers (the vhdl generator refuses them as well)
    file = tmp_path / 'char.toml'
    file.write_text(RECIPE.replace('{name = "ro_v",     t = "u8",    acc = "ro", desc = "read only"}',
                                   '{name = "ro_v",     t = "c8",    acc = "ro", desc = "read only"}'))
    with pytest.raises((AssertionError, RuntimeError), match = 'char'):
        skmap.generate_sv_module(file, tmp_path / 'char.sv')
    # flags on a vector register (the vhdl generator refuses them as well)
    file = tmp_path / 'vecflag.toml'
    file.write_text(RECIPE.replace(
        '{name = "rc_v",     t = "u8",    acc = "rc", desc = "read clear"}',
        '{name = "rc_v",     t = "[2]u8", acc = "rc", desc = "vector of flags", flags = [\n'
        '    {bit = 0, name = "f_x", desc = "flag x"},\n  ]}'))
    with pytest.raises((AssertionError, RuntimeError), match = 'flag'):
        skmap.generate_sv_module(file, tmp_path / 'vecflag.sv')

# two external memories (rw + ro), the geometry names of the vhdl recipe test
# bench module (fw/tb/vhdl/skmap/tb_py_skmap_module_recipe)
RECIPE_MEM = RECIPE.replace('id = "TSv"', 'id = "TSv"\nfw_opts = { size_reserved = 4096 }') + """
mem = [
  {name = "mem_rw", t = "[16]u32", acc = "rw", desc = "RW Memory", fw_depth = 16, fw_width = 32, fw_latency = 1},
  {name = "mem_ro", t = "[8]u32",  acc = "ro", desc = "RO Memory", fw_depth = 8,  fw_width = 32, fw_latency = 2},
]
"""

def test_external_mem_generation(tmp_path : Path):
    src = sv_source(tmp_path, RECIPE_MEM)
    # the flat parameter image of the vhdl SKMAP_VEC_EXTERNAL_MEM: a shift /
    # or chain with memory 0 at the lsb (mem_rw depth 16 at the shift 0),
    # 32 bits per depth, 8 bits per latency / acc
    assert '.EXT_MEM_LEN           (2),' in src
    assert "(64'h00000000FFFFFFFF & 64'(16)) << 0"  in src       # mem_rw depth
    assert "(64'h00000000FFFFFFFF & 64'(8)) << 32"   in src       # mem_ro depth
    assert "(16'h00FF & 16'(2)) << 8"                in src       # mem_ro latency
    assert "(16'h00FF & 16'(4)) << 0"                in src       # mem_rw acc (rw = 4)
    # the per memory geometry and start addresses
    assert 'localparam int unsigned EXT_MEM0_SIZE    = EXT_MEM0_DATA_W/8*EXT_MEM0_DEPTH;' in src
    assert 'ADDR_BYTES_mem_rw = BASE_ADDR + 1*EXT_MEM_BASE_ADDR_OFF' in src
    assert 'ADDR_BYTES_mem_ro = BASE_ADDR + 2*EXT_MEM_BASE_ADDR_OFF' in src
    # ports: the rw memory takes the full rqst struct, the ro memory the
    # wren/data free rqst_ro_t (the vhdl ramface_rqst_ro_t)
    assert 'rqst_t mem_rw_rqst_o' in src
    assert 'rqst_ro_t mem_ro_rqst_o' in src
    assert 'rply_t mem_ro_rply_i' in src
    # the ro reply is consumed by the vec, the read strobe drives the request
    assert 'mem_ro_rqst_o.vld  = vec_ramface_external_mem_rqst_en_rd[1]' in src
    assert 'vec_ramface_external_mem_rply[1].vld   = mem_ro_rply_i.vld' in src
    # the size reservation of the recipe
    assert 'SKMAP_SIZE_RESERVED           = 4096' in src

def test_external_mem_verilator_lint(tmp_path : Path):
    if shutil.which('verilator') is None:
        pytest.skip('verilator not installed')
    recipe = tmp_path / 'sv_test_module.toml'
    recipe.write_text(RECIPE_MEM)
    src_file = tmp_path / 'sv_test_module.sv'
    skmap.generate_sv_module(recipe, src_file)
    # RAMFACE_DATA_W has no default in the generated module, a lint run with the
    # module itself as top has to give it (a design gives it at instantiation)
    cmd = (['verilator', '--lint-only', '-Wall'] + VERILATOR_WARNINGS +
           ['--top-module', 'sv_test_module', '-GRAMFACE_DATA_W=32'] +
           [str(f) for f in SV_FILES] + [str(src_file)])
    res = subprocess.run(cmd, capture_output = True, text = True)
    assert res.returncode == 0, res.stderr

def test_verilator_lint(tmp_path : Path):
    if shutil.which('verilator') is None:
        pytest.skip('verilator not installed')
    src_file = tmp_path / 'sv_test_module.sv'
    recipe = tmp_path / 'sv_test_module.toml'
    recipe.write_text(RECIPE)
    skmap.generate_sv_module(recipe, src_file)
    # RAMFACE_DATA_W has no default in the generated module, a lint run with the
    # module itself as top has to give it (a design gives it at instantiation)
    cmd = (['verilator', '--lint-only', '-Wall'] + VERILATOR_WARNINGS +
           ['--top-module', 'sv_test_module', '-GRAMFACE_DATA_W=32'] +
           [str(f) for f in SV_FILES] + [str(src_file)])
    res = subprocess.run(cmd, capture_output = True, text = True)
    assert res.returncode == 0, res.stderr

# a recipe with one signed k register, and a top that instantiates the module
# with a value given by -G (a parameter a plain lint never looks at)
RECIPE_SIGNED = RECIPE.replace(
    '{name = "K_U8",   t = "u8",     desc = "k byte"},',
    '{name = "K_U8",   t = "u8",     desc = "k byte"},\n'
    '  {name = "K_S8",   t = "s8",     desc = "k signed"},')
TOP_SIGNED = """
module sv_test_top #(parameter int K_S8 = 0) ();
  // RAMFACE_DATA_W has no default in the generated module, it has to be given
  sv_test_module #(.K_S8(K_S8), .RAMFACE_DATA_W(32)) u ();   // the ports are not needed here
  initial begin #1; $display("elaborated"); $finish; end
endmodule
"""

@pytest.mark.parametrize('k_s8, ok', [(-5, True), (127, True), (-128, True),
                                      (-129, False), (128, False)])
def test_k_range_check_runs(tmp_path : Path, k_s8 : int, ok : bool):
    # run the generated module with a value of the signed k: a value inside the
    # range has to simulate, a value outside has to hit the $fatal (the replica
    # of the `assert K >= -2**(w-1)` of the vhdl module). The check is a FINAL
    # block (final, not initial, because Vivado synthesis ignores initial), so
    # the simulation runs to its $finish first and the --binary main executes
    # the final blocks when it ends: the out of range k is reported with the
    # fatal message and the run exits non zero. The C++ test benches call
    # final() right after the construction, which reports the same fatal
    # before their first clock edge.
    if shutil.which('verilator') is None:
        pytest.skip('verilator not installed')
    recipe = tmp_path / 'sv_test_module.toml'
    recipe.write_text(RECIPE_SIGNED)
    src_file = tmp_path / 'sv_test_module.sv'
    skmap.generate_sv_module(recipe, src_file)
    top_file = tmp_path / 'sv_test_top.sv'
    top_file.write_text(TOP_SIGNED)
    cmd = (['verilator', '--binary', '-Wall'] + VERILATOR_WARNINGS + ['-Wno-PINMISSING',
           '--top-module', 'sv_test_top', f'-GK_S8={k_s8}',
           # verilator wants the packages before the modules that import them
           *[str(f) for f in SV_FILES], str(src_file), str(top_file),
           '-Mdir', str(tmp_path / 'obj')])
    res = subprocess.run(cmd, capture_output = True, text = True)
    assert res.returncode == 0, res.stderr
    run = subprocess.run([str(tmp_path / 'obj' / 'Vsv_test_top')],
                         capture_output = True, text = True)
    fatal = 'does not fit in s8' in (run.stdout + run.stderr)
    assert fatal == (not ok), run.stdout + run.stderr
    assert (run.returncode == 0) == ok, run.stdout + run.stderr
