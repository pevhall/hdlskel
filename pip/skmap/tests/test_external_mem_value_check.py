"""Tests for the value width check of an `ExternalMemVec`.

An external mem element can be wider than the value it holds (a 12 bit value
in a 2 byte element), so a read masks the stored bytes to the value width
(`read_idx_uint_cached()`, like `RegVec`). A write has to check that same
width: without it a value that does not fit is stored and silently reads
back as another one (`0xF800` in a 12 bit mem reads back as `0x800`).

Run with: python3 -m pytest pip/skmap/tests -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

from skmap.basic_types import Acc, ValueType, ValueKind   # noqa: E402
from skmap.external_mem import ExternalMemVec             # noqa: E402


class NoDeviceRegio:
    """Enough of a Regio to build a mem, these tests only use the cache."""


def make_mem(kind : ValueKind, width : int, vec_len : int = 3) -> ExternalMemVec:
    value_type = ValueType(kind, width, vec_len)
    mem = ExternalMemVec(NoDeviceRegio(), 0, value_type.total_size, Acc.rw)
    mem.details('TESTMEM', value_type, Acc.rw, 'test mem')
    return mem


def test_sint_lane_sign_extends_from_the_value_width():
    mem = make_mem(ValueKind.sint, 12)
    assert mem.elem_size == 2  # a 12 bit value lives in a 16 bit element
    mem.write_idx_sint_cached(0, -8)
    mem.write_idx_sint_cached(1, 7)
    mem.write_idx_sint_cached(2, -1)
    assert [mem.read_idx_sint_cached(i) for i in range(3)] == [-8, 7, -1]
    # the stored bits are the bits of the value, masked to the width on a read
    assert mem.read_idx_uint_cached(0) == 0xFF8
    assert mem.read_idx_rich_str_cached(0) == '-8'


def test_value_fits_the_element_and_the_full_width_is_allowed():
    mem = make_mem(ValueKind.sint, 12)
    mem.check_value_fits_reg(-(1 << 11))  # -2048, the lowest 12 bit sint
    mem.check_value_fits_reg((1 << 11) - 1)  # 2047, the highest one
    mem.write_idx_sint_cached(0, -(1 << 11))
    assert mem.read_idx_sint_cached(0) == -(1 << 11)
    mem = make_mem(ValueKind.uint, 12)
    mem.write_idx_uint_cached(0, (1 << 12) - 1)  # 4095, the full 12 bit width
    assert mem.read_idx_uint_cached(0) == (1 << 12) - 1


def test_write_outside_the_value_width_raises():
    mem = make_mem(ValueKind.sint, 12)
    # the bits of -8 are not -8: a signed lane is written with its value
    for bad in (0xFF8, 2048, -2049):
        with pytest.raises(ValueError, match='does not fit'):
            mem.write_idx_sint_cached(0, bad)
        with pytest.raises(ValueError, match='does not fit'):
            mem.write_idx_uint_cached(0, bad)
    assert mem.read_idx_sint_cached(0) == 0  # nothing was stored


def test_write_that_a_read_would_mask_away_raises():
    mem = make_mem(ValueKind.uint, 12)
    # 2 bytes fit the element but not the value, they used to be stored and
    # masked away by the read (0x800 / 0xFFF read back from 0xF800 / 0xFFFF)
    for bad in (0x1000, 0xF800, 0xFFFF, -1):
        with pytest.raises(ValueError, match='does not fit'):
            mem.write_idx_uint_cached(0, bad)
    assert mem.read_idx_uint_cached(0) == 0


def test_bits_lane_is_checked_like_an_uint():
    mem = make_mem(ValueKind.bits, 12)
    mem.write_idx_uint_cached(0, (1 << 12) - 1)
    with pytest.raises(ValueError, match='does not fit'):
        mem.write_idx_uint_cached(0, 1 << 12)
    # a value that fits the value width never overflows the element either
    assert mem.read_idx_uint_cached(0) == (1 << 12) - 1


def test_a_value_that_fits_the_value_width_fits_the_element():
    mem = make_mem(ValueKind.uint, 8)  # 8 bit value in a 1 byte element
    assert mem.elem_size == 1
    mem.write_idx_uint_cached(0, 255)
    assert mem.read_idx_uint_cached(0) == 255
    with pytest.raises(ValueError, match='does not fit'):
        mem.write_idx_uint_cached(0, 256)
