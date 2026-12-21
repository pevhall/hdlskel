"""System verilog code generator: from a skmap recipe to a system verilog
skmap module.

The generated module is the system verilog twin of the VHDL module emitted by
`code_generator_vhdl.py`. It instantiates `sksv_skmap_module.sv` (the system verilog
replica of the VHDL `skhd_skmap_module`, fw/lib/sv/skmap) and implements the access
behaviour of the variable registers (`ro` / `rw` / `wt` / `rc`, flag groups)
around it, exactly like the VHDL generator instantiates `skhd_skmap_module` and
calls the `skmap_map_acc_*` procedures.

Geometry is computed inside the module (like the VHDL does with its generic
map): the byte placement of a register depends on the SKMAP_BYTE_ALIGN,
RAMFACE_DATA_W and SKMAP_KIDS_LEN parameters, so the module contains a replica
of the `skhd_skmap_map_acc_pkg` byte placement functions (`priv_byte_start` /
`priv_byte_next` / `priv_elem_start`, ...) and derives every byte position
from them. The start address of every register of the map (head, k, var and
every single register) is exposed as a localparam named `ADDR_BYTES_*`, so the
addresses are readable constants and not only an implicit property of the
placement logic. `ADDR_BYTES_BASE_REGS_K` / `ADDR_BYTES_BASE_REGS_VAR` are the
region bases the software computes from the module head, `ADDR_BYTES_<reg>`
are the start addresses of the individual registers.

Scope (same as sksv_skmap_module.sv, §9 of agent.md): external memories (`mem`
recipes) are mapped like the VHDL does, one sksv_ramface_map_local per memory inside
sksv_skmap_module, with the equal data width restriction of the VHDL width adapters
(all the memories must have the data width of the bus). The rest of the
register map is supported with these mapping rules:

  * VHDL generics / ports carrying typed vectors (integer_vector, vec_slv_t,
    ...) map to flat packed parameters / ports: a vector register `NAME` of
    `n` lanes of `w` bits is one `logic [n*w-1:0] NAME`, lane `i` occupies
    `NAME[i*w +: w]`.
  * The VHDL `_i` / `_o` port suffixes are kept, the wt trigger stays
    `NAME_trigger_o` and the rc clear `NAME_clear_o`.
  * The bus is the ramface interface of `sksv_ramface_pkg` (the system verilog name
    of ramface, en -> vld, fail -> error).
  * Types are flat vectors (`logic [w-1:0]`); the uint / sint / bits / flag /
    char distinction of the recipe lives in the software drivers, not in the
    generated hardware. Signed parameters use a sv `int`.

`char` registers are refused (the VHDL generator refuses them too).
"""

from pathlib import Path
from typing import Optional, Union

from .basic_types import Acc, ValueKind, SKMAP_VER_STR
from .code_generator_parse_recipe import (
    parse_recipe_file, Recipe, RecipeK, RecipeVar, RecipeFlag, FwInitMode,
    RecipeDerived, derived_is_hdl_constant,
)
from .code_generator_parse_resolvable import (
    ResolvableT, ResolvableFunctionOperation, ResolvableFunctionBuiltIn,
    BultiInOperation, resolvable_to_int,
)

SKMAP_ID_BYTES = 8

def _unsupported(what : str) -> RuntimeError:
    return RuntimeError(f'the skmap system verilog generator does not support {what}')

def port_name(name : str, direction : str) -> str:
    """`NAME` -> `NAME_i` / `NAME_o` (the convention of the VHDL generator, so
    a design can swap a vhdl and a system verilog module at the same ports)."""
    ext = "_i" if direction == 'in' else "_o"
    bad = "_o" if direction == 'in' else "_i"
    assert not name.endswith(bad), f'port {name} already has the opposite direction suffix'
    return name if name.endswith(ext) else name + ext

def op_to_sv_source(op : BultiInOperation) -> str:
    return {
        BultiInOperation.add  : "+",
        BultiInOperation.sub  : "-",
        BultiInOperation.mult : "*",
        BultiInOperation.div  : "/",
        BultiInOperation.power: "**",
        BultiInOperation.mod  : "%",
        }[op]

def to_sv_source(node : ResolvableT) -> str:
    """Render a ResolvableT tree as a system verilog expression. Recipe ipkg
    names resolve to the localparams of the generated fw_module_ipkg package
    (emitted before the module, imported by it), k names to the generated
    parameter of the same name, the recipe built-ins to the sksv_ramface_pkg
    equivalents."""
    if isinstance(node, bool):
        return str(int(node))
    if isinstance(node, int):
        return str(node)
    if isinstance(node, ResolvableFunctionOperation):
        return f'({to_sv_source(node.lhs)} {op_to_sv_source(node.op)} {to_sv_source(node.rhs)})'
    if isinstance(node, ResolvableFunctionBuiltIn):
        args = [to_sv_source(p) for p in node.params]
        match node.func.name:
            case 'clog2': return f'$clog2({args[0]})'
            case 'cdiv' : return f'sksv_basic_pkg::ceil_div({args[0]}, {args[1]})'
            case 'max'  : return f'sksv_basic_pkg::max({args[0]}, {args[1]})'
            case 'min'  : return f'sksv_basic_pkg::min({args[0]}, {args[1]})'
            case _:
                raise _unsupported(f'the ${node.func.name} built-in (float built-ins have no meaning in the firmware map geometry)')
        assert False
    if isinstance(node, RecipeDerived):
        assert derived_is_hdl_constant(node), \
            f'the derived constant {node.name} does not have an integer value, it can only be used on the software side (a float value has no meaning in the firmware)'
        return node.name
    if hasattr(node, 'name'):   # RecipeK / RecipeIpkg leaf
        return node.name
    raise TypeError(f'Cannot render {node!r} {type(node)=} to system verilog source')

def _static_int(v : ResolvableT) -> Optional[int]:
    """The integer value of a resolvable that only uses recipe constants (ipkg
    values), None when it involves a k register (a value only the integrator
    knows)."""
    try:
        value = resolvable_to_int(v)
        if isinstance(value, float):
            return None
        return int(value)
    except Exception:
        return None

def id_image(id_str : str) -> str:
    """The 64 bit skmap id image: the string in little endian byte order, the
    first character at the least significant byte (the replica of
    sksv_skmap_pkg.to_skmap_id, the same image the vhdl head carries)."""
    b = id_str.encode()
    assert len(b) <= SKMAP_ID_BYTES
    return "64'h" + '%016X' % int.from_bytes(b.ljust(SKMAP_ID_BYTES, b'\0'), 'little')

# the sksv_skmap_pkg acc encoding (priv_acc_to_int of the vhdl sksv_skmap_pkg)
ACC_INT = {Acc.na: 0, Acc.k: 1, Acc.ro: 2, Acc.rc: 3, Acc.rw: 4, Acc.wt: 5}

def _max_expr(exprs : list[str]) -> str:
    """`[a, b, c]` -> `((a) > (b) ? (a) : ((b) > (c) ? (b) : (c)))` (system
    verilog has no max over a list of expressions)."""
    assert len(exprs) > 0
    e = f'({exprs[0]})'
    for x in exprs[1:]:
        e = f'({e} > ({x}) ? {e} : ({x}))'
    return e

# ----------------------------------------------------------------------------
# recipe -> emission data
# ----------------------------------------------------------------------------

