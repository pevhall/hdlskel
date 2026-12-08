from pathlib import Path
from datetime import datetime
from typing import Literal, Optional, Union
from enum import Enum, auto

from .code_generator_parse_resolvable import ResolvableFunctionOperation, ResolvableT, ResolvableFunctionBuiltIn, BultiInOperation, resolvable_to_int
from .code_generator_parse_recipe import parse_recipe_file, RecipeK, RecipeVar, RecipeReg, ValueTypeT, RecipeIpkg, FwInitMode, RecipeFlag, RecipeDerived, derived_is_hdl_constant, resolvable_collect_derived
from .basic import promote_to_sw_w, ceil_div
from .basic_types import Acc, Ass, ValueKind, ValueType, SKMAP_VER_STR

PortTypes = Literal['all','flat','slv_2d']


def var_name(name : str):
    return name + "_v"

def port_name(name : str, direction : Literal['in', 'out']):
    port_ext_in = "_i"
    port_ext_out = "_o"
    port_ext_bad = port_ext_in  if direction == 'in'  else port_ext_out
    port_ext     = port_ext_out if direction == 'out' else port_ext_in

    assert not name.endswith(port_ext_bad)
    p_name = name
    if not name.endswith(port_ext):
        p_name += port_ext
    return p_name

class ValueKindVhdl(Enum):
    integer   = auto()
    natural   = auto()
    sl        = auto()
    slv       = auto()
    unsigned  = auto()
    signed    = auto()
    character = auto()
    string    = auto()
    boolean   = auto()
    boolean_vector = auto()

    @property
    def is_int(self) -> bool:
        return self in (ValueKindVhdl.integer, ValueKindVhdl.natural)

    @property
    def is_num(self) -> bool:
        return self in (ValueKindVhdl.integer, ValueKindVhdl.natural, ValueKindVhdl.unsigned, ValueKindVhdl.signed)

    @property
    def is_signed(self) -> bool:
        """The value is stored with a sign bit. A `k` register spells that
        `integer` (its value is a VHDL integer), a variable `signed`."""
        return self in (ValueKindVhdl.integer, ValueKindVhdl.signed)

class ValueTypeVhdl:
    # def __init__(self, kind : ValueKindVhdl,      vec_len : Optional[int] = None, elem_w : Optional[int] = None):
    def __init__(self, t : ValueTypeT, is_k : bool, use_basic_port_types : bool = False):
        self.t = t
        self.is_k = is_k
        self.elem_w  = t.width
        self.vec_len = t.vec_len
        self.kind = None
        self.port_elem_w = t.width
        use_kind_basic = False
        if is_k:
            match t.kind:
                case ValueKind.uint: self.kind = ValueKindVhdl.natural
                case ValueKind.sint: self.kind = ValueKindVhdl.integer
                case ValueKind.char:
                    assert self.elem_w == 8
                    if self.vec_len is None:
                        self.kind = ValueKindVhdl.character
                    else:
                        self.kind = ValueKindVhdl.string
                case ValueKind.bits: use_kind_basic = True
                case ValueKind.flag:
                    if self.is_bool:
                        self.kind = ValueKindVhdl.boolean
                    else:
                        self.kind = ValueKindVhdl.boolean_vector
        else:
            match t.kind:
                case ValueKind.uint: self.kind = ValueKindVhdl.unsigned
                case ValueKind.sint: self.kind = ValueKindVhdl.signed
                case ValueKind.char:
                    assert self.elem_w == 8
                    if self.vec_len is None:
                        self.kind = ValueKindVhdl.character
                    else:
                        self.kind = ValueKindVhdl.string
                case ValueKind.bits: use_kind_basic = True
                case ValueKind.flag: use_kind_basic = True

        if use_kind_basic:
            if self.is_bool:
                self.kind = ValueKindVhdl.sl
            else:
                self.kind = ValueKindVhdl.slv
        assert self.kind is not None

        self.port_flattened = False
        if use_basic_port_types:
            match self.kind:
                case ValueKindVhdl.integer:        self.port_flattened = self.t.is_vec
                case ValueKindVhdl.natural:        self.port_flattened = self.t.is_vec
                case ValueKindVhdl.sl:             self.port_flattened = self.t.is_vec
                case ValueKindVhdl.slv:            self.port_flattened = self.t.is_vec
                case ValueKindVhdl.unsigned:       self.port_flattened = True
                case ValueKindVhdl.signed:         self.port_flattened = True
                case ValueKindVhdl.character:      self.port_flattened = True
                case ValueKindVhdl.string:         self.port_flattened = True
                case ValueKindVhdl.boolean:        self.port_flattened = self.t.is_vec
                case ValueKindVhdl.boolean_vector: self.port_flattened = True
                case _: assert(False)

        if(self.port_flattened):
            self.port_kind   = ValueKindVhdl.slv
            if self.vec_len is None:
                self.port_elem_w = self.elem_w
            else:
                self.port_elem_w = ResolvableFunctionOperation(self.elem_w, BultiInOperation.mult, self.vec_len)
            self.port_vec_len = None
        else:
            self.port_kind = self.kind
            self.port_elem_w = self.elem_w
            self.port_vec_len = self.vec_len
        assert self.kind is not None

    @property
    def is_vec(self) -> bool:
        return self.vec_len is not None

    @property
    def is_bool(self) -> bool:
        return self.elem_w == 1 and self.vec_len is None

    def vhdl_type_str(self, is_port=False) -> str:
        if is_port:
            kind     = self.port_kind
            vec_len  = self.port_vec_len
            elem_w   = self.port_elem_w
        else:
            kind     = self.kind
            vec_len  = self.vec_len
            elem_w   = self.elem_w

        elem_rng = f"({to_vhdl_source(elem_w)}-1 downto 0)"
        if vec_len is None:
            match kind:
                case ValueKindVhdl.integer   : return "integer"
                case ValueKindVhdl.natural   : return "natural"
                case ValueKindVhdl.sl        : return "std_ulogic"
                case ValueKindVhdl.slv       : return f"std_ulogic_vector{elem_rng}"
                case ValueKindVhdl.unsigned  : return f"unsigned{elem_rng}"
                case ValueKindVhdl.signed    : return f"signed{elem_rng}"
                case ValueKindVhdl.character : return f"character"
                case ValueKindVhdl.string    : assert False
                case ValueKindVhdl.boolean   : return "boolean"
                case ValueKindVhdl.boolean_vector : assert f"boolean_vector{elem_rng}"
        else:
            vec_rng = f"(0 to {to_vhdl_source(vec_len)}-1)"
            str_rng = f"(1 to {to_vhdl_source(vec_len)})"
            match kind:
                case ValueKindVhdl.integer   : return f"integer_vector{vec_rng}"
                case ValueKindVhdl.natural   : return f"integer_vector{vec_rng}"
                case ValueKindVhdl.sl        : assert False
                case ValueKindVhdl.slv       : return f"vec_slv_t{vec_rng}{elem_rng}"
                case ValueKindVhdl.unsigned  : return f"vec_unsigned_t{vec_rng}{elem_rng}"
                case ValueKindVhdl.signed    : return f"vec_signed_t{vec_rng}{elem_rng}"
                case ValueKindVhdl.character : assert False
                case ValueKindVhdl.string    : return f"string{str_rng}"
                case ValueKindVhdl.boolean   : assert False
                case ValueKindVhdl.boolean_vector : assert False
        assert False

    def map_acc_k_type_conv(self, name : str) -> tuple[str, Optional[bool]]:
        if self.vec_len is None:
            match self.kind:
                case ValueKindVhdl.integer   : return name, True
                case ValueKindVhdl.natural   : return name, False
                case ValueKindVhdl.sl        : return f"to_slv({name})", None
                case ValueKindVhdl.slv       : return name, None
                case ValueKindVhdl.unsigned  : return f"to_slv({name})", None
                case ValueKindVhdl.signed    : return f"to_slv({name})", None
                case ValueKindVhdl.character : assert False
                case ValueKindVhdl.string    : assert False
                case ValueKindVhdl.boolean   : return name, None
                case ValueKindVhdl.boolean_vector : return name, None
                case _: assert False
        else:
            if self.port_flattened:
                elem_w_str = to_vhdl_source(self.elem_w)
                match self.kind:
                    case ValueKindVhdl.integer   : return f"to_vec_slv({name}, {elem_w_str})", None
                    case ValueKindVhdl.natural   : return f"to_vec_slv({name}, {elem_w_str})", None
                    case ValueKindVhdl.sl        : return name, None
                    case ValueKindVhdl.slv       : return f"to_vec_slv({name}, {elem_w_str}))", None
                    case ValueKindVhdl.unsigned  : return f"to_vec_slv({name}, {elem_w_str}))", None
                    case ValueKindVhdl.signed    : return f"to_vec_slv({name}, {elem_w_str}))", None
                    case ValueKindVhdl.character : assert False
                    case ValueKindVhdl.string    : assert False
                    case ValueKindVhdl.boolean   : assert False
                    case ValueKindVhdl.boolean_vector : assert False
                    case _: assert False
            else:
                match self.kind:
                    case ValueKindVhdl.integer   : return name, True
                    case ValueKindVhdl.natural   : return name, False
                    case ValueKindVhdl.sl        : return f"to_slv({name})", None
                    case ValueKindVhdl.slv       : return name, None
                    case ValueKindVhdl.unsigned  : return f"to_vec_slv({name})", None
                    case ValueKindVhdl.signed    : return f"to_vec_slv({name})", None
                    case ValueKindVhdl.character : assert False
                    case ValueKindVhdl.string    : assert False
                    case ValueKindVhdl.boolean   : return name, None
                    case ValueKindVhdl.boolean_vector : return name, None
                    case _: assert False



    def vhdl_type_str_slv_2d(self) -> str:
        elem_rng = f"({to_vhdl_source(self.elem_w)}-1 downto 0)"
        if self.vec_len is not None:
            vec_rng = f"(0 to {to_vhdl_source(self.vec_len)}-1)"
            return f"vec_slv_t{vec_rng}{elem_rng}"
        else:
            return f"std_ulogic_vector{elem_rng}"

