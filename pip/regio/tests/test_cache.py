"""Tests for `regio.cache.RegioCache`, the sparse regio cache.

Run with: python3 -m pytest pip/regio/tests -q
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'pip' / 'regio' / 'src'))

from regio.cache import RegioCache      # noqa: E402


def test_a_new_cache_has_no_ranges():
    assert RegioCache().region_ranges() == []

def test_ranges_are_the_regions_without_their_data():
    cache = RegioCache()
    cache.cache_write(0x100, b'\0' * 16)
    cache.cache_write(0x400, b'\xAA' * 8)
    # sorted by address, and touching regions are merged
    assert cache.region_ranges() == [(0x100, 16), (0x400, 8)]
    assert [(addr, len(data)) for addr, data in cache.regions()] == cache.region_ranges()

def test_ranges_follow_a_merge():
    cache = RegioCache()
    cache.cache_write(0x100, b'\0' * 16)
    cache.cache_write(0x110, b'\0' * 16)     # adjacent, merged in one region
    cache.cache_write(0x200, b'\0' * 4)
    assert cache.region_ranges() == [(0x100, 32), (0x200, 4)]

def test_ranges_do_not_give_what_was_never_written():
    cache = RegioCache()
    cache.cache_write(0x100, b'\0' * 16)
    # a read that is not inside one of the ranges raises, that is how a caller
    # (skmap) knows a region has nothing cached
    assert cache.cache_read(0x104, 8) == b'\0' * 8
    for addr, size in [(0x0F8, 8), (0x108, 16), (0x0F8, 24)]:
        with pytest.raises(ValueError):
            cache.cache_read(addr, size)


# --- region_parts: part of a range the cache holds ----------------------------

def test_parts_of_a_cache_without_data_are_empty():
    assert RegioCache().region_parts(0x100, 16) == []
    # a range of 0 B has nothing to take out of the cache
    cache = RegioCache()
    cache.cache_write(0x100, b'\0' * 16)
    assert cache.region_parts(0x100, 0) == []

def test_parts_are_the_bytes_of_a_range_and_nothing_more():
    cache = RegioCache()
    cache.cache_write(0x100, bytes(range(16)))
    # fully inside one region, one part, exactly the bytes asked for
    assert cache.region_parts(0x104, 4) == [(0x104, bytes(range(4, 8)))]
    # the whole region
    assert cache.region_parts(0x100, 16) == [(0x100, bytes(range(16)))]
    # more than the cache holds: only what is there comes back
    assert cache.region_parts(0x0F8, 16) == [(0x100, bytes(range(8)))]
    assert cache.region_parts(0x108, 16) == [(0x108, bytes(range(8, 16)))]

def test_parts_of_a_range_that_touches_several_regions():
    cache = RegioCache()
    cache.cache_write(0x100, b'\1' * 8)
    cache.cache_write(0x200, b'\2' * 8)
    cache.cache_write(0x300, b'\3' * 8)
    # one region on the left, one on the right and a whole one in between
    assert cache.region_parts(0x0F8, 0x118 - 0x0F8) == [(0x100, b'\1' * 8)]
    assert cache.region_parts(0x0F8, 0x308 - 0x0F8) == [(0x100, b'\1' * 8),
                                                        (0x200, b'\2' * 8),
                                                        (0x300, b'\3' * 8)]
    # the sizes of the parts add up to what the cache holds of the range, here
    # all of it: the three regions are completely inside the range
    parts = cache.region_parts(0x0F8, 0x308 - 0x0F8)
    assert sum(len(data) for _, data in parts) == 8 + 8 + 8

def test_parts_of_a_range_a_region_fully_covers():
    cache = RegioCache()
    cache.cache_write(0x100, b'\0' * 64)
    parts = cache.region_parts(0x110, 16)
    assert parts == [(0x110, b'\0' * 16)]
    # what cache_read gives for the same range is the same data
    assert parts == [(0x110, cache.cache_read(0x110, 16))]
