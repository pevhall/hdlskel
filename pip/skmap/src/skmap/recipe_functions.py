import math

_float = float    # the built-in, kept under a name the float() below does not shadow
_max   = max      # the built-in, kept under a name the max() below does not shadow
_min   = min      # the built-in, kept under a name the min() below does not shadow

def cdiv(n, d):
    return - (n // -d)

def trunc_div(a, b):
    """Integer division truncated towards zero (the recipe `/`).

    The `/` of a v_check / v_convert expression with two int operands, the
    generated python calls this because its built-in `//` is a floor
    division; the generated VHDL and C++ use the native `/` which truncates
    (the recipe `$cdiv` is the ceil division).
    """
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q

def trunc_mod(a, b):
    """Remainder of the truncating division (the recipe `%`).

    The `%` of a v_check / v_convert expression with two int operands, the
    generated python calls this because its built-in `%` follows the floor
    division; the generated C++ uses the native `%` which is the remainder
    of the truncated division (VHDL `rem`).
    """
    return a - trunc_div(a, b) * b

def clog2(x):
    # 0 for x <= 1, matches $clog2 (verilog) / ceil_log_base (vhdl) and the
    # generator side evaluation in code_generator_parse_resolvable.py; the
    # previous (x - 1).bit_length() gave 1 for x = 0
    return 0 if x <= 1 else (x - 1).bit_length()

def round(value):
    """Round a value to the nearest integer, halves away from zero.

    The recipe `$round` of a v_check / v_convert_wr / v_convert_rd, it is the
    rounding the runtime uses to turn a float value into a register value and
    it matches std::round of the c++ library (the python built-in round()
    rounds half to even, that is not what a register wants).
    """
    if isinstance(value, int):
        return value
    return int((value + 0.5)//1) if value >= 0 else -int((-value + 0.5)//1)

def ceil(value):
    """Ceiling of a value, the nearest integer above it (recipe `$ceil`).

    $ceil(10.1) = 11, $ceil(-10.1) = -10, matches std::ceil of the c++
    library.
    """
    return math.ceil(value)

def floor(value):
    """Floor of a value, the nearest integer below it (recipe `$floor`).

    $floor(10.9) = 10, $floor(-10.1) = -11, matches std::floor of the c++
    library.
    """
    return math.floor(value)

def float(value):
    """Convert a value to a float (recipe `$float`).

    $float(8) = 8.0, it takes an int (eg an ipkg / k value) and gives a
    float, so an expression becomes a float one. The c++ runtime function is
    named to_float, `float` is a keyword there.
    """
    return _float(value)

def max(a, b):
    """The larger of the two values (recipe `$max`).

    $max(MEM_RO_DEPTH, MEM_RW_LEN) picks the larger of two constants, the
    c++ runtime function is recipe_functions::max, the vhdl runtime function
    is skmap_recipe_max.
    """
    return _max(a, b)

def min(a, b):
    """The smaller of the two values (recipe `$min`).

    $min(MEM_RO_DEPTH, MEM_RW_LEN) picks the smaller of two constants, the
    c++ runtime function is recipe_functions::min, the vhdl runtime function
    is skmap_recipe_min.
    """
    return _min(a, b)