class RecipeFlagFw:
    def __init__(self, flag : RecipeFlag, reg : Union['RecipeVarFw','RecipeKFw']):
        self.reg = reg
        self.name    : str     = flag.name
        self.ass               = flag.ass
        self.desc : str        = flag.desc
        self.bit : ResolvableT = flag.bit
        self.bit               = flag.bit
        self.vec_len           = flag.vec_len
        self.flags             = flag.flags
        self.width_resolvable  = flag.width_resolvable

        if reg.is_var:
            self.name_ext = port_name(self.name, self.reg.direction) #type: ignore
        else:
            assert(reg.is_k)
            self.name_ext = None
        if self.is_vec:
            rng = f"({to_vhdl_source(self.vec_len)}-1 downto 0)"
            self.vhdl_t = f'std_ulogic_vector{rng}'
        else:
            self.vhdl_t = f'std_ulogic'

    @property
    def is_vec(self) -> bool:
        return self.vec_len is not None

def vhdl_map_acc_signed_i_str(varv : 'RecipeVarFw') -> str:
    """The `signed_i` of `skmap_map_acc_k`, the procedure that writes the init
    value of a variable into the init vector.

    The value travels as a VHDL `integer`: it is signed and it stops at
    2**31-1. An unsigned value is passed with `signed_i => FALSE`, that tells
    the procedure to write a value whose top bit is set as the negative number
    with the same bits, which is what keeps the value of the whole register
    inside an integer. The procedure can not do that for a value that fills the
    whole register (it refuses a `w_i` bigger than 31 for `signed_i => FALSE`),
    and it does not have to: a 32 bit value written in a recipe is at most
    2**31-1, a bigger one does not even fit in a VHDL integer. So a 32 bit
    unsigned value goes the signed way.
    """
    if varv.t.kind.is_signed:
        return 'TRUE'
    width = varv.t.elem_w
    if isinstance(width, int):
        return 'TRUE' if width == 32 else 'FALSE'
    # the width comes from an equation, vhdl compares it (a static expression)
    return f'({to_vhdl_source(width)} = 32)'


def fw_init_value_vhdl_str(varv : 'RecipeVarFw') -> str:
    """VHDL static expression of the init value of a variable whose value the
    recipe gives itself (:attr:`FwInitMode.uses_recipe_value`), so the firmware
    needs no ``*_INIT`` generic.

    A vector is not supported (every lane would need its own value, an
    aggregate), use ``fw_init = "k"`` / ``"k_int"`` for those.
    """
    fw_init = varv.fw_init
    assert fw_init.mode.uses_recipe_value
    if varv.t.is_vec:
        raise RuntimeError(
            f'{varv.name}: fw_init = {fw_init.value} can not be used with a vector, '
            f'use fw_init = "k" (a generic with the type of the variable) or '
            f'fw_init = "k_int" (an integer_vector generic) instead')
    if fw_init.mode == FwInitMode.use_value:
        assert isinstance(fw_init.value, int)
        value_str = str(fw_init.value)
    else:
        value_str = to_vhdl_source(fw_init.value)
        if not value_str.startswith('('):   # an association needs a single term
            value_str = f'({value_str})'
    _fw_init_check_value_width(varv, fw_init.value)
    return value_str


def _fw_init_check_value_width(varv : 'RecipeVarFw', value_node : ResolvableT):
    """Refuse an init value the firmware can not carry, it would otherwise be
    cut off (the width of the variable) or not even compile (a vhdl integer).

    Checked when both the value and the width are known here (an expression
    that uses a `k` register has a value the firmware gives, that one can only
    be checked in the firmware).
    """
    # the value of the recipe goes to `skmap_map_acc_k`, its parameter is a vhdl
    # integer: signed, and it stops at 2**31-1
    INT_VHDL_MIN, INT_VHDL_MAX = -(1 << 31), (1 << 31) - 1
    width_int = varv.t.elem_w if isinstance(varv.t.elem_w, int) else None
    try:
        value = resolvable_to_int(value_node)
        value_int = int(value)
    except Exception:   # not a value that is known here (a `k` register), the
        return          # firmware is the one that has to check it
    if value != value_int:
        raise RuntimeError(f'{varv.name}: fw_init value {value} is not an integer')
    if not INT_VHDL_MIN <= value_int <= INT_VHDL_MAX:
        raise RuntimeError(
            f'{varv.name}: fw_init value {value_int} does not fit in a vhdl integer '
            f'({INT_VHDL_MIN} .. {INT_VHDL_MAX}), a value of the recipe goes to the '
            f'firmware as an integer - use fw_init = "k", the generic has the type of '
            f'the variable')
    if width_int is None:
        return
    if varv.t.kind.is_signed:
        w_min, w_max = -(1 << (width_int-1)), (1 << (width_int-1)) - 1
    else:
        w_min, w_max = 0, (1 << width_int) - 1
    if not w_min <= value_int <= w_max:
        raise RuntimeError(
            f'{varv.name}: fw_init value {value_int} does not fit in {varv.t.kind.name} '
            f'of width {width_int}, it has to be in {w_min} .. {w_max}')


class RecipeVarFw():
    def __init__(self, var : RecipeVar, use_basic_port_types:bool=False):
        self.name : str = var.name
        self.t    : ValueTypeVhdl = ValueTypeVhdl(var.t, False, use_basic_port_types=use_basic_port_types)
        self.acc  : Acc = var.acc
        self.desc : str = var.desc
        self.ass        = var.ass
        self.fw_init    = var.fw_init
        self.use_basic_port_types = use_basic_port_types

        assert self.t.kind is not None
        assert self.acc != Acc.na
        output = self.acc.sw_writable
        self.direction : Literal['in', 'out'] = "out" if output else "in"
        self.name_ext = var_name(self.name)

        self.flags : Optional[list[RecipeFlagFw]] = None
        if var.flags is not None:
            self.name_ext = var_name(self.name)
            self.uses_var_name = True

            self.flags = []
            for f in var.flags:
                self.flags.append(RecipeFlagFw(f, self) )
        else:
            # An out port is driven from the variable of the map process: the
            # skmap_map_acc_* procedures work on std_ulogic_vector, so every
            # numeric / bool out port needs a variable and a type conversion
            # (a signed / unsigned port can not be passed to them directly).
            if self.direction == 'out' and (self.t.kind.is_int or self.t.kind.is_num or self.t.is_bool):
                self.uses_var_name = True
                self.name_ext = var_name(self.name)
                self.p_name = port_name(self.name, self.direction)
            else:
                self.uses_var_name = False
                self.name_ext = port_name(self.name, self.direction)
                self.p_name = port_name(self.name, self.direction)

        self.init_name  = None
        self.init_t_str = None
        match self.fw_init.mode:
            case FwInitMode.k:
                self.init_name  = k_var_init_name(self.name)
                self.init_t_str = self.t.vhdl_type_str(is_port=True)
            case FwInitMode.k_int:
                self.init_name  = k_var_init_name(self.name)
                self.init_t_str = "integer_vector" if self.t.is_vec else "integer"
            case _:
                pass

    @property
    def is_var(self):
        return True

    @property
    def is_k(self):
        return False