class SvReg:
    """One register of the recipe (k or var) prepared for emission.

    The geometry (byte positions) is *not* computed here, the generated module
    computes it (it depends on the SKMAP_BYTE_ALIGN / RAMFACE_DATA_W /
    SKMAP_KIDS_LEN parameters); this class carries the rendered system
    verilog width expressions, port names and the names of the geometry
    localparams the module derives.
    """
    def __init__(self, reg : Union[RecipeK, RecipeVar], is_k : bool):
        self.reg  = reg
        self.name = reg.name
        self.is_k = is_k
        self.desc = reg.desc
        t = reg.t
        self.kind     = t.kind
        self.is_vec   = t.is_vec
        self.w_sv     = str(t.width)  if isinstance(t.width,  int) else to_sv_source(t.width)
        self.len_sv   = '1'           if not t.is_vec else (str(t.vec_len) if isinstance(t.vec_len, int) else to_sv_source(t.vec_len))
        self.w_static   : Optional[int] = t.width  if isinstance(t.width,  int) else _static_int(t.width)
        self.len_static : Optional[int] = 1        if not t.is_vec else (t.vec_len if isinstance(t.vec_len, int) else _static_int(t.vec_len))

        assert t.kind != ValueKind.char, _unsupported(
            f'the char register {self.name} (the vhdl generator does not support it either)')

        self.flags : Optional[list[RecipeFlag]] = reg.flags
        self.acc   : Optional[Acc] = None if is_k else reg.acc

        if self.flags is not None:
            assert not self.is_vec, _unsupported(
                f'a vector of flags ({self.name}), the vhdl generator does not support it either')

        # geometry localparam names (see the emitted chain)
        prefix = 'K' if is_k else 'VAR'
        self.bi_prev : str = ''
        self.bi_next : str = ''
        self.start   : str = f'PRIV_{prefix}_START_{self.name}'
        self.emit_idx = 0

    @property
    def bit_name(self) -> str:
        """Name of the localparam with the register's start bit in the 32 bit
        variable register image (only meaningful for a var register)."""
        return f'BIT_{self.name}'

    def lane_bit_expr(self, lane : str) -> str:
        """Start bit of lane `lane` (an sv expression: a constant or the genvar
        of an emitted generate loop) inside the variable register image."""
        if not self.is_vec and lane == '0':
            return self.bit_name
        if not self.is_vec:
            return self.bit_name
        return (f'priv_elem_start({self.start}, {self.w_sv}, {lane}, '
                f'priv_align_var({self.w_sv}))*BYTE_BITS - PRIV_VAR_BI_0*BYTE_BITS')

    def lane_byte_expr(self, lane : str) -> str:
        """Start byte of lane `lane`, relative to the variable region base
        (the index of the byte write strobes in regs_var_wr_wren_flat)."""
        if not self.is_vec:
            return f'({self.start} - PRIV_VAR_BI_0)'
        return (f'priv_elem_start({self.start}, {self.w_sv}, {lane}, '
                f'priv_align_var({self.w_sv})) - PRIV_VAR_BI_0')

class SvFlag:
    def __init__(self, flag : RecipeFlag, direction : str):
        self.name   = flag.name
        self.ass    = flag.ass
        self.desc   = flag.desc
        self.bit_sv = to_sv_source(flag.bit)
        if flag.vec_len is None:
            self.len_sv = '1'
        else:
            self.len_sv = to_sv_source(flag.vec_len)
        self.port = port_name(self.name, direction)

class SvMem:
    """One external memory of the recipe prepared for emission (the replica of
    one skmap_external_mem_t record of the vhdl SKMAP_VEC_EXTERNAL_MEM)."""
    def __init__(self, mem):
        self.name = mem.name
        self.acc  = mem.acc
        self.desc = mem.desc
        self.depth_sv   = to_sv_source(mem.fw_depth)
        self.width_sv   = to_sv_source(mem.fw_width)
        self.latency_sv = to_sv_source(mem.fw_latency)
        self.acc_int    = ACC_INT[mem.acc]
        self.is_ro      = mem.acc in (Acc.ro, Acc.k)
        # address bits of the memory (clamped to 1: system verilog ranges
        # cannot be empty, the same clamp sksv_skmap_module applies)
        self.addr_w_sv = (f'(({self.depth_sv}) <= 1 ? 1 : '
                          f'$clog2({self.depth_sv}))')

class SvK(SvReg):
    def __init__(self, k : RecipeK):
        super().__init__(k, is_k=True)
        assert k.v_convert_wr is None and k.v_convert_rd is None, \
            f'v_convert is not supported on constant registers ({k.name})'
        self.flags_sv : Optional[list[SvFlag]] = None
        if self.flags is not None:
            # the vhdl generator makes the k flags `boolean` generics, the
            # system verilog twin makes them one bit parameters
            self.flags_sv = [SvFlag(f, 'in') for f in self.flags]

class SvVar(SvReg):
    def __init__(self, var : RecipeVar):
        super().__init__(var, is_k=False)
        self.fw_init = var.fw_init
        assert self.acc in (Acc.ro, Acc.rw, Acc.wt, Acc.rc), _unsupported(
            f'the acc {self.acc} of {self.name}')
        # direction of the value port: a register software can write shows its
        # value to the design (out), the design feeds the others (in)
        self.direction : str = 'out' if self.acc.sw_writable else 'in'
        self.flags_sv : Optional[list[SvFlag]] = None
        if self.flags is not None:
            self.flags_sv = [SvFlag(f, self.direction) for f in self.flags]
        if self.fw_init.mode in (FwInitMode.k, FwInitMode.k_int):
            assert self.flags is None, _unsupported(
                f'fw_init = "{self.fw_init.mode.name}" on the flag register {self.name}')
        if self.fw_init.mode.uses_recipe_value and self.is_vec:
            raise RuntimeError(
                f'{self.name}: fw_init = {self.fw_init.value} can not be used with a vector, '
                f'use fw_init = "k" or fw_init = "k_int" (every lane needs its own value)')
        self.init_name : Optional[str] = None
        if self.fw_init.mode in (FwInitMode.k, FwInitMode.k_int):
            self.init_name = self.name.upper() + "_INIT"

# ----------------------------------------------------------------------------
# emission
# ----------------------------------------------------------------------------

class SvFile:
    def __init__(self, f):
        self.f = f
    def w(self, s : str = ''):
        self.f.write(s + '\n')

def _value_width_expr(reg : SvReg) -> str:
    """Width expression of the flat value port / parameter of a register."""
    if reg.is_vec:
        return f'{reg.w_sv}*{reg.len_sv}'
    return reg.w_sv

def _value_is_scalar_logic(reg : SvReg) -> bool:
    return (not reg.is_vec) and reg.w_static == 1

def _k_param_decl(kk : SvK) -> str:
    if kk.flags_sv is not None:
        # the flags of a k register are one bit parameters, the k value is
        # their assembly (the vhdl generator makes `boolean` generics)
        decls = []
        for fl in kk.flags_sv:
            if fl.len_sv == '1':
                decls.append(f'  // {fl.desc}\n  parameter bit {fl.name} = 1\'b0')
            else:
                decls.append(f'  // {fl.desc}\n  parameter logic [{fl.len_sv}-1:0] {fl.name} = \'0')
        return ',\n'.join(decls)
    if kk.kind == ValueKind.sint and not kk.is_vec:
        return f'  //! {kk.desc}\n  parameter int {kk.name} = 0'
    if kk.kind == ValueKind.uint and not kk.is_vec:
        return f'  //! {kk.desc}\n  parameter int unsigned {kk.name} = 0'
    w = _value_width_expr(kk)
    if _value_is_scalar_logic(kk):
        return f"  //! {kk.desc}\n  parameter logic {kk.name} = 1'b0"
    return f"  //! {kk.desc}\n  parameter logic [{w}-1:0] {kk.name} = '0"

def _var_init_param_decl(vv : SvVar) -> str:
    assert vv.init_name is not None
    if vv.fw_init.mode == FwInitMode.k_int and not vv.is_vec:
        return f'  //! {vv.name} init value\n  parameter int {vv.init_name} = 0'
    w = _value_width_expr(vv)
    return f"  //! {vv.name} init value\n  parameter logic [{w}-1:0] {vv.init_name} = '0"

