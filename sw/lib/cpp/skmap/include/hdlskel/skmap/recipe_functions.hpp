#pragma once
// Recipe functions available to generated skmap modules.
// Mirrors pip/skmap/src/skmap/recipe_functions.py
#include <cmath>

namespace hdlskel::skmap::recipe_functions {

// Python int.bit_length() (also for negatives, where python uses the bit
// length of the absolute value).
inline int bit_length(long long value) {
    unsigned long long v = (value < 0)
        ? static_cast<unsigned long long>(-(value + 1)) + 1ULL
        : static_cast<unsigned long long>(value);
    int bits = 0;
    while (v != 0) {
        bits++;
        v >>= 1;
    }
    return bits;
}

// floor division, matching python's `//` (truncates towards negative
// infinity, unlike C++'s `/` which truncates towards zero).
inline int floor_div(int n, int d) {
    int q = n / d;
    if ((n % d) != 0 && ((n < 0) != (d < 0))) {
        q--;
    }
    return q;
}

// ceiling division (mirrors py: -(n // -d))
inline int cdiv(int n, int d) {
    return -floor_div(n, -d);
}

// ceiling log base 2 (mirrors py: 0 for x <= 1, else (x - 1).bit_length(),
// the same value as $clog2 / the vhdl ceil_log_base)
// clog2(0)=0, clog2(1)=0, clog2(2)=1, clog2(3)=2, clog2(5)=3, clog2(8)=3
inline int clog2(int x) {
    if (x <= 1) {
        return 0;
    }
    return bit_length(static_cast<long long>(x) - 1);
}

// round a float to the nearest integer, halves away from zero (recipe
// `$round`, mirrors round() of recipe_functions.py, std::round semantics, the
// rounding the runtime uses for a float v_convert_wr)
inline int round(double value) {
    return static_cast<int>(std::round(value));
}

// ceiling of a float, the nearest integer above it (recipe `$ceil`,
// mirrors ceil() of recipe_functions.py, std::ceil semantics)
inline int ceil(double value) {
    return static_cast<int>(std::ceil(value));
}

// floor of a float, the nearest integer below it (recipe `$floor`,
// mirrors floor() of recipe_functions.py, std::floor semantics)
inline int floor(double value) {
    return static_cast<int>(std::floor(value));
}

// convert an int into a float (recipe `$float`, mirrors float() of
// recipe_functions.py; named to_float, `float` is a keyword in c++)
inline float_t to_float(double value) {
    return static_cast<float_t>(value);
}

// the larger of the two values (recipe `$max`, mirrors max() of
// recipe_functions.py). A template so an int and a float_t argument mix
// works (the result type is the type the comparison produces).
template<typename T, typename U>
inline auto max(T a, U b) -> decltype(a > b ? a : b) {
    return (a > b) ? a : b;
}

// the smaller of the two values (recipe `$min`, mirrors min() of
// recipe_functions.py)
template<typename T, typename U>
inline auto min(T a, U b) -> decltype(a < b ? a : b) {
    return (a < b) ? a : b;
}

}