class RecipeKFw:
    def __init__(self, k : RecipeK, use_basic_port_types:bool=False):
        self.name : str                         = k.name
        self.t    : ValueTypeVhdl               = ValueTypeVhdl(k.t, True, use_basic_port_types=use_basic_port_types)
        self.acc  : Acc                         = k.acc
        self.desc : str                         = k.desc
        self.use_basic_port_types = use_basic_port_types
        self.flags : Optional[list[RecipeFlagFw]] = None
        if k.flags is not None:
            self.flags = []
            for f in k.flags:
                self.flags.append(RecipeFlagFw(f, self) )

    @property
    def is_var(self):
        return False

    @property
    def is_k(self):
        return True

def op_to_vhdl_source(op : BultiInOperation) -> str:
    return {
        BultiInOperation.add : "+",
        BultiInOperation.sub : "-",
        BultiInOperation.mult: "*",
        BultiInOperation.div: "/",
        BultiInOperation.power: "**",
        }[op]

def to_vhdl_source(node: ResolvableT) -> str:
    """Render a ResolvableT tree back out as a vhdl source-code expression string."""
    # if isinstance(node, bool):
    #     return str(int(node))
    if isinstance(node, int):
        return str(node)
    # if isinstance(node, str):   # plain-string leaf (e.g. name_to_k[name] = name)
    #     return f'"{node}"'
    if isinstance(node, RecipeIpkg):
        return f'{node.name}'
    if isinstance(node, RecipeK):
        return f'{node.name}'
    if isinstance(node, RecipeDerived):
        assert derived_is_hdl_constant(node), \
            f'the derived constant {node.name} does not have an integer value, it can only be used on the software side (a float value has no meaning in the firmware)'
        return f'{node.name}'
    if isinstance(node, ResolvableFunctionOperation):
        return f'({to_vhdl_source(node.lhs)} {op_to_vhdl_source(node.op)} {to_vhdl_source(node.rhs)})'
    if isinstance(node, ResolvableFunctionBuiltIn):
        args = ', '.join(to_vhdl_source(p) for p in node.params)
        return f'skmap_recipe_{node.func.name}({args})'
    if hasattr(node, 'name'):  # RecipeK / RecipeIpkg leaf
        return node.name #type:ignore
    raise TypeError(f'Cannot render {node!r} {type(node)=} to vhdl source')


def k_var_init_name(kvar_name : str) -> str:
    return kvar_name.upper()+"_INIT"

def to_static_int(node : ResolvableT) -> Optional[int]:
    """Value of a resolvable expression at recipe parse time (numbers and
    `ipkg` values), None when it needs a build generic (it references a `k`
    register, its value is only known when the module is instantiated)."""
    try:
        return resolvable_to_int(node)
    except Exception:
        return None

def port_name_trig(port_name : str) -> str:
    return port_name[:-2]+"_trigger_o"

def var_name_trig(port_name : str) -> str:
    return port_name[:-2]+"_trigger_v"

def port_name_clear(port_name : str) -> str:
    return port_name[:-2]+"_clear_o"


def optional_resize( s : str, width : Union[None, int, str]) -> str:
    if width == None:
        return s
    return f"resize( {s}, {width} )";

def optional_add_func_str( s : str, fstr : Optional[str]) -> str:
    if fstr == None:
        return s
    return f"{fstr}({s})"


def ipkg_type_to_vhdl_str(t : ValueTypeT, port_types:PortTypes='all') -> str:
    elem_rng = f"({to_vhdl_source(t.elem_w)}-1 downto 0)"
    if port_types == 'flat':
        if t.is_vec:
            vec_flat_rng = f'({to_vhdl_source(t.vec_len)}*{to_vhdl_source(t.elem_w)}-1 downto 0)'
            return f'std_ulogic_vector{vec_flat_rng}'
        else:
            match t.kind:
                case ValueKind.uint: return "natural"
                case ValueKind.sint: return "integer"
                case ValueKind.char: return "std_ulogic_vector(7 downto 0)"
                case ValueKind.bits: return f"std_ulogic_vector{elem_rng}"
                case ValueKind.flag: return f"std_ulogic_vector{elem_rng}"
            assert False
    else:
        assert port_types == 'all'
        if t.is_vec:
            vec_rng = f"(0 to {to_vhdl_source(t.vec_len)}-1)"
            str_rng = f"(1 to {to_vhdl_source(t.vec_len)})"
            match t.kind:
                case ValueKind.uint: return f"integer_vector{vec_rng}"
                case ValueKind.sint: return f"integer_vector{vec_rng}"
                case ValueKind.char: return f"string{str_rng}"
                case ValueKind.bits: return f"vec_slv_t{vec_rng}{elem_rng}"
                case ValueKind.flag: return f"vec_slv_t{vec_rng}{elem_rng}"
            assert False
        else:
            match t.kind:
                case ValueKind.uint: return "natural"
                case ValueKind.sint: return "integer"
                case ValueKind.char: return "character"
                case ValueKind.bits: return f"std_ulogic_vector{elem_rng}"
                case ValueKind.flag: return f"std_ulogic_vector{elem_rng}"
            assert False

# def fw_init_mode_to_vhdl_type_str( varv : RecipeVarFw, port_types : PortTypes = 'all'):
#
#     match varv.fw_init:
#       case  FwInitMode.k:     return var_type_to_vhdl_str(varv.t, port_types)
#       case  FwInitMode.k_int: return "integer_vector" if varv.t.is_vec else "integer"
#       case _: raise ValueError("FwInitMode has not vhdl_type_str");

def vhdl_add_slv_cast( name : str, t: ValueTypeVhdl) -> str:
    if t.is_bool:
        return f"to_slv({name})"
    elif t.is_vec:
        if t.kind in (ValueKind.uint, ValueKind.sint):
            return f"to_vec_slv({name})"
    else:
        if t.kind in (ValueKind.uint, ValueKind.sint):
            return f"std_ulogic_vector({name})"
    return name;

# def var_type_to_vhdl_str(t : ValueTypeT, port_types:PortTypes = 'all', sl2slv : bool = False) -> str:
#     if not sl2slv and t.is_bool:
#         return "std_ulogic";
#     elem_rng = f"({to_vhdl_source(t.width)}-1 downto 0)"
#
#     if port_types == 'flat':
#         if t.is_vec:
#             vec_flat_rng = f'({to_vhdl_source(t.vec_len)}*{to_vhdl_source(t.width)}-1 downto 0)'
#             return f'std_ulogic_vector{vec_flat_rng}'
#         else:
#             return f"std_ulogic_vector{elem_rng}"
#
#     elif port_types == 'slv_2d':
#         if t.is_vec:
#             vec_rng = f"(0 to {to_vhdl_source(t.vec_len)}-1)"
#             return f"vec_slv_t{vec_rng}{elem_rng}"
#         else:
#             return f"std_ulogic_vector{elem_rng}"
#
#     elif port_types == 'all':
#         if t.is_vec:
#             vec_rng = f"(0 to {to_vhdl_source(t.vec_len)}-1)"
#             str_rng = f"(1 to {to_vhdl_source(t.vec_len)})"
#             match t.kind:
#                 case ValueKind.uint: return f"vec_unsigned_t{vec_rng}{elem_rng}"
#                 case ValueKind.sint: return f"vec_signed_t{vec_rng}{elem_rng}"
#                 case ValueKind.char: return f"string{str_rng}"
#                 case ValueKind.bits: return f"vec_slv_t{vec_rng}{elem_rng}"
#                 case ValueKind.flag: return f"vec_slv_t{vec_rng}{elem_rng}"
#         else:
#             match t.kind:
#                 case ValueKind.uint: return f"u_unsigned{elem_rng}"
#                 case ValueKind.sint: return f"u_signed{elem_rng}"
#                 case ValueKind.char: return f"character"
#                 case ValueKind.bits: return f"std_ulogic_vector{elem_rng}"
#                 case ValueKind.flag: return f"std_ulogic_vector{elem_rng}"

RecipeRegFw = Union[RecipeVarFw, RecipeKFw]

def vhdl_skmap_map_acc_byte_inc_func_str(r : RecipeRegFw, k : bool) -> str:
    s = (f"    skmap_map_acc_byte_inc(byte_idx, VAL_W=>{to_vhdl_source(r.t.elem_w)}")
    if not k:
        s += (", BYTE_ALIGN=>BYTE_ALIGN")
    if r.t.is_vec:
        s += (f", VEC_LEN=>{to_vhdl_source(r.t.vec_len)}");
    s += (f"); -- {r.name}\n")
    return s;