def generate_sv_module(recipe_file : Path, sv_file : Path):
    recipe : Recipe = parse_recipe_file(recipe_file)

    if len(recipe.var) == 0:
        raise RuntimeError(
            f'{recipe.name}: the system verilog generator needs at least one variable '
            f'register (REGS_VAR_LEN = 0 would make the sksv_skmap_module variable bank ports '
            f'zero length)')

    ks   : list[SvK]   = [SvK(k) for k in recipe.k]
    vars : list[SvVar] = [SvVar(v) for v in recipe.var]
    mems : list[SvMem] = [SvMem(m) for m in recipe.mem]

    with open(sv_file, 'w') as sv_f:
        f = SvFile(sv_f)

        # ------------------------------------------------------------------
        # the ipkg values of the recipe (the twin of the vhdl {name}_ipkg
        # package constants): they are emitted as localparams of the
        # {name}_ipkg package written below, ahead of the module. String
        # values are the vhdl char / string constants used by the software
        # side only, they have no meaning in the firmware geometry, they are
        # emitted as sv strings for completeness of the package.
        # ------------------------------------------------------------------
        ipkg_decls : list[str] = []
        for iv in recipe.ipkg:
            head = ('  // ' + iv.desc + '\n') if iv.desc is not None else ''
            if isinstance(iv.value, str):
                ipkg_decls.append(f'{head}  localparam string {iv.name} = "{iv.value}";')
                continue
            v = str(iv.value) if isinstance(iv.value, int) else to_sv_source(iv.value)
            # a vhdl integer is signed, keep the sign for expressions like
            # {-1*INT_2} (to_sv_source adds the parentheses)
            ipkg_decls.append(f'{head}  localparam int {iv.name} = {v};')
        ipkg_src = '\n'.join(ipkg_decls) if len(ipkg_decls) > 0 \
                   else '  // (the recipe has no ipkg values)'

        def _reserved_expr(v) -> str:
            return str(v) if isinstance(v, int) else f'sksv_skmap_pkg::{v}'

        f.w(f'''////////////////////////////////////////////////////////////////////////////////
// NOTE: this file is autogenerated:
//    * From {Path(recipe_file).resolve()}
//    * Using HDLSkel SkMap {SKMAP_VER_STR}
//    * For {recipe.name} {recipe.id} v{recipe.version}
//    * Checksum {recipe.checksum_str()}
////////////////////////////////////////////////////////////////////////////////
//
// System verilog skmap module (the twin of the vhdl module the skmap vhdl
// generator emits): the read only map image (head ++ kids ++ sub ++ k) lives
// in the k bank of the sksv_skmap_module instance, the variable registers are
// answered by this module through the regs_var_* ports of the sksv_skmap_module with
// the access behaviour of the recipe (ro / rw / wt / rc, flag groups).
//
// The start address of every register is a localparam (ADDR_BYTES_*),
// computed by the geometry functions below: a replica of the vhdl
// skhd_skmap_map_acc_pkg byte placement and of the layout rules the python / c++
// drivers apply, so the addresses of the generated drivers are exactly these.
//
// The ipkg values of the recipe are emitted as a {recipe.fw_module}_ipkg
// package ahead of the module (the twin of the vhdl {recipe.fw_module}_ipkg):
// toml constants can never change, so they are package localparams, not
// overridable parameters, and any file of the project can import them.

`default_nettype none

// The ipkg package of the recipe (the twin of the vhdl {recipe.fw_module}_ipkg):
// the ipkg constants of the toml and the size reservations of fw_opts are
// package localparams: they can never change (they are not overridable
// parameters) and they can be used outside the module (a test bench computes
// its widths with them). The module below imports the package, so its
// parameters, ports and body resolve the names exactly as before.
package {recipe.fw_module}_ipkg;
{ipkg_src}

  // size reservations (recipe fw_opts, replica of the vhdl ipkg constants)
  localparam int unsigned SKMAP_SIZE_RESERVED           = {_reserved_expr(recipe.fw_opts.size_reserved)};
  localparam int unsigned SKMAP_SIZE_RESERVED_BASE_REGS = {_reserved_expr(recipe.fw_opts.size_reserved_base_regs)};

endpackage

// Like the packages of the library, this module keeps its imports at module
// scope (IEEE 1800-2017 §26.3, the header list before the #): they reach the
// ports and parameters above and do not leak into the compilation unit.
// hdldepends orders the files of a project over these imports, so a file which
// uses the symbols of sksv_basic_pkg / sksv_ramface_pkg / sksv_skmap_pkg /
// {recipe.fw_module}_ipkg names them here.

module {recipe.fw_module}
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;
  import sksv_skmap_pkg::*;
  import {recipe.fw_module}_ipkg::*; #(''')

        # ------------------------------------------------------------------
        # parameters
        # ------------------------------------------------------------------
        params : list[str] = []
        # replica of skhd_skmap_module_ipkg.get_RAMFACE_LATENCY: the maximum reply
        # latency over the regs bank and the map_local of every memory, plus
        # the reply combine latency of the workers (the worker count is a
        # generation time constant, the latencies are expressions)
        lat_exprs : list[str] = ['sksv_ramface_pkg::RAMFACE_REGS_LATENCY']
        lat_exprs += [f'({mv.latency_sv} + sksv_ramface_pkg::RAMFACE_RQST_LOCAL_DECODE_LATENCY)' for mv in mems]
        params.append(f'''  // skmap geometry and ramface bus (the vhdl generics of the generated module)
  parameter int unsigned BASE_ADDR              = 0,
  parameter int unsigned SKMAP_KIDS_LEN         = 0,
  // the kid base addresses, one integer per kid (replica of the vhdl
  // integer_vector generic, min size 1: sv arrays cannot be empty)
  parameter int          SKMAP_KIDS[max(1,SKMAP_KIDS_LEN)] = '{{default:0}},
  parameter int unsigned SKMAP_BYTE_ALIGN       = 1,
  parameter int unsigned RAMFACE_ADDR_W          = 16,
  // no default for the data width, the user of the module gives the width of
  // the ramface this module hangs on (Ramface::DATA_W has no default either)
  parameter int unsigned RAMFACE_DATA_W,
  parameter int unsigned RAMFACE_WREN_W          = RAMFACE_DATA_W/8,
  // replica of skhd_skmap_module_ipkg.get_RAMFACE_LATENCY: the regs latency and the
  // external memory latencies, plus the reply combine latency
  parameter int unsigned RAMFACE_LATENCY         =
      {_max_expr(lat_exprs)}
      + sksv_ramface_pkg::ramface_rply_combine_get_latency({2+len(mems)})''')
        # the ipkg values of the recipe are not parameters: they are the
        # localparams of the {name}_ipkg package above, imported by the module
        # (the twin of the vhdl), so the type / init expressions of the
        # registers resolve them through the package import
        for kk in ks:
            params.append(_k_param_decl(kk))
        # the derived constants of the recipe are not parameters: they are
        # localparams in the module body (below), a firmware instance can not
        # override their values
        for vv in vars:
            if vv.init_name is not None:
                params.append(_var_init_param_decl(vv))
        f.w(',\n'.join(params))

        f.w(''') (
  input  wire logic clk_i,

  input  wire logic ramface_ce_i,
  input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_i,
  output Ramface #(RAMFACE_DATA_W)::rply_t ramface_rply_o,''')

        # ------------------------------------------------------------------
        # variable register ports
        # ------------------------------------------------------------------
        port_lines : list[tuple[str, str]] = []
        for vv in vars:
            # vivado 2021.1 wants the net kind of an input spelled out (input
            # wire logic ...), an output keeps the default variable kind
            dir_str = 'input  wire' if vv.direction == 'in' else 'output'
            if vv.flags_sv is not None:
                for fl in vv.flags_sv:
                    fl_dir = 'input  wire' if fl.port.endswith('_i') else 'output'
                    if fl.len_sv == '1':
                        port_lines.append((f'{fl_dir} logic {fl.port}', fl.desc))
                    else:
                        port_lines.append((f'{fl_dir} logic [{fl.len_sv}-1:0] {fl.port}', fl.desc))
                continue
            if vv.acc == Acc.wt:
                trig_w = '' if not vv.is_vec else f'[{vv.len_sv}-1:0] '
                port_lines.append((f'output logic {trig_w}{vv.name}_trigger_o', f'write trigger of {vv.name}'))
            if vv.acc == Acc.rc:
                clr_w = '' if not vv.is_vec else f'[{vv.len_sv}-1:0] '
                port_lines.append((f'output logic {clr_w}{vv.name}_clear_o', f'read strobe (clears {vv.name})'))
            if _value_is_scalar_logic(vv):
                port_lines.append((f'{dir_str} logic {port_name(vv.name, vv.direction)}', vv.desc))
            elif vv.is_vec:
                # the 2d packed form of the vhdl vec_signed_t(0 to LEN-1)(W-1
                # downto 0): lane index first, contiguous layout identical to
                # the flat [LEN*W-1:0] (lane 0 at the lsb)
                port_lines.append((f'{dir_str} logic [{vv.len_sv}-1:0][{vv.w_sv}-1:0] {port_name(vv.name, vv.direction)}', vv.desc))
            else:
                port_lines.append((f'{dir_str} logic [{_value_width_expr(vv)}-1:0] {port_name(vv.name, vv.direction)}', vv.desc))

        # ------------------------------------------------------------------
        # external memory ports (the vhdl `{name}_rqst_o` / `{name}_rply_i`
        # struct ports of the generated module, the ro memories with the wren
        # / data free rqst_ro_t of the vhdl ramface_rqst_ro_t)
        # ------------------------------------------------------------------
        for mv in mems:
            rqst_typ = (f'Ramface #({mv.width_sv}, {mv.addr_w_sv}, {mv.width_sv}/8)::'
                        + ('rqst_ro_t' if mv.is_ro else 'rqst_t'))
            port_lines.append((f'output {rqst_typ} {mv.name}_rqst_o', f'{mv.name} request ({mv.desc})'))
            port_lines.append((f'input  wire Ramface #({mv.width_sv})::rply_t {mv.name}_rply_i', f'{mv.name} reply'))

        for ii, (code, desc) in enumerate(port_lines):
            last = ii == len(port_lines)-1
            f.w(f'  {code}{"" if last else ","} //! {desc}')

        f.w(');')
        # the derived constants are internal localparams of the module, not
        # parameters: a firmware instance can not override their values (the
        # section is written only when the recipe has derived constants)
        if any(derived_is_hdl_constant(dv) for dv in recipe.derived):
            f.w('''
  // -------------------------------------------------------------------------
  // derived constants of the recipe: values computed from the ipkg constants
  // and the k parameters above. They are localparams, not parameters: a
  // firmware instance can not override them (the port list above may still
  // use them, elaboration resolves the module declarations first). A derived
  // constant with a float value is software side only, it has no meaning in
  // the firmware (see derived_is_hdl_constant), it is not emitted
  // -------------------------------------------------------------------------''')
        for dv in recipe.derived:
            if not derived_is_hdl_constant(dv):
                continue
            if dv.desc != '':
                f.w(f'  // {dv.desc}')
            f.w(f'  localparam int {dv.name} = {to_sv_source(dv.value)};')

        f.w(f'''
  // -------------------------------------------------------------------------
  // skmap head (fixed by the recipe)
  // -------------------------------------------------------------------------
  localparam logic [sksv_skmap_pkg::SKMAP_ID_W-1:0] SKMAP_ID       = {id_image(recipe.id)};
  localparam int unsigned                      SKMAP_VERSION  = {recipe.version};
  localparam int unsigned                      SKMAP_CHECKSUM = 32'h{int(recipe.checksum_str(), 16):08X};

  // -------------------------------------------------------------------------
  // map geometry functions (replica of the vhdl skhd_skmap_map_acc_pkg byte
  // placement: every element starts at a byte aligned to
  // maximum(promote_to_sw_w(width)/8, BYTE_ALIGN), occupies ceil(width/8)
  // bytes and is followed by its alignment: the rules the python / c++
  // drivers apply, so the layout is identical)
  // -------------------------------------------------------------------------
  localparam int unsigned REGS_DATA_W = 32;
  localparam int unsigned BYTE_BITS   = 8; // byte positions * BYTE_BITS = bit positions

  function automatic int unsigned priv_ceil_div(input int unsigned num, input int unsigned div);
    return (num + div - 1) / div;
  endfunction

  function automatic int unsigned priv_ceil_multiple(input int unsigned num, input int unsigned multiple);
    return priv_ceil_div(num, multiple) * multiple;
  endfunction

  // replica of basic.py promote_to_sw_w(w)/8: at least one byte, promoted to
  // the next power of two
  function automatic int unsigned priv_promote_bytes(input int unsigned w);
    int unsigned p;
    p = 8;
    while (p < w) p = p*2;
    return p/8;
  endfunction

  // k registers are placed with skmap_map_acc_byte_inc BYTE_ALIGN => 1
  function automatic int unsigned priv_align_k(input int unsigned w);
    return priv_promote_bytes(w);
  endfunction

  // variable registers use the SKMAP_BYTE_ALIGN parameter as minimum alignment
  function automatic int unsigned priv_align_var(input int unsigned w);
    int unsigned a;
    a = priv_promote_bytes(w);
    return (a > SKMAP_BYTE_ALIGN) ? a : SKMAP_BYTE_ALIGN;
  endfunction

  function automatic int unsigned priv_byte_start(input int unsigned byte_idx, input int unsigned align);
    return priv_ceil_multiple(byte_idx, align);
  endfunction

  // byte index after a register (every lane aligned, placed, re-aligned: the
  // replica of skmap_map_acc_byte_inc with VEC_LEN)
  function automatic int unsigned priv_byte_next(
    input int unsigned byte_idx, input int unsigned w,
    input int unsigned vec_len, input int unsigned align
  );
    int unsigned idx;
    idx = byte_idx;
    for (int unsigned ii = 0; ii < vec_len; ii++) begin
      idx = priv_ceil_multiple(idx, align);
      idx = idx + priv_ceil_div(w, 8);
      idx = priv_ceil_multiple(idx, align);
    end
    return idx;
  endfunction

  // byte position of lane `lane` of a vector register starting at `reg_start`
  function automatic int unsigned priv_elem_start(
    input int unsigned reg_start, input int unsigned w,
    input int unsigned lane,    input int unsigned align
  );
    int unsigned pos;
    pos = reg_start;
    for (int unsigned ii = 0; ii < lane; ii++) begin
      pos = priv_byte_next(pos, w, 1, align);
    end
    return priv_ceil_multiple(pos, align);
  endfunction
''')

        # (the size reservations of the recipe, the vhdl ipkg constants
        # SKMAP_SIZE_RESERVED / SKMAP_SIZE_RESERVED_BASE_REGS, are localparams
        # of the ipkg package above: the instance map below resolves them
        # through the package import)

        # ------------------------------------------------------------------
        # k byte chain
        # ------------------------------------------------------------------
        f.w('''  // -------------------------------------------------------------------------
  // byte chain of the constant registers (relative to the start of the k
  // image, which is placed after head ++ kids ++ sub)
  // -------------------------------------------------------------------------
  localparam int unsigned PRIV_K_BI_0 = 0;''')
        for ii, kk in enumerate(ks):
            kk.emit_idx = ii
            kk.bi_prev  = f'PRIV_K_BI_{ii}'
            kk.bi_next  = f'PRIV_K_BI_{ii+1}'
            f.w(f'  localparam int unsigned {kk.start} = priv_byte_start({kk.bi_prev}, priv_align_k({kk.w_sv})); // {kk.name}')
            f.w(f'  localparam int unsigned {kk.bi_next} = priv_byte_next({kk.bi_prev}, {kk.w_sv}, {kk.len_sv}, priv_align_k({kk.w_sv})); // after {kk.name}')
        f.w(f'''  localparam int unsigned REGS_K_LEN = priv_ceil_div(PRIV_K_BI_{len(ks)}, REGS_DATA_W/8);''')

        # k flag value assembly (the flags are parameters, the k value is
        # their bit image, like the get_<name> function of the vhdl generator)
        for kk in ks:
            if kk.flags_sv is None:
                continue
            f.w(f'''
  function automatic logic [{kk.w_sv}-1:0] priv_build_flags_{kk.name}();
    logic [{kk.w_sv}-1:0] r;
    r = '0;''')
            for fl in kk.flags_sv:
                f.w(f'    r[{fl.bit_sv} +: {fl.len_sv}] = {fl.name};')
            f.w(f'''    return r;
  endfunction''')

        # k flat image
        f.w('''
  // the k image the sksv_skmap_module reports after head ++ kids ++ sub (replica of
  // get_REGS_K_INT: every value placed at its chain position)
  localparam int unsigned K_IMG_W = (REGS_K_LEN == 0) ? 32 : REGS_K_LEN*REGS_DATA_W;

  function automatic logic [K_IMG_W-1:0] priv_build_regs_k_flat();
    logic [K_IMG_W-1:0] r;
    r = '0;''')
        for kk in ks:
            if kk.flags_sv is not None:
                f.w(f'    // {kk.name}: assembled from its flag parameters')
                f.w(f'    r[{kk.start}*BYTE_BITS +: {kk.w_sv}] = priv_build_flags_{kk.name}();')
            elif not kk.is_vec:
                f.w(f"    r[{kk.start}*BYTE_BITS +: {kk.w_sv}] = {kk.w_sv}'({kk.name}); // {kk.name}")
            else:
                f.w(f'    // {kk.name}: every lane at its own aligned position')
                f.w(f'    for (int unsigned ee = 0; ee < {kk.len_sv}; ee++) begin')
                f.w(f"      r[priv_elem_start({kk.start}, {kk.w_sv}, ee, priv_align_k({kk.w_sv}))*BYTE_BITS +: {kk.w_sv}] = {kk.name}[ee*{kk.w_sv} +: {kk.w_sv}];")
                f.w(f'    end')
        f.w('''    return r;
  endfunction
  localparam logic [K_IMG_W-1:0] REGS_K_FLAT = priv_build_regs_k_flat();
''')

        # ------------------------------------------------------------------
        # sub / region geometry
        # ------------------------------------------------------------------
        f.w(f'''  // -------------------------------------------------------------------------
  // skmap sub and region geometry (replica of the sksv_skmap_module.sv localparams,
  // which is the replica of skhd_skmap_module_ipkg.head_and_k_len)
  // -------------------------------------------------------------------------
  localparam int unsigned SKMAP_SUB_NO_PAD_LEN  = sksv_skmap_pkg::skmap_sub_byte_align_len(SKMAP_BYTE_ALIGN)
                                                 + sksv_skmap_pkg::SKMAP_SUB_EXTERNAL_MEM_LEN*{len(mems)};
  localparam int unsigned SKMAP_SUBHEAD_PAD_LEN = sksv_ramface_pkg::ramface_get_ram_pad(
      sksv_skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN + REGS_K_LEN + SKMAP_SUB_NO_PAD_LEN,
      REGS_DATA_W, RAMFACE_DATA_W);
  localparam int unsigned SKMAP_SUB_LEN         = SKMAP_SUB_NO_PAD_LEN + SKMAP_SUBHEAD_PAD_LEN;
  localparam int unsigned RAMFACE_K_SKMAP_LEN   = sksv_skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN
                                                  + SKMAP_SUB_LEN + REGS_K_LEN;
  localparam int unsigned HEAD_AND_K_LEN        = sksv_ramface_pkg::ramface_get_local_depth(
      RAMFACE_K_SKMAP_LEN, REGS_DATA_W, RAMFACE_DATA_W);
''')

        # ------------------------------------------------------------------
        # external memory geometry (replica of the skhd_skmap_module
        # EXTERNAL_MEM_BASE_ADDR_OFF / EXTERNAL_MEM_BASE_ADDRS and of the
        # skmap_get_external_mem_max_* helpers)
        # ------------------------------------------------------------------
        if len(mems) > 0:
            f.w(f'''  // -------------------------------------------------------------------------
  // external memories ({len(mems)} of them, the replica of the vhdl
  // SKMAP_VEC_EXTERNAL_MEM generic)
  // -------------------------------------------------------------------------''')
            for ii, mv in enumerate(mems):
                f.w(f'''  // {mv.name}: {mv.desc}
  localparam int unsigned EXT_MEM{ii}_DEPTH   = {mv.depth_sv};
  localparam int unsigned EXT_MEM{ii}_DATA_W  = {mv.width_sv};
  localparam int unsigned EXT_MEM{ii}_ADDR_W  = {mv.addr_w_sv};
  localparam int unsigned EXT_MEM{ii}_LATENCY = {mv.latency_sv};
  localparam int unsigned EXT_MEM{ii}_SIZE    = EXT_MEM{ii}_DATA_W/8*EXT_MEM{ii}_DEPTH;''')
            f.w(f'''  localparam int unsigned EXT_MEM_LEN          = {len(mems)};
  localparam int unsigned EXT_MEM_MAX_SIZE     = {_max_expr([f'EXT_MEM{ii}_SIZE' for ii in range(len(mems))])};
  localparam int unsigned EXT_MEM_DATA_W_MAX   = {_max_expr([f'EXT_MEM{ii}_DATA_W' for ii in range(len(mems))])};
  localparam int unsigned EXT_MEM_ADDR_W_MAX   = {_max_expr([f'EXT_MEM{ii}_ADDR_W' for ii in range(len(mems))])};
  localparam int unsigned EXT_MEM_WREN_W_MAX   = EXT_MEM_DATA_W_MAX/8;
  // base address offset of the memory regions (skhd_skmap_module_ipkg
  // priv_EXTERNAL_MEM_BASE_ADDR_OFF), memory ii boots at
  // BASE_ADDR + (ii+1)*EXT_MEM_BASE_ADDR_OFF
  localparam int unsigned EXT_MEM_BASE_ADDR_OFF = sksv_skmap_pkg::skmap_ext_mem_base_addr_off(
      EXT_MEM_MAX_SIZE, SKMAP_SIZE_RESERVED_BASE_REGS);''')
        else:
            # the empty vec ports of the sksv_skmap_module instance need the types of
            # the dummy element (the defaults of the sksv_skmap_module parameters)
            f.w('''  // no external memory: the one element dummy of the empty vec ports of the
  // sksv_skmap_module (the zero length vhdl vec)
  localparam int unsigned EXT_MEM_LEN        = 0;
  localparam int unsigned EXT_MEM_DATA_W_MAX = RAMFACE_DATA_W;
  localparam int unsigned EXT_MEM_ADDR_W_MAX = 1;
  localparam int unsigned EXT_MEM_WREN_W_MAX = RAMFACE_DATA_W/8;''')


        # ------------------------------------------------------------------
        # var byte chain
        # ------------------------------------------------------------------
        f.w('''  // -------------------------------------------------------------------------
  // byte chain of the variable registers (byte offsets from BASE_ADDR, the
  // chain starts at the end of the read only k bank)
  // -------------------------------------------------------------------------
  localparam int unsigned PRIV_VAR_BI_0 = HEAD_AND_K_LEN*sksv_skmap_pkg::SKMAP_WORD_BYTES;''')
        for ii, vv in enumerate(vars):
            vv.emit_idx = ii
            vv.bi_prev  = f'PRIV_VAR_BI_{ii}'
            vv.bi_next  = f'PRIV_VAR_BI_{ii+1}'
            f.w(f'  localparam int unsigned {vv.start} = priv_byte_start({vv.bi_prev}, priv_align_var({vv.w_sv})); // {vv.name}')
            f.w(f'  localparam int unsigned {vv.bi_next} = priv_byte_next({vv.bi_prev}, {vv.w_sv}, {vv.len_sv}, priv_align_var({vv.w_sv})); // after {vv.name}')
        f.w(f'''  localparam int unsigned PRIV_VAR_BYTES = PRIV_VAR_BI_{len(vars)} - PRIV_VAR_BI_0;
  localparam int unsigned REGS_VAR_LEN   = priv_ceil_div(PRIV_VAR_BYTES, REGS_DATA_W/8);
''')

        # ------------------------------------------------------------------
        # THE REGISTER START ADDRESSES (localparams, the map as documentation)
        # ------------------------------------------------------------------
        f.w('''  // -------------------------------------------------------------------------
  // start address (bytes, absolute addresses of the design: what the python /
  // c++ drivers compute from the module head) of every region and of every
  // register of the map
  // -------------------------------------------------------------------------
  localparam int unsigned ADDR_BYTES_BASE_REGS_HEAD = BASE_ADDR;
  localparam int unsigned ADDR_BYTES_BASE_REGS_K    = BASE_ADDR
      + (sksv_skmap_pkg::SKMAP_HEAD_LEN + SKMAP_KIDS_LEN + SKMAP_SUB_LEN)*sksv_skmap_pkg::SKMAP_WORD_BYTES;
  localparam int unsigned ADDR_BYTES_BASE_REGS_VAR  = BASE_ADDR
      + HEAD_AND_K_LEN*sksv_skmap_pkg::SKMAP_WORD_BYTES;''')
        for kk in ks:
            f.w(f'  localparam int unsigned ADDR_BYTES_{kk.name} = ADDR_BYTES_BASE_REGS_K + {kk.start};')
        for vv in vars:
            f.w(f'  localparam int unsigned ADDR_BYTES_{vv.name} = ADDR_BYTES_BASE_REGS_VAR + ({vv.start} - PRIV_VAR_BI_0);')
        for ii, mv in enumerate(mems):
            f.w(f'  localparam int unsigned ADDR_BYTES_{mv.name} = BASE_ADDR + {ii+1}*EXT_MEM_BASE_ADDR_OFF;')
        f.w(f'''  localparam int unsigned ADDR_BYTES_END = ADDR_BYTES_BASE_REGS_VAR + REGS_VAR_LEN*sksv_skmap_pkg::SKMAP_WORD_BYTES;

  // start bit of every variable register inside the 32 bit register image
  // exchanged with the sksv_skmap_module''')
        for vv in vars:
            f.w(f'  localparam int unsigned {vv.bit_name} = ({vv.start} - PRIV_VAR_BI_0)*BYTE_BITS;')
        f.w('')

        # ------------------------------------------------------------------
        # var init image
        # ------------------------------------------------------------------
        uses_init = any(vv.fw_init.mode != FwInitMode.zero for vv in vars)
        if uses_init:
            f.w('''  // -------------------------------------------------------------------------
  // init values of the variable registers (replica of get_REGS_VAR_WR_INIT of
  // the vhdl generator: the values travel to the regs_rw bank of the
  // sksv_skmap_module, which re-presents them on regs_var_wr_data)
  // -------------------------------------------------------------------------
  function automatic logic [REGS_VAR_LEN*REGS_DATA_W-1:0] priv_build_regs_var_init_flat();
    logic [REGS_VAR_LEN*REGS_DATA_W-1:0] r;
    r = '0;''')
            for vv in vars:
                if vv.fw_init.mode == FwInitMode.zero:
                    continue
                if vv.flags_sv is not None:
                    raise _unsupported(f'fw_init on the flag register {vv.name}')
                match vv.fw_init.mode:
                    case FwInitMode.use_value:
                        value = str(vv.fw_init.value)
                        f.w(f"    r[{vv.bit_name} +: {vv.w_sv}] = {vv.w_sv}'({value}); // {vv.name}: fw_init value of the recipe")
                    case FwInitMode.resolvable:
                        value = to_sv_source(vv.fw_init.value)
                        f.w(f"    r[{vv.bit_name} +: {vv.w_sv}] = {vv.w_sv}'({value}); // {vv.name}: fw_init equation of the recipe")
                    case FwInitMode.k:
                        # the whole register value placed contiguously (the
                        # skmap_map_acc_k std_ulogic_vector path of the vhdl)
                        f.w(f"    r[{vv.bit_name} +: {_value_width_expr(vv)}] = {_value_width_expr(vv)}'({vv.init_name}); // {vv.name}: fw_init = \"k\" generic")
                    case FwInitMode.k_int:
                        if vv.is_vec:
                            f.w(f'    // {vv.name}: fw_init = "k_int" generic, lane by lane')
                            f.w(f'    for (int unsigned ee = 0; ee < {vv.len_sv}; ee++) begin')
                            f.w(f'      r[{vv.lane_bit_expr("ee")} +: {vv.w_sv}] = {vv.init_name}[ee*{vv.w_sv} +: {vv.w_sv}];')
                            f.w(f'    end')
                        else:
                            f.w(f"    r[{vv.bit_name} +: {vv.w_sv}] = {vv.w_sv}'({vv.init_name}); // {vv.name}: fw_init = \"k_int\" generic")
                    case _:
                        assert False, f'{vv.name} {vv.fw_init.mode}'
            f.w('''    return r;
  endfunction
  localparam logic [REGS_VAR_LEN*REGS_DATA_W-1:0] REGS_VAR_WR_INIT_FLAT = priv_build_regs_var_init_flat();
''')

        # ------------------------------------------------------------------
        # k value range checks (replica of the vhdl architecture asserts)
        # ------------------------------------------------------------------
        checks : list[str] = []
        for kk in ks:
            if kk.flags_sv is not None or kk.is_vec:
                continue
            if kk.kind == ValueKind.uint and kk.w_static is not None and kk.w_static < 32:
                checks.append(f'if ({kk.name} >= (32\'h1 << {kk.w_sv})) $fatal(1, "{recipe.fw_module}: k register {kk.name} does not fit in u{kk.w_static}");')
            if kk.kind == ValueKind.sint and kk.w_static is not None and kk.w_static < 32:
                # every operand of the comparison is made signed: a single
                # unsigned operand (the 32'h1 of the limit) would turn the
                # whole comparison unsigned and a negative parameter would
                # compare as a huge number, rejecting every valid value
                checks.append(f'if (($signed({kk.name}) > (($signed(32\'h1) << ({kk.w_sv}-1)) - 1)) || ($signed({kk.name}) < -($signed(32\'h1) << ({kk.w_sv}-1)))) $fatal(1, "{recipe.fw_module}: k register {kk.name} does not fit in s{kk.w_static}");')
        if len(checks) > 0:
            # a FINAL block, not an initial one: Vivado synthesis ignores
            # initial, so these k range checks (the replica of the vhdl
            # architecture asserts) only survive into synthesis as final.
            # The simulation runs it when it calls final(): the C++ tb_main
            # calls final() right after the construction, so a recipe value
            # that does not fit its k register still stops before the first
            # clock edge. Not an `assert final`: verilator 5.020 drops a
            # final assertion silently unless --assert is given.
            f.w('  final begin')
            for c in checks:
                f.w(f'    {c}')
            f.w('  end\n')

        # ------------------------------------------------------------------
        # the sksv_skmap_module instance
        # ------------------------------------------------------------------
        f.w('''  // -------------------------------------------------------------------------
  // the skmap register map: read only bank (head ++ kids ++ sub ++ k) and the
  // read/write bank of the REGS_VAR_LEN variable registers
  // -------------------------------------------------------------------------
  localparam int unsigned REGS_WREN_W = REGS_DATA_W*RAMFACE_WREN_W/RAMFACE_DATA_W;
  localparam int unsigned VAR_IMG_W   = REGS_VAR_LEN*REGS_DATA_W;

  // the variable register bank as flat packed vectors (the convention of the
  // system verilog library: flat packed arrays on every signal that is not
  // mapped in a memory component). regs_var_wr_data_flat is the value stored
  // in the regs_rw bank (init values included), regs_var_wr_wren_flat carries
  // the write strobe of every byte of the region (one cycle wide, the
  // equivalent of the regs_var_wr_wren vector the vhdl skmap_map_acc
  // procedures receive)
  logic [VAR_IMG_W-1:0] regs_var_wr_data_flat;
  logic [REGS_VAR_LEN*REGS_WREN_W-1:0] regs_var_wr_wren_flat;
  logic [VAR_IMG_W-1:0] regs_var_rd_data_flat;

  // the external memory face of the sksv_skmap_module (the vhdl
  // vec_ramface_external_mem signals): an array of ramface structs is the
  // system verilog image of the vhdl vec_ramface_rqst_t / vec_ramface_rply_t,
  // these vectors are mapped in memory components so they keep the unpacked
  // array form (the flat packed convention applies to the signals that are
  // not mapped in a memory)
  localparam int unsigned EXT_MEM_VEC_LEN = (EXT_MEM_LEN > 0 ? EXT_MEM_LEN : 1);
  Ramface #(EXT_MEM_DATA_W_MAX, EXT_MEM_ADDR_W_MAX, EXT_MEM_WREN_W_MAX)::rqst_t vec_ramface_external_mem_rqst [0:EXT_MEM_VEC_LEN-1];
  logic [EXT_MEM_VEC_LEN-1:0] vec_ramface_external_mem_rqst_en_rd;
  logic [EXT_MEM_VEC_LEN-1:0] vec_ramface_external_mem_rqst_en_wr;
  Ramface #(EXT_MEM_DATA_W_MAX)::rply_t vec_ramface_external_mem_rply [0:EXT_MEM_VEC_LEN-1];
''')
        if len(mems) == 0:
            # the dummy memory never replies (the per memory reply mapping the
            # generator emits for the mem entries covers the other case)
            f.w('  assign vec_ramface_external_mem_rply[0] = \'0;')
        f.w('''
  sksv_skmap_module #(
    .SKMAP_VERSION         (SKMAP_VERSION),
    .SKMAP_CHECKSUM        (SKMAP_CHECKSUM),
    .SKMAP_ID              (SKMAP_ID),
    .SKMAP_KIDS_LEN        (SKMAP_KIDS_LEN),
    .SKMAP_KIDS            (SKMAP_KIDS),
    .REGS_K_LEN            (REGS_K_LEN),
    .REGS_K_FLAT           (REGS_K_FLAT),
    .SKMAP_BYTE_ALIGN      (SKMAP_BYTE_ALIGN),
''')
        # external memory parameters (the flat image of the vhdl
        # SKMAP_VEC_EXTERNAL_MEM record vector, field ii at bit ii*width: the
        # concatenation lists the last memory first, its field at the lsb)
        if len(mems) > 0:
            # the flat images are shift / or chains of the per memory fields
            # (memory 0 at the lsb, 32 bits per depth / data_w, 8 bits per
            # latency / acc), the fields can be parameter expressions so every
            # field is widened and masked (a concatenation of casts would do
            # the same, verilator 5.020 flags the casts inside concatenations)
            def _emit(name : str, w : int, values : list[str]):
                # the shift keeps the width of its left operand, so every term
                # is widened to the full flat (len(values)*w bits, the width
                # of the parameter of sksv_skmap_module)
                n = w*len(values)
                mask = '0'*(n//4 - w//4) + 'F'*(w//4)
                terms = [f"(({n}\'h{mask} & {n}\'({x})) << {w*ii})" for ii, x in enumerate(values)]
                f.w(f"    .{name:<21} ({' | '.join(terms)}),")
            f.w(f'    .EXT_MEM_LEN           ({len(mems)}),')
            _emit('EXT_MEM_DEPTH_FLAT',   32, [mv.depth_sv   for mv in mems])
            _emit('EXT_MEM_DATA_W_FLAT',  32, [mv.width_sv   for mv in mems])
            _emit('EXT_MEM_LATENCY_FLAT',  8, [mv.latency_sv for mv in mems])
            _emit('EXT_MEM_ACC_FLAT',      8, [mv.acc_int    for mv in mems])
        else:
            f.w('    .EXT_MEM_LEN           (0),')
        f.w('''    .SKMAP_SIZE_RESERVED (SKMAP_SIZE_RESERVED),
    .SKMAP_SIZE_RESERVED_BASE_REGS (SKMAP_SIZE_RESERVED_BASE_REGS),
    .REGS_VAR_LEN          (REGS_VAR_LEN),''')
        if uses_init:
            f.w('    .REGS_VAR_WR_INIT_FLAT (REGS_VAR_WR_INIT_FLAT),')
        f.w('''    .BASE_ADDR             (BASE_ADDR),
    .RAMFACE_ADDR_W         (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W         (RAMFACE_DATA_W),
    .RAMFACE_WREN_W         (RAMFACE_WREN_W),
    .RAMFACE_LATENCY        (RAMFACE_LATENCY)
  ) i_sksv_skmap_module (
    .clk_i              (clk_i),
    .ramface_ce_i        (ramface_ce_i),
    .ramface_rqst_i      (ramface_rqst_i),
    .ramface_rply_o      (ramface_rply_o),
    .vec_ramface_external_mem_rqst_o     (vec_ramface_external_mem_rqst),
    .vec_ramface_external_mem_rqst_en_rd_o (vec_ramface_external_mem_rqst_en_rd),
    .vec_ramface_external_mem_rqst_en_wr_o (vec_ramface_external_mem_rqst_en_wr),
    .vec_ramface_external_mem_rply_i     (vec_ramface_external_mem_rply),
    .regs_var_wr_wren_o (regs_var_wr_wren_flat),
    .regs_var_wr_data_o (regs_var_wr_data_flat),
    .regs_var_rd_data_i (regs_var_rd_data_flat)
  );
''')

        # ------------------------------------------------------------------
        # external memory port mapping (replica of the vhdl resize of the max
        # width vec to the width of every memory, and of the en/ wren / data
        # selection that depends on the memory acc)
        # ------------------------------------------------------------------
        for ii, mv in enumerate(mems):
            f.w(f'''  // ---- {mv.name} ----''')
            if mv.is_ro:
                # replica of the vhdl: a ro memory only sees the read strobe
                f.w(f'''  assign {mv.name}_rqst_o.vld  = vec_ramface_external_mem_rqst_en_rd[{ii}];''')
            else:
                f.w(f'''  assign {mv.name}_rqst_o.vld  = vec_ramface_external_mem_rqst[{ii}].vld;
  assign {mv.name}_rqst_o.wren = ({mv.width_sv}/8)'(vec_ramface_external_mem_rqst[{ii}].wren);
  assign {mv.name}_rqst_o.data = {mv.width_sv}'(vec_ramface_external_mem_rqst[{ii}].data);''')
            f.w(f'''  assign {mv.name}_rqst_o.addr = {mv.addr_w_sv}'(vec_ramface_external_mem_rqst[{ii}].addr);
  assign vec_ramface_external_mem_rply[{ii}].vld   = {mv.name}_rply_i.vld;
  assign vec_ramface_external_mem_rply[{ii}].error = {mv.name}_rply_i.error;
  assign vec_ramface_external_mem_rply[{ii}].data  = EXT_MEM_DATA_W_MAX'({mv.name}_rply_i.data);
''')

        # ------------------------------------------------------------------
        # per register access behaviour
        # ------------------------------------------------------------------
        for vv in vars:
            _emit_var_logic(f, vv)

        # the read image: every register drives its own full width vector
        # (all bits driven, unpaced bits zero), the region image is their
        # or reduction
        f.w('  // the read image of the whole variable region (the or reduction')
        f.w('  // of the per register contributions, see above)')
        f.w('  assign regs_var_rd_data_flat = ' + ' |'.join(f'{vv.name}_rd_flat' for vv in vars) + ';')

        f.w('''endmodule

`default_nettype wire
''')

def _emit_var_logic(f : SvFile, vv : SvVar):
    w   = vv.w_sv
    bit = vv.bit_name

    f.w(f'''  // -------------------------------------------------------------------------
  // {vv.name}: {vv.acc.name}, {vv.reg.t}''')
    if vv.desc:
        f.w(f'  //   {vv.desc}')
    f.w('  // -------------------------------------------------------------------------')

    # the flat source driving the read image of the register
    blob_src : Optional[str] = None
    blob_wire = f'{vv.name}_blob'

    if vv.flags_sv is None and vv.acc in (Acc.ro, Acc.rc):
        # the design feeds the value image (replica of the vhdl: the name
        # signal is connected to the input port and mapped to the image)
        blob_src = port_name(vv.name, 'in')
    if vv.flags_sv is not None:
        if vv.acc == Acc.rc:
            # replica of skmap_map_acc_rc_flags: a set flag writes a one into
            # its bit, a byte strobe clears it, both on the clock edge (the
            # registered latch inside the map process of the vhdl module)
            f.w(f'''  logic [{w}-1:0] {vv.name}_flags_set;
  logic [{w}-1:0] {vv.name}_flags_q;

  always_comb begin
    {vv.name}_flags_set = '0;''')
            for fl in vv.flags_sv:
                f.w(f'    {vv.name}_flags_set[{fl.bit_sv} +: {fl.len_sv}] = {fl.port};')
            f.w(f'''  end

  always_ff @(posedge clk_i) begin
    for (int unsigned bb = 0; bb < {w}; bb++) begin
      if ({vv.name}_flags_set[bb])                                  {vv.name}_flags_q[bb] <= 1'b1;
      else if (regs_var_wr_wren_flat[{vv.lane_byte_expr("0")} + bb/8]) {vv.name}_flags_q[bb] <= 1'b0;
    end
  end''')
            blob_src = f'{vv.name}_flags_q'
        elif vv.acc in (Acc.rw, Acc.wt):
            # a writable flag group shows the stored value on its flag ports,
            # the read image is the write data passthrough (like the vhdl:
            # the name variable is the wr data slice and the flag ports are
            # slices of it)
            blob_src = None
        else:
            # ro flag group: the design feeds the flag bits
            f.w(f'''  logic [{w}-1:0] {blob_wire};
  always_comb begin
    {blob_wire} = '0;''')
            for fl in vv.flags_sv:
                f.w(f'    {blob_wire}[{fl.bit_sv} +: {fl.len_sv}] = {fl.port};')
            f.w(f'  end')
            blob_src = blob_wire

    # ---- read image of the register ----
    # every register drives a full width contribution vector (all its bits
    # driven: its value at its lane positions, zero everywhere else), the
    # region image is the or reduction of the contributions: no bit of
    # regs_var_rd_data_flat stays undriven
    rd_flat = f'{vv.name}_rd_flat'
    f.w(f'  logic [VAR_IMG_W-1:0] {rd_flat};')
    if not vv.is_vec:
        if vv.acc in (Acc.ro, Acc.rc):
            rd_val = blob_src
        elif vv.acc in (Acc.rw, Acc.wt):
            rd_val = f'regs_var_wr_data_flat[{bit} +: {w}]'
        else:
            assert False
        f.w(f"  assign {rd_flat} = VAR_IMG_W'({rd_val}) << {bit};")
    else:
        val_flat = f'{vv.name}_val_flat'
        if vv.acc in (Acc.ro, Acc.rc):
            # pack the lanes of the 2d value port (all bits driven)
            f.w(f'  logic [{vv.w_sv}*{vv.len_sv}-1:0] {val_flat};')
            f.w(f"  for (genvar ee = 0; ee < int'({vv.len_sv}); ee++) begin : gl_{vv.name}_pack")
            f.w(f'    assign {val_flat}[ee*{w} +: {w}] = {blob_src}[ee];')
            f.w('  end')
        f.w(f'  always_comb begin')
        f.w(f"    {rd_flat} = '0;")
        f.w(f'    for (int unsigned ee = 0; ee < {vv.len_sv}; ee++) begin')
        if vv.acc in (Acc.ro, Acc.rc):
            f.w(f'      {rd_flat}[{vv.lane_bit_expr("ee")} +: {w}] = {val_flat}[ee*{w} +: {w}];')
        else:
            f.w(f'      {rd_flat}[{vv.lane_bit_expr("ee")} +: {w}] = regs_var_wr_data_flat[{vv.lane_bit_expr("ee")} +: {w}];')
        f.w('    end')
        f.w('  end')

    # ---- flag group outputs (rw / wt show the stored value) ----
    if vv.flags_sv is not None and vv.acc in (Acc.rw, Acc.wt):
        for fl in vv.flags_sv:
            if fl.len_sv == '1':
                f.w(f'  assign {fl.port} = regs_var_rd_data_flat[{bit} + {fl.bit_sv}];')
            else:
                f.w(f'  assign {fl.port} = regs_var_rd_data_flat[{bit} + {fl.bit_sv} +: {fl.len_sv}];')

    # ---- value port of a writable register ----
    if vv.flags_sv is None and vv.acc in (Acc.rw, Acc.wt):
        if vv.is_vec:
            f.w(f"  for (genvar ee = 0; ee < int'({vv.len_sv}); ee++) begin : gl_{vv.name}_val")
            f.w(f'    assign {port_name(vv.name, "out")}[ee] = regs_var_rd_data_flat[{vv.lane_bit_expr("ee")} +: {w}];')
            f.w('  end')
        else:
            f.w(f'  assign {port_name(vv.name, "out")} = regs_var_rd_data_flat[{bit} +: {w}];')

    # ---- wt trigger: the strobe of the last byte of the register (replica of
    # skmap_map_acc_wt: val_trig_o is the write strobe of byte_idx-1) ----
    if vv.acc == Acc.wt:
        if vv.is_vec:
            f.w(f"  for (genvar ee = 0; ee < int'({vv.len_sv}); ee++) begin : gl_{vv.name}_trig")
            f.w(f'    assign {vv.name}_trigger_o[ee] = regs_var_wr_wren_flat[{vv.lane_byte_expr("ee")} + priv_ceil_div({w}, 8) - 1];')
            f.w('  end')
        else:
            f.w(f'  assign {vv.name}_trigger_o = regs_var_wr_wren_flat[{vv.lane_byte_expr("0")} + priv_ceil_div({w}, 8) - 1];')

    # ---- rc clear: the strobe of the FIRST byte of the register (replica of
    # skmap_map_acc_rc_var: val_clear_o is the strobe at byte_idx) ----
    if vv.acc == Acc.rc and vv.flags_sv is None:
        if vv.is_vec:
            f.w(f"  for (genvar ee = 0; ee < int'({vv.len_sv}); ee++) begin : gl_{vv.name}_clr")
            f.w(f'    assign {vv.name}_clear_o[ee] = regs_var_wr_wren_flat[{vv.lane_byte_expr("ee")}];')
            f.w('  end')
        else:
            f.w(f'  assign {vv.name}_clear_o = regs_var_wr_wren_flat[{vv.lane_byte_expr("0")}];')
    f.w('')
