"""The ipkg constants of a generated module belong to the class, not to an
instance.

The python generator makes them with the `@skmap.classproperty` decorator of
skmap.basic (a property of the class, `def NAME(cls)`), an ipkg value that
reads another ipkg constant does it through `cls`. The generated value can
therefore be evaluated without an instance, `Module.NAME`.

The c++ generator makes the same constants `static` (the value of an ipkg
constant is known at compile time, it does not need an object), the value
expression finds the other ipkg constants by their (static) name, an `obj.NAME()`
call of a user keeps working.

Run with: python3 -m pytest pip/skmap/tests -q
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'pip' / 'skmap' / 'src'))

import skmap  # noqa: E402

SKMAP_INCLUDE = ROOT / 'sw' / 'lib' / 'cpp' / 'skmap' / 'include'
REGIO_INCLUDE = ROOT / 'sw' / 'lib' / 'cpp' / 'regio' / 'include'

RECIPE = """
name = "ipkg_const_module"
sw_module = "IpkgConstModule"
fw_module = "ipkg_const_module"
id = "TIpkg"
version = 1

ipkg = [
  {name = "INT_2",   value = 2 },
  {name = "INT_11",  value = 11 },
  {name = "INT_33",  value = "{INT_11*3}" },                       # an ipkg of an ipkg
  {name = "INT_C",   value = "{$clog2(INT_33)}" },                 # a built-in over an ipkg
  {name = "STR",     value = "CONST" },                            # a char vector
]

k = []

var = [
  {name = "v", t = "u{INT_11}", acc = "rw", desc = "width from an ipkg constant"},
]
"""


def gen(tmp_path):
    recipe = tmp_path / 'ipkg_const_module.toml'
    recipe.write_text(RECIPE)
    py = tmp_path / 'ipkg_const_module.py'
    skmap.generate_py_module(recipe, py)
    hpp = tmp_path / 'ipkg_const_module.hpp'
    cpp = tmp_path / 'ipkg_const_module.cpp'
    skmap.generate_cpp_module(recipe, hpp, cpp)
    return py, hpp, cpp


# ------------------------------------------------------------------- python


def test_the_ipkg_constants_are_classproperties(tmp_path):
    """Every ipkg constant is a @skmap.classproperty of cls, not a property of
    self (a value owned by the class)."""
    py, _, _ = gen(tmp_path)
    src = py.read_text()
    assert '@skmap.classproperty\n    def INT_11(cls) -> int:' in src
    assert '@skmap.classproperty\n    def STR(cls) -> str:' in src
    # a k register stays an instance value (it is read from the module), the
    # ipkg constant is not
    assert 'def INT_11(self)' not in src


def test_an_ipkg_value_reads_the_other_constants_through_cls(tmp_path):
    """The getter is a classmethod-like function without a self, its equation
    reads the other ipkg constants through cls."""
    py, _, _ = gen(tmp_path)
    src = py.read_text()
    assert 'return (cls.INT_11 * 3)' in src
    assert 'skmap.recipe_functions.clog2(cls.INT_33)' in src
    assert 'self.INT_11 * 3' not in src


def test_the_ipkg_constants_evaluate_on_the_class(tmp_path):
    """The point of the change: the constants answer without an instance."""
    py, _, _ = gen(tmp_path)
    sys.path.insert(0, str(py.parent))
    try:
        import importlib
        mod = importlib.import_module(py.stem)
        cls = mod.IpkgConstModule
        assert cls.INT_2 == 2
        assert cls.INT_11 == 11
        assert cls.INT_33 == 33
        assert cls.INT_C == 6          # $clog2(33)
        assert cls.STR == "CONST"
        # an instance access keeps working (the descriptor handles it)
        assert cls.__dict__['INT_11'].__get__(None, cls) == 11
    finally:
        sys.path.pop(0)


# ------------------------------------------------------------------------ c++


def compile_cpp(hpp : Path, cpp : Path):
    compiler = shutil.which('g++') or shutil.which('clang++')
    cmd = [compiler, '-std=c++20', '-Wall', '-Wextra', '-fsyntax-only',
           f'-I{SKMAP_INCLUDE}', f'-I{REGIO_INCLUDE}', f'-I{hpp.parent}', str(cpp)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    out = res.stdout + res.stderr
    assert res.returncode == 0, f'{" ".join(cmd)} failed with {res.returncode}:\n{out}'


def test_the_ipkg_constants_are_static(tmp_path):
    """Every ipkg constant is a static method (no object needed), a k register
    stays a non-static member function (its value is the value of the module)."""
    _, hpp, cpp = gen(tmp_path)
    src = hpp.read_text()
    assert 'static int INT_11() { return 11; }' in src
    assert 'static int INT_33() { return (INT_11() * 3); }' in src          # reads the other static by name
    assert 'static std::string STR() { return "CONST"; }' in src
    assert 'int INT_11() const' not in src


def test_the_static_ipkg_constants_compile(tmp_path):
    """The static methods compile against the c++ runtime (a value expression
    of a static method can not read a k register, the generator refuses that)."""
    if shutil.which('g++') is None and shutil.which('clang++') is None:
        pytest.skip('no c++ compiler')
    if not SKMAP_INCLUDE.is_dir() or not REGIO_INCLUDE.is_dir():
        pytest.skip(f'c++ library headers not found ({SKMAP_INCLUDE})')
    _, hpp, cpp = gen(tmp_path)
    compile_cpp(hpp, cpp)