def regs_len_str(regs : Union[list[RecipeVarFw],list[RecipeKFw]], name : str, k : bool = False, offset_bytes : Union[str, int] = 0) -> str:

    s = (f"""
  function get_{name} return natural is
    variable byte_idx : natural := {offset_bytes};
  begin\n""")
    for r in regs:
        s += vhdl_skmap_map_acc_byte_inc_func_str(r, k)
    if not isinstance(offset_bytes, int) or  offset_bytes != 0:
        s += (f"    inc(byte_idx, -1*({offset_bytes}));\n")
    s += (f"""    return ceil_div(byte_idx, 4);
  end function;
  constant {name} : natural := get_{name};\n""")
    return s;


def _derived_used_by(*nodes) -> set:
    out = set()
    for n in nodes:
        if n is not None:
            resolvable_collect_derived(n, out)
    return out

def check_derived_not_port_visible(recipe) -> None:
    """A derived constant is an internal constant of the generated module: in
    vhdl a constant of the entity declarative part, declared after the port
    list (vhdl declares the ports before the entity constants, a port width
    can not see them). Raise a clear error instead of generating a module
    that does not compile."""
    def names_str(names : set) -> str:
        return ', '.join(sorted(dv.name for dv in names))
    for varv in recipe.var:
        names = _derived_used_by(varv.t.width, varv.t.vec_len)
        if varv.flags is not None:
            for f in varv.flags:
                names |= _derived_used_by(f.bit, f.vec_len)
        if len(names) > 0:
            raise ValueError(f"derived constant(s) {names_str(names)} used by var '{varv.name}' can not enter a vhdl port: derived constants are internal to the module, they are declared after its port list, use an ipkg constant or a k register for a port width")
    for memv in recipe.mem:
        names = _derived_used_by(memv.fw_depth, memv.fw_width)
        if len(names) > 0:
            raise ValueError(f"derived constant(s) {names_str(names)} used by mem '{memv.name}' can not enter a vhdl port: the memory request / reply ports use fw_depth and fw_width, derived constants are declared after the module port list, use an ipkg constant or a k register there")

def generate_vhdl_module(recipe_file : Path, vhdl_file : Path, ports_use_basic_types : bool = False):
    recipe = parse_recipe_file(recipe_file)
    check_derived_not_port_visible(recipe)

    # the ports of the generated module use the plain std_logic[_vector] view
    # of every value instead of the typed one (unsigned / signed / vec types);
    # a command line option of generate_vhdl.py, not a recipe option
    if ports_use_basic_types:
        port_types : PortTypes = 'flat'
    else:
        port_types : PortTypes = 'all'
    hdlskel_lib : str  = recipe.fw_opts.hdlskel_vhdl_lib

    with open(vhdl_file, 'w') as vhdl_f:
        # write start 
        vhdl_f.write(f""" --------------------------------------------------------------------------------
-- NOTE: this file is autogenerated:
--    * From {Path(recipe_file).resolve()}
--    * Using HDLSkel SkMap {SKMAP_VER_STR}
--    * For {recipe.name} {recipe.id} v{recipe.version}
--    * Checksum {recipe.checksum_str()}
--------------------------------------------------------------------------------
\n""")
        if hdlskel_lib != 'work':
            vhdl_f.write(f"""
library {hdlskel_lib};""")

        vhdl_f.write(f"""

use {hdlskel_lib}.skhd_skmap_module_ipkg.SKMAP_SIZE_RESERVED_DEFAULT;
use {hdlskel_lib}.skhd_skmap_recipe_functions_pkg.all;

package {recipe.fw_module}_ipkg is\n\n""")
        if len(recipe.ipkg) > 1:
            vhdl_f.write('\n')
        for ipkgv in recipe.ipkg:
            vhdl_t = ipkg_type_to_vhdl_str(ipkgv.t, port_types='all')
            value = ipkgv.value
            if ipkgv.t.kind == ValueKind.char:
                if ipkgv.t.is_vec:
                    value = f'"{value}"'
                else:
                    value = f"'{value}'"
            else:
                value = to_vhdl_source(value)
            vhdl_f.write(f"    constant {ipkgv.name} : {vhdl_t} := {value};")
            if ipkgv.desc is not None:
                vhdl_f.write(f" --! {ipkgv.desc}")
            vhdl_f.write("\n")


        vhdl_f.write(f"""\n
    constant SKMAP_SIZE_RESERVED           : natural := {recipe.fw_opts.size_reserved};
    constant SKMAP_SIZE_RESERVED_BASE_REGS : natural := {recipe.fw_opts.size_reserved_base_regs};

end package;

---------------------------------------------------------------

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;\n""")
        if hdlskel_lib != 'work':
            vhdl_f.write(f"""
library {hdlskel_lib};""")

        vhdl_f.write(f"""
use {hdlskel_lib}.skhd_basic_pkg.all;
use {hdlskel_lib}.skhd_vec_pkg.all;

use {hdlskel_lib}.skhd_ramface_pkg.all;
use {hdlskel_lib}.skhd_skmap_pkg.all;
use {hdlskel_lib}.skhd_skmap_map_acc_pkg.all;
use {hdlskel_lib}.skhd_skmap_recipe_functions_pkg.all;

use {hdlskel_lib}.skhd_skmap_module_ipkg;

use work.{recipe.fw_module}_ipkg;\n""")
        if len(recipe.ipkg) > 0:

            vhdl_f.write(f"use work.{recipe.fw_module}_ipkg.all;\n")


        #write module entity declaration begining
        vhdl_f.write(f"""\n
entity {recipe.fw_module} is
  generic (
    BASE_ADDR       : natural;\n""")
        if port_types == 'flat':
            vhdl_f.write(f'    SKMAP_KIDS_FLAT : std_ulogic_vector := "";\n')
        else:
            vhdl_f.write(f"    SKMAP_KIDS : integer_vector := NULL_INTEGER_VECTOR;\n")
        vhdl_f.write(f"""\n
    SKMAP_BYTE_ALIGN : integer := SKMAP_MAP_ACC_BYTE_ALIGN_DEFAULT;""");
        # assert recipe.with_vec_external_mem == False or recipe.with_external_mem == False
        # if recipe.with_vec_external_mem:
        #     vhdl_f.write("\n    SKMAP_VEC_EXTERNAL_MEM : skmap_vec_external_mem_t := NULL_SKMAP_VEC_EXTERNAL_MEM;")
        # if recipe.with_external_mem:
        #     vhdl_f.write("\n    SKMAP_EXTERNAL_MEM : skmap_external_mem_t;")
        #     vhdl_f.write("\n    SKMAP_VEC_EXTERNAL_MEM : skmap_vec_external_mem_t(0 to 0) := (0 => SKMAP_EXTERNAL_MEM);")
        vhdl_f.write("""
    RAMFACE_ADDR_W  : natural;
    RAMFACE_DATA_W  : natural;
    RAMFACE_WREN_W  : natural := RAMFACE_DATA_W/8;
    RAMFACE_LATENCY : natural := skhd_skmap_module_ipkg.get_RAMFACE_LATENCY""")
        # if recipe.with_vec_external_mem or recipe.with_external_mem:
        #     vhdl_f.write("(SKMAP_VEC_EXTERNAL_MEM=>SKMAP_VEC_EXTERNAL_MEM)");

        recipe_k_fw = []
        for vk in recipe.k:
            recipe_k_fw.append(RecipeKFw(vk, use_basic_port_types=port_types=='flat'))

        last_desc = None
        if len(recipe_k_fw) > 0:
            vhdl_f.write(";\n")
        for ii, kv in enumerate(recipe_k_fw):
            if last_desc is not None:
                vhdl_f.write(f" --! {last_desc}")
            if kv.flags is not None:
                for jj, f in enumerate(kv.flags):
                    if f.vec_len != None:
                        vhdl_t = f'boolean_vector(0 to {to_vhdl_source(f.vec_len)}-1)'
                    else:
                        vhdl_t = 'boolean'
                    vhdl_f.write(f'\n    {f.name} : {vhdl_t}')
                    if jj != len(kv.flags)-1: vhdl_f.write(";")
                    last_desc = f.desc
            else:
                vhdl_t = kv.t.vhdl_type_str(is_port=True)
                vhdl_f.write(f'\n    {kv.name} : {vhdl_t}')
            if ii != len(recipe_k_fw)-1: vhdl_f.write(";")
            last_desc = kv.desc

        recipe_var_fw : list[RecipeVarFw] = []
        for varv in recipe.var:
            recipe_var_fw.append(RecipeVarFw(varv, use_basic_port_types=port_types=='flat'))

        # the derived constants are not generics: they are internal constants
        # of the entity (written after the port list, see end entity below),
        # a firmware instance can not override their values. Derived
        # constants with a float value are software side only, they have no
        # meaning in the firmware (see derived_is_hdl_constant). Only the
        # ones with a float value are skipped, the check that none of them
        # enters a port width is check_derived_not_port_visible.
        recipe_derived_fw = [dv for dv in recipe.derived if derived_is_hdl_constant(dv)]

        for varv in recipe_var_fw:
            if varv.fw_init.mode.uses_fw_k:   # the value comes from a generic
                vhdl_f.write(f";")
                if last_desc is not None:
                    vhdl_f.write(f" --! {last_desc}")
                vhdl_f.write(f'\n    {varv.init_name} : {varv.init_t_str}')
                last_desc = f'{varv.name} inital value'

        if last_desc is not None:
            vhdl_f.write(f" --! {last_desc}")
            last_desc = None

        vhdl_f.write(f"""
  );
  port (
    clk_i : in  std_ulogic;

    ramface_ce_i : in std_ulogic := '1';""")

        if port_types == 'flat':
            vhdl_f.write(f"""
    ramface_rqst_en_i   : in  std_ulogic;
    ramface_rqst_addr_i : in  std_ulogic_vector(RAMFACE_ADDR_W-1 downto 0);
    ramface_rqst_wren_i : in  std_ulogic_vector(RAMFACE_WREN_W-1 downto 0);
    ramface_rqst_data_i : in  std_ulogic_vector(RAMFACE_DATA_W-1 downto 0);
    ramface_rply_en_o   : out std_ulogic;
    ramface_rply_fail_o : out std_ulogic;
    ramface_rply_data_o : out std_ulogic_vector(RAMFACE_DATA_W -1 downto 0)""")
        else:
            vhdl_f.write(f"""
    ramface_rqst_i : in ramface_rqst_t(
      addr(RAMFACE_ADDR_W-1 downto 0),
      wren(RAMFACE_WREN_W-1 downto 0),
      data(RAMFACE_DATA_W-1 downto 0)
    );
    ramface_rply_o : out ramface_rply_t(
      data(RAMFACE_DATA_W -1 downto 0)
    )""")

        if len(recipe_var_fw) > 0:
            vhdl_f.write(";\n")
        prev_desc = None;
        for ii, varv in enumerate(recipe_var_fw):
            assert varv.acc != Acc.na
            output = varv.acc.sw_writable
            # assert output is not None
            varv.direction = "out" if output else "in"

            # name = varv.name
            # assert not name.endswith(port_ext_bad)
            # if not name.endswith(port_ext):
            #     name += port_ext
            # varv.name_ext = name

            if varv.flags is not None:
                for jj, f in enumerate(varv.flags):
                    if prev_desc is not None:
                        vhdl_f.write(f" --! {prev_desc}")
                    prev_desc = f.desc
                    vhdl_f.write(f'\n    {f.name_ext} : {varv.direction} {f.vhdl_t}')
                    if jj != len(varv.flags)-1: vhdl_f.write(";")
            else:

                if varv.acc == Acc.wt or (varv.acc == Acc.rc and varv.t.kind != ValueKind.flag):
                    if varv.t.is_vec:
                        rng = f"({varv.t.vec_len}-1 downto 0)"
                        vhdl_t = f'std_ulogic_vector{rng}'
                    else:
                        vhdl_t = f'std_ulogic'
                    if varv.acc == Acc.wt:
                        assert isinstance(varv.name_ext, str)
                        p_name = port_name_trig(varv.name_ext)
                    else:
                        assert varv.acc == Acc.rc
                        assert isinstance(varv.name_ext, str)
                        p_name = port_name_clear(varv.name_ext)
                    if prev_desc is not None:
                        vhdl_f.write(f" --! {prev_desc}")
                    prev_desc = None
                    vhdl_f.write(f'\n    {p_name} : out {vhdl_t};')

                vhdl_t = varv.t.vhdl_type_str(is_port=True)
                if prev_desc is not None:
                    vhdl_f.write(f" --! {prev_desc}")
                prev_desc = varv.desc
                vhdl_f.write(f'\n    {varv.p_name} : {varv.direction} {vhdl_t}')
            if ii != len(recipe_var_fw)-1: vhdl_f.write(";")
        if len(recipe.mem) > 0:
            vhdl_f.write(";")
        if prev_desc is not None:
            vhdl_f.write(f" --! {prev_desc}")
        if len(recipe.mem) > 0:
            vhdl_f.write(";\n")
        prev_desc = None
        for ii, memv in enumerate(recipe.mem):
            assert memv.acc in (Acc.rw, Acc.ro), "Not yet implemented for memory interfaces"
            vhdl_f.write(f"    --! {memv.desc}")
            if memv.acc == Acc.rw or memv.acc == Acc.wt:
                if port_types == 'flat':
                    vhdl_f.write(f"""
    {memv.name}_rqst_en_o   : out std_ulogic;
    {memv.name}_rqst_addr_o : out std_ulogic_vector(ceil_log2({memv.fw_depth})-1 downto 0);
    {memv.name}_rqst_wren_o : out std_ulogic_vector({memv.fw_width}/8-1 downto 0);
    {memv.name}_rqst_data_o : out std_ulogic_vector({memv.fw_width}-1 downto 0);""")
                else:
                    vhdl_f.write(f"""
    {memv.name}_rqst_o : out ramface_rqst_t(
      addr(ceil_log2({memv.fw_depth})-1 downto 0),
      wren({memv.fw_width}/8-1 downto 0),
      data({memv.fw_width}-1 downto 0)
    );""")
            elif memv.acc == Acc.rc:
                if port_types == 'flat':
                    vhdl_f.write(f"""
    {memv.name}_rqst_en_o   : out std_ulogic;
    {memv.name}_rqst_addr_o : out std_ulogic_vector(ceil_log2({memv.fw_depth})-1 downto 0);
    {memv.name}_rqst_wren_o : out std_ulogic_vector({memv.fw_width}/8-1 downto 0);""")
                else:
                    vhdl_f.write(f"""
    {memv.name}_rqst_o : out ramface_rqst_rc_t(
      addr(ceil_log2({memv.fw_depth})-1 downto 0),
      wren({memv.fw_width}/8-1 downto 0)
    );""")
            elif memv.acc == Acc.ro or memv.acc == Acc.k:
                if port_types == 'flat':
                    vhdl_f.write(f"""
    {memv.name}_rqst_en_o   : out std_ulogic;
    {memv.name}_rqst_addr_o : out std_ulogic_vector(ceil_log2({memv.fw_depth})-1 downto 0);""")
                else:
                    vhdl_f.write(f"""
    {memv.name}_rqst_o : out ramface_rqst_ro_t(
      addr(ceil_log2({memv.fw_depth})-1 downto 0)
    );""")
            if port_types == 'flat':
                vhdl_f.write(f"""
    {memv.name}_rply_en_i   : in  std_ulogic;
    {memv.name}_rply_fail_i : in  std_ulogic;
    {memv.name}_rply_data_i : in  std_ulogic_vector({memv.fw_width} -1 downto 0)""")
            else:
                vhdl_f.write(f"""
    {memv.name}_rply_i : in  ramface_rply_t(
      data({memv.fw_width} -1 downto 0)
    )""")
            if ii != len(recipe.mem)-1: vhdl_f.write(";")

        vhdl_f.write(f"""
  );""")
        if len(recipe_derived_fw) > 0:
            # internal constants of the entity (vhdl declares them after the
            # port list, they are visible in the architecture below), not
            # generics: the firmware instance can not override their values.
            vhdl_f.write("""

  -- the derived constants of the recipe, computed from the generics and the
  -- ipkg constants above, internal to the module: a firmware instance can
  -- not override them""")
            for dv in recipe_derived_fw:
                vhdl_f.write(f'\n  constant {dv.name} : integer := ({to_vhdl_source(dv.value)});')
        vhdl_f.write(f"""
end entity;

architecture rtl of {recipe.fw_module} is

  alias BYTE_ALIGN is SKMAP_BYTE_ALIGN;\n""")

        if port_types == 'flat':
            vhdl_f.write(f"  constant SKMAP_KIDS : integer_vector :=   to_vec_int(to_vec_signed(to_vec_slv(rng_dt(SKMAP_KIDS_FLAT),32)));\n")
        vhdl_f.write("  constant SKMAP_VEC_EXTERNAL_MEM : skmap_vec_external_mem_t := ");
        if (len(recipe.mem) == 0 ):
            vhdl_f.write("NULL_SKMAP_VEC_EXTERNAL_MEM;\n")
        else:
            vhdl_f.write("( ")
            for ii, memv in enumerate(recipe.mem):
                vhdl_f.write(f""" {ii} => (
    data_w    => {memv.fw_width},
    depth     => {memv.fw_depth},
    latency   => {memv.fw_latency},
    acc       => {memv.acc}
  ) """)
                if ( ii != len(recipe.mem)-1 ):
                    vhdl_f.write(',')
                else:
                    vhdl_f.write(') ;\n')
            vhdl_f.write("""
    signal vec_ramface_external_mem_rqst : vec_ramface_rqst_t ( 0 to SKMAP_VEC_EXTERNAL_MEM'length-1)(
      addr(skmap_get_external_mem_max_addr_w(SKMAP_VEC_EXTERNAL_MEM)-1 downto 0),
      wren(skmap_get_external_mem_max_data_w(SKMAP_VEC_EXTERNAL_MEM)/8-1 downto 0),
      data(skmap_get_external_mem_max_data_w(SKMAP_VEC_EXTERNAL_MEM)-1 downto 0)
    );
    signal vec_ramface_external_mem_rqst_en_rd : std_ulogic_vector(SKMAP_VEC_EXTERNAL_MEM'length-1 downto 0);
    signal vec_ramface_external_mem_rqst_en_wr : std_ulogic_vector(SKMAP_VEC_EXTERNAL_MEM'length-1 downto 0);

    signal vec_ramface_external_mem_rply :  vec_ramface_rply_t ( 0 to SKMAP_VEC_EXTERNAL_MEM'length-1)(
      data(skmap_get_external_mem_max_data_w(SKMAP_VEC_EXTERNAL_MEM)-1 downto 0)
    );
    
""")


        for kv in recipe_k_fw:
            if kv.flags is not None:
                vhdl_f.write(f"""
  function get_{kv.name} return boolean_vector is
    variable flags : boolean_vector(0 to {kv.t.elem_w}-1) := (others => false);
  begin\n""")
                # vhdl_f.write(f'  constant {kv.name} : boolean_vector(0 to {kv.t.width}-1) := ( ');
                for ii, f in enumerate(kv.flags):
                    if f.vec_len != None:
                        vhdl_f.write(f'    flags({f.bit} to {f.bit} + {f.vec_len} - 1) := {f.name};\n')
                    else:
                        vhdl_f.write(f'    flags({f.bit}) := {f.name};\n')
                vhdl_f.write(f"""    return flags;
  end function;
  constant {kv.name} : boolean_vector := get_{kv.name};\n """)
                        

        vhdl_f.write(regs_len_str(recipe_k_fw, 'REGS_K_INT_LEN', k = True));

        vhdl_f.write(f"""
  function get_REGS_K_INT return integer_vector is
    variable k_vec_int : integer_vector(0 to REGS_K_INT_LEN-1) := (others => 0);
    variable byte_idx : integer := 0;
  begin\n""")
    # variable offset_v : integer := 0;
        # for ii in range(total_k_with_fixed_idx):
        #     kv = recipe.k[ii]
        for kv in recipe_k_fw:
            val, sngd = kv.t.map_acc_k_type_conv(kv.name)
            val = f', val_i=>{val}'
            if sngd is None:
                vhdl_f.write(f"    skmap_map_acc_k(k_vec_int_io=>k_vec_int, byte_idx_io=>byte_idx{val});\n")
            else:
                # the width of a k register can be an equation of the recipe
                # constants (t = "s{INT_11}"), vhdl evaluates it through the
                # constant, only the 32 bit check below needs the number
                elem_w_str    = to_vhdl_source(kv.t.elem_w)
                elem_w_static = to_static_int(kv.t.elem_w)
                if elem_w_static is not None and elem_w_static > 32:
                   raise RuntimeError(f"Currently k must support 32bit integers {kv.t.elem_w=} {kv.t.kind=}")

                if not sngd and elem_w_static == 32:
                    # a VHDL integer carries the value and the procedure can not
                    # do the negative wrap of `signed_i => FALSE` for a value
                    # that fills the whole register, it refuses `w_i` bigger
                    # than 31 then (see vhdl_map_acc_signed_i_str)
                    sngd = True
                is_signed_str = 'TRUE' if sngd else 'FALSE'
                vhdl_f.write(f"    skmap_map_acc_k(k_vec_int_io=>k_vec_int, byte_idx_io=>byte_idx{val}, w_i=>{elem_w_str}, signed_i=>{is_signed_str});\n")
                # name = kv.name
                # if addr_byte % 4 == 0:
                #     if addr_byte != 0: vhdl_f.write(f",\n")
                #     vhdl_f.write(f"    {addr_byte//4} => {name}")
                # else:
                #     if ((addr_byte + kv.t.elem_w//8) % 4) == 0:
                #         if kv.t.elem_w == 8:
                #             name = f"to_sint8({name})"
                #         elif kv.t.elem_w == 16:
                #             name = f"to_sint16({name})"
                #     vhdl_f.write(f" + {name} *2**{(addr_byte % 4)*8}")
        vhdl_f.write(f"""    return k_vec_int;
  end function;
  constant REGS_K_INT : integer_vector := get_REGS_K_INT;

  constant HEAD_AND_K_LEN : natural := skhd_skmap_module_ipkg.head_and_k_len(
    SKMAP_BYTE_ALIGN => SKMAP_BYTE_ALIGN,
    RAMFACE_DATA_W => RAMFACE_DATA_W,
    SKMAP_KIDS => SKMAP_KIDS,
    REGS_K_INT => REGS_K_INT 
  );\n""")
        # arecipe.k:

        vhdl_f.write(regs_len_str(recipe_var_fw, 'REGS_VAR_LEN', offset_bytes="HEAD_AND_K_LEN*4"))

###################################
        use_var_wr_init = False
        for varv in recipe_var_fw:
            if varv.fw_init.mode != FwInitMode.zero:
                use_var_wr_init = True
                break

        if use_var_wr_init:
            vhdl_f.write(f"""
  function get_REGS_VAR_WR_INIT return integer_vector is
    variable vec_int_0to : integer_vector(0 to REGS_VAR_LEN-1) := (others => 0);
    alias vec_int : integer_vector(HEAD_AND_K_LEN to HEAD_AND_K_LEN+REGS_VAR_LEN-1) is vec_int_0to(0 to REGS_VAR_LEN-1);
    variable byte_idx : integer := HEAD_AND_K_LEN*4;
  begin\n""")
            # variable offset_v : integer := 0;
            # for ii in range(total_k_with_fixed_idx):
            #     kv = recipe.k[ii]
            align_str = "BYTE_ALIGN=>BYTE_ALIGN"
            for varv in recipe_var_fw:
                if varv.fw_init.mode == FwInitMode.zero:
                    vhdl_f.write(vhdl_skmap_map_acc_byte_inc_func_str(varv,k=False))
                elif varv.fw_init.mode == FwInitMode.k_int:
                    vhdl_f.write(f"    skmap_map_acc_k(k_vec_int_io=>vec_int, byte_idx_io=>byte_idx, val_i=>{varv.init_name}, w_i=>{to_vhdl_source(varv.t.elem_w)}, signed_i=>{vhdl_map_acc_signed_i_str(varv)}, {align_str});\n")
                elif varv.fw_init.mode == FwInitMode.k :
                    assert(varv.init_name is not None)
                    init = vhdl_add_slv_cast(varv.init_name, varv.t)
                    vhdl_f.write(f"    skmap_map_acc_k(k_vec_int_io=>vec_int, byte_idx_io=>byte_idx, val_i=>{init}, {align_str});\n")
                elif varv.fw_init.mode.uses_recipe_value:
                    # the value is written in the recipe, there is no generic
                    value_str = fw_init_value_vhdl_str(varv)
                    vhdl_f.write(f"    skmap_map_acc_k(k_vec_int_io=>vec_int, byte_idx_io=>byte_idx, val_i=>{value_str}, w_i=>{to_vhdl_source(varv.t.elem_w)}, signed_i=>{vhdl_map_acc_signed_i_str(varv)}, {align_str});\n")
                else:
                    assert False, f"{varv.name=} bad {varv.fw_init.mode=}"
            vhdl_f.write(f"""    return vec_int_0to;
  end function;
  constant REGS_VAR_WR_INIT : integer_vector := get_REGS_VAR_WR_INIT;""")
##################################



  #       vhdl_f.write(f"""
  # function get_REGS_VAR_LEN return natural is
  #   variable byte_idx : natural := 0;
  # begin\n""")
  #       for varv in recipe.var:
  #           vhdl_f.write(f"    skmap_map_acc_byte_inc(byte_idx, VAL_W=>{varv.t.elem_w},")
  #           vhdl_f.write("BYTE_ALIGN=>BYTE_ALIGN")
  #           if varv.t.is_vec:
  #               vhdl_f.write(f", VEC_LEN=>{varv.t.vec_len}");
  #           vhdl_f.write(f"); -- {varv.name}\n")
  #       vhdl_f.write(f"""    return ceil_div(byte_idx, 4);
  # end function;
  # constant REGS_VAR_LEN : natural := get_REGS_VAR_LEN;\n""")
        vhdl_f.write(f"""\n
  subtype REG_VAR_RNG is integer range HEAD_AND_K_LEN to HEAD_AND_K_LEN+REGS_VAR_LEN-1;

  signal regs_var_rd_data_0 : vec_slv32_t(0 to REGS_VAR_LEN-1) := (others => (others => '0'));
  signal regs_var_wr_data_0 : vec_slv32_t(0 to REGS_VAR_LEN-1);
  signal regs_var_wr_wren_0 : vec_slv4_t (0 to REGS_VAR_LEN-1);

  alias regs_var_rd_data : vec_slv32_t(REG_VAR_RNG) is regs_var_rd_data_0;
  alias regs_var_wr_data : vec_slv32_t(REG_VAR_RNG) is regs_var_wr_data_0;
  alias regs_var_wr_wren : vec_slv4_t (REG_VAR_RNG) is regs_var_wr_wren_0;

begin
\n""")
        # build time (elaboration) checks of the k generics: a value that
        # does not fit the bit width of its k register stops the build, the
        # system verilog generator emits the same checks in a final block.
        # A plain uN / sN k register has the vhdl kind natural / integer
        # (see RecipeValueType with is_k), the unsigned / signed kinds are
        # the std_logic_vector view of the non k registers.
        for kv in recipe_k_fw:
            if kv.t.kind in (ValueKindVhdl.boolean, ValueKindVhdl.boolean_vector, ValueKindVhdl.sl, ValueKindVhdl.slv, ValueKindVhdl.character, ValueKindVhdl.string):
                continue
            if kv.t.is_vec:
                # TODO: add type checking for vectors
                continue
            elem_w_str    = to_vhdl_source(kv.t.elem_w)
            elem_w_static = to_static_int(kv.t.elem_w)
            if kv.t.kind in (ValueKindVhdl.unsigned, ValueKindVhdl.natural):
                if elem_w_static is None:
                    # the width comes from another k register, its value is
                    # only known at build time: the power goes into a generate
                    # so 2**w can not overflow the vhdl integer for a big w
                    vhdl_f.write(f'  chk_{kv.name} : if {elem_w_str} < 31 generate\n')
                    vhdl_f.write(f'    assert {kv.name} < 2**{elem_w_str} severity FAILURE; -- {kv.name} fits in u{elem_w_str}\n')
                    vhdl_f.write(f'  end generate;\n')
                elif elem_w_static < 31:
                    vhdl_f.write(f'  assert {kv.name} < 2**{elem_w_str} severity FAILURE; -- {kv.name} fits in u{elem_w_str}\n')
                # 2**31 and 2**32 no longer fit in a vhdl integer, a u31 / u32
                # k register can not be range checked this way (the generic
                # itself is a vhdl natural, so no value can escape anyway)
            elif kv.t.kind in (ValueKindVhdl.signed, ValueKindVhdl.integer):
                if elem_w_static is None:
                    vhdl_f.write(f'  chk_{kv.name} : if {elem_w_str} < 32 generate\n')
                    vhdl_f.write(f'    assert {kv.name} <   2**({elem_w_str}-1) severity FAILURE; -- {kv.name} fits in s{elem_w_str}\n')
                    vhdl_f.write(f'    assert {kv.name} >= -2**({elem_w_str}-1) severity FAILURE;\n')
                    vhdl_f.write(f'  end generate;\n')
                elif elem_w_static < 32:
                    vhdl_f.write(f'  assert {kv.name} <   2**({elem_w_str}-1) severity FAILURE; -- {kv.name} fits in s{elem_w_str}\n')
                    vhdl_f.write(f'  assert {kv.name} >= -2**({elem_w_str}-1) severity FAILURE;\n')
                # s32 is the range of the vhdl integer generic itself, there
                # is nothing to check

        vhdl_f.write(f"""

  i_skmap_module : entity {hdlskel_lib}.skhd_skmap_module
  generic map (
    SKMAP_ID           => "{recipe.id}",
    SKMAP_VERSION      => {recipe.version},
    SKMAP_CHECKSUM     => 16#{recipe.checksum_str()}#,
    SKMAP_KIDS         => SKMAP_KIDS,
    SKMAP_VEC_EXTERNAL_MEM => SKMAP_VEC_EXTERNAL_MEM,
    SKMAP_BYTE_ALIGN   => SKMAP_BYTE_ALIGN,
    SKMAP_SIZE_RESERVED           => {recipe.fw_module}_ipkg.SKMAP_SIZE_RESERVED,
    SKMAP_SIZE_RESERVED_BASE_REGS => {recipe.fw_module}_ipkg.SKMAP_SIZE_RESERVED_BASE_REGS,
    BASE_ADDR          => BASE_ADDR,
    RAMFACE_ADDR_W     => RAMFACE_ADDR_W,
    RAMFACE_DATA_W     => RAMFACE_DATA_W,
    RAMFACE_WREN_W     => RAMFACE_WREN_W,
    RAMFACE_LATENCY    => RAMFACE_LATENCY,
    REGS_K_INT         => REGS_K_INT,
    REGS_VAR_LEN       => REGS_VAR_LEN""")
        if use_var_wr_init:
            vhdl_f.write(f",\n    REGS_VAR_WR_DATA_INIT_VEC_INT => REGS_VAR_WR_INIT")
        vhdl_f.write(f"""
  ) port map (
    clk_i              => clk_i,

    ramface_ce_i       => ramface_ce_i,""")
        if port_types == 'flat':
            vhdl_f.write(f"""
    ramface_rqst_i.en   => ramface_rqst_en_i,
    ramface_rqst_i.addr => u_unsigned(ramface_rqst_addr_i),
    ramface_rqst_i.wren => ramface_rqst_wren_i,
    ramface_rqst_i.data => ramface_rqst_data_i,
    ramface_rply_o.en   => ramface_rply_en_o,
    ramface_rply_o.fail => ramface_rply_fail_o,
    ramface_rply_o.data => ramface_rply_data_o,
""")
        else:
            vhdl_f.write(f"""
    ramface_rqst_i     => ramface_rqst_i,
    ramface_rply_o     => ramface_rply_o,
""")
        if len(recipe.mem) > 0:
            vhdl_f.write(f"""
    vec_ramface_external_mem_rqst_o       => vec_ramface_external_mem_rqst,
    vec_ramface_external_mem_rqst_en_rd_o => vec_ramface_external_mem_rqst_en_rd,
    vec_ramface_external_mem_rqst_en_wr_o => vec_ramface_external_mem_rqst_en_wr,
    vec_ramface_external_mem_rply_i       => vec_ramface_external_mem_rply, 
""")
        vhdl_f.write(f"""
    regs_var_wr_wren_o => regs_var_wr_wren_0,
    regs_var_wr_data_o => regs_var_wr_data_0,
    regs_var_rd_data_i => regs_var_rd_data_0
  );
""")
        vhdl_f.write(f"""
  process(all)
    variable byte_idx_v : natural;
""")
        for varv in recipe.var:
            if varv.acc == Acc.rc and varv.flags is not None:
                vhdl_f.write(f"    variable byte_idx_temp_v : natural;\n")
                break

        for varv in recipe_var_fw:
            if varv.uses_var_name:
                # vhdl_t = var_type_to_vhdl_str(varv.t, port_types='slv_2d', sl2slv = True)
                vhdl_t = varv.t.vhdl_type_str_slv_2d()
                vhdl_f.write(f'    variable {varv.name_ext} : {vhdl_t};\n')
                if varv.acc == Acc.wt:
                    assert not varv.t.is_vec
                    vhdl_f.write(f'    variable {var_name_trig(varv.name_ext)} : std_ulogic;\n')
        vhdl_f.write("""
  begin
    byte_idx_v := HEAD_AND_K_LEN*4;\n\n""");
        for varv in recipe_var_fw:
            if varv.uses_var_name:
                if varv.direction == "in":
                    assert( varv.flags is not None )
                    assert( not varv.t.is_vec) # TODO: support vec of flags
                    for f in varv.flags:
                        if f.is_vec:
                            vhdl_f.write(f'    {varv.name_ext}({f.vec_len} -1 + {f.bit} downto {f.bit}) := {f.name_ext};\n')
                        else:
                            vhdl_f.write(f'    {varv.name_ext}({f.bit}) := {f.name_ext};\n')
                    vhdl_f.write('\n')

        align_str = "BYTE_ALIGN=>BYTE_ALIGN"
        for varv in recipe_var_fw:
            rd_name = None
            if not varv.acc.sw_writable:
                if varv.t.is_vec:
                    match varv.t.kind:
                        case ValueKindVhdl.natural: assert False
                        case ValueKindVhdl.integer: assert False
                        case ValueKindVhdl.sl: rd_name =  varv.name_ext
                        case ValueKindVhdl.slv: rd_name =  varv.name_ext
                        case ValueKindVhdl.unsigned: rd_name =  f"to_vec_slv({varv.name_ext})"
                        case ValueKindVhdl.signed  : rd_name =  f"to_vec_slv({varv.name_ext})"
                        case ValueKindVhdl.character: assert False
                        case ValueKindVhdl.string: assert False

                    assert rd_name is not None
                else:
                    match varv.t.kind:
                        case ValueKindVhdl.natural: assert False
                        case ValueKindVhdl.integer: assert False
                        case ValueKindVhdl.sl: rd_name =  f"to_slv({varv.name_ext})"
                        case ValueKindVhdl.slv: rd_name =  varv.name_ext
                        case ValueKindVhdl.unsigned: rd_name =  f"std_ulogic_vector({varv.name_ext})"
                        case ValueKindVhdl.signed  : rd_name =  f"std_ulogic_vector({varv.name_ext})"
                        case ValueKindVhdl.character: assert False
                        case ValueKindVhdl.string: assert False
                    assert rd_name is not None

            match varv.acc:
                case Acc.ro:
                    vhdl_f.write(f'    skmap_map_acc_ro(regs_var_rd_data, byte_idx_v, {rd_name}, {align_str});\n')
                case Acc.rw:
                    skmap_func = 'skmap_map_acc_rw_var' if varv.uses_var_name else 'skmap_map_acc_rw'
                    vhdl_f.write(f'    {skmap_func}(regs_var_rd_data, regs_var_wr_data, byte_idx_v, {varv.name_ext}, {align_str});\n')
                case Acc.wt:
                    name_trig = var_name_trig(varv.name_ext) if varv.uses_var_name else port_name_trig(varv.name_ext)
                    skmap_func = 'skmap_map_acc_wt_var' if varv.uses_var_name else 'skmap_map_acc_wt'
                    vhdl_f.write(f'    {skmap_func}(regs_var_rd_data, regs_var_wr_data, regs_var_wr_wren, byte_idx_v, {varv.name_ext}, {name_trig}, {align_str});\n');
                case Acc.rc:
                    if varv.flags is not None:
                        vhdl_f.write(f"""    if rising_edge(clk_i) then
      byte_idx_temp_v := byte_idx_v;
      skmap_map_acc_rc_flags(regs_var_rd_data, regs_var_wr_wren, byte_idx_temp_v, {rd_name}, {align_str});
    end if;
    skmap_map_acc_byte_inc(byte_idx_v, {rd_name}'length, {align_str});\n""");
                    else:
                        name_clear = port_name_clear(varv.name_ext)
                        vhdl_f.write(f'    skmap_map_acc_rc(regs_var_rd_data, regs_var_wr_wren, byte_idx_v, {rd_name}, {name_clear}, {align_str});\n');
                case _:
                    print(f'ERROR {varv.acc=}')
                    assert(False)
            vhdl_f.write("")
        vhdl_f.write("\n")

        for varv in recipe_var_fw:
            if varv.uses_var_name:
                if varv.direction == "out":
                    if varv.acc == Acc.wt:
                        vhdl_f.write(f'    {port_name_trig(varv.p_name)} <= {var_name_trig(varv.name_ext)};\n')


                    if varv.flags is None:
                        if port_types == 'flat':
                            if varv.t.is_bool:
                                vhdl_f.write(f'    {varv.p_name} <= to_sl({varv.name_ext});\n')
                            elif varv.t.is_vec:
                                vhdl_f.write(f'    {varv.p_name} <= to_flat({varv.name_ext});\n')
                            else:
                                vhdl_f.write(f'    {varv.p_name} <= {varv.name_ext};\n')
                        elif varv.t.is_vec:
                            match varv.t.kind:
                                case ValueKindVhdl.natural: vhdl_f.write(f'    {varv.p_name} <= to_vec_int(to_vec_unsigned({varv.name_ext}));\n')
                                case ValueKindVhdl.integer: vhdl_f.write(f'    {varv.p_name} <= to_vec_int(to_vec_signed({varv.name_ext}));\n')
                                case ValueKindVhdl.signed: vhdl_f.write(f'    {varv.p_name} <= to_vec_signed({varv.name_ext});\n')
                                case ValueKindVhdl.unsigned: vhdl_f.write(f'    {varv.p_name} <= to_vec_unsigned({varv.name_ext});\n')
                                case _: assert False, f'{varv.name=} {varv.t.kind=}';
                        elif varv.t.is_bool:
                            vhdl_f.write(f'    {varv.p_name} <= to_sl({varv.name_ext});\n')
                        else:
                            match varv.t.kind:
                                case ValueKindVhdl.natural: vhdl_f.write(f'    {varv.p_name} <= unsigned({varv.name_ext});\n')
                                case ValueKindVhdl.integer: vhdl_f.write(f'    {varv.p_name} <= signed({varv.name_ext});\n')
                                case ValueKindVhdl.unsigned: vhdl_f.write(f'    {varv.p_name} <= unsigned({varv.name_ext});\n')
                                case ValueKindVhdl.signed: vhdl_f.write(f'    {varv.p_name} <= signed({varv.name_ext});\n')
                                case _: assert False, f'{varv.name=} {varv.t.kind=}';
                    else:
                        assert( varv.flags is not None )
                        assert( not varv.t.is_vec) # TODO:
                        for f in varv.flags:
                            if f.is_vec:
                                vhdl_f.write(f'    {f.name_ext} <= {varv.name_ext}({f.vec_len} -1 + {f.bit} downto {f.bit});\n')
                            else:
                                vhdl_f.write(f'    {f.name_ext} <= {varv.name_ext}({f.bit});\n')
                        vhdl_f.write('\n')
        vhdl_f.write("  end process;\n");

        for ii, memv in enumerate(recipe.mem):
            if len(recipe.mem) == 1:
                rs_addr_w = None
                rs_data_w = None
                rs_wren_w = None
            else:
                rs_addr_w = f'ceil_log2({str(memv.fw_depth)})'
                rs_data_w = str(memv.fw_width)
                rs_wren_w = rs_data_w + "/8"
            if port_types == 'flat':
                mem_q_addr = f'{memv.name}_rqst_addr_o'
                mem_q_en   = f'{memv.name}_rqst_en_o'
                mem_q_wren = f'{memv.name}_rqst_wren_o'
                mem_q_data = f'{memv.name}_rqst_data_o'
                slv_func = 'std_ulogic_vector'
            else:
                mem_q_addr = f'{memv.name}_rqst_o.addr'
                mem_q_en   = f'{memv.name}_rqst_o.en'
                mem_q_wren = f'{memv.name}_rqst_o.wren'
                mem_q_data = f'{memv.name}_rqst_o.data'
                slv_func = None

            vhdl_f.write(f"""
    {mem_q_addr} <= { optional_add_func_str( optional_resize( f'vec_ramface_external_mem_rqst({ii}).addr', rs_addr_w), slv_func) };""");
            if memv.acc == Acc.ro or memv.acc == Acc.k:
                vhdl_f.write(f"""
    {mem_q_en}   <= vec_ramface_external_mem_rqst_en_rd({ii});""");
            elif memv.acc in (Acc.rw, Acc.rc, Acc.wt):
                vhdl_f.write(f"""
    {mem_q_en}   <= vec_ramface_external_mem_rqst({ii}).en;
    {mem_q_wren} <= { optional_resize(f'vec_ramface_external_mem_rqst({ii}).wren', rs_wren_w) };""");
                if memv.acc in (Acc.rw, Acc.wt):
                    vhdl_f.write(f"""
    {mem_q_data} <= { optional_resize(f'vec_ramface_external_mem_rqst({ii}).data', rs_data_w) };""");

            if port_types == 'flat':
                mem_p_en   = f'{memv.name}_rply_en_i'
                mem_p_fail = f'{memv.name}_rply_fail_i'
                mem_p_data = f'{memv.name}_rply_data_i'
            else:
                mem_p_en   = f'{memv.name}_rply_i.en'
                mem_p_fail = f'{memv.name}_rply_i.fail'
                mem_p_data = f'{memv.name}_rply_i.data'

            vhdl_f.write(f"""
    vec_ramface_external_mem_rply({ii}).en   <= {mem_p_en};
    vec_ramface_external_mem_rply({ii}).fail <= {mem_p_fail};
    vec_ramface_external_mem_rply({ii}).data <= { optional_resize( f'{mem_p_data}', rs_data_w) };\n""");

        vhdl_f.write("""
end architecture;
""");
