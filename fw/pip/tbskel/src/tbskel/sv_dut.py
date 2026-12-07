"""Make a verilated top look like the vhdl dut a cocotb test is written for.

The test bench of a `tb_py_` directory is written once, on the vhdl dut, and the
system verilog twin of the test bench runs the same file on the verilated model.
A verilated model is not the vhdl dut, two things of it stand in the way, both
undone here:

  * record ports: the vhdl dut has record ports (ramface_rqst_i and friends) and
    cocotb walks into them (dut.ramface_rqst_i.addr). A verilated packed struct
    has no children, so the system verilog tops of the repository expose the bus
    as plain signals (ramface_rqst_addr_i and friends), and a test bench registers
    the record like views of its top with `vhdl_like_dut` below: every field of a
    record maps to one of those plain signals
  * parameters: the test and tbskel use the parameters of the dut as integers
    (`module.RAMFACE_LATENCY.value` in a range()), a verilated parameter is a
    32 bit logic vector while the handle of a vhdl generic hands out an int, so
    the names registered here are proxied to return one

The clock of a verilated simulation also starts differently: cocotb's clock
drives the first level (1) before any RisingEdge trigger is registered, so the
edge of time 0 is never observed and every bus cycle of the test runs one edge
later than on nvc (where the edge of time 0 is delivered). The Clock.start patch
below starts the clock low, which moves the first rising edge to half a period,
where it is always observed: the edges the test sees are then the ones of the
vhdl simulation and the bus latency counts the same cycles on both.

A test bench imports this module (the tbskel symlink of its directory) from the
python module the test imports, and registers its own maps there, see
fw/tb/sv/skmap/tb_py_skmap_module_recipe/recipe_test_bench_module.py.
"""

import cocotb
import cocotb.handle as _ch
import cocotb.clock as _clock

# the maps of the test bench that registered itself, see vhdl_like_dut:
#   * a record name with a string value  : an alias of one plain signal
#   * a record name with a dict value    : the record, every field a plain signal
#   * a name in _INT_PARAMS              : a parameter to hand out as an int
_VIEWS      : dict = {}
_INT_PARAMS : frozenset = frozenset()


class RecordView:
    """record like access to the plain signals of a verilated top (a field
    access returns the cocotb handle of the mapped signal, so .value reads and
    writes, len() and comparisons are the ones of the real signal)"""

    def __init__(self, top, fields : dict):
        self.__dict__["_top"]    = top
        self.__dict__["_fields"] = fields

    def __getattr__(self, field : str):
        try:
            signal_name = self._fields[field]
        except KeyError:
            raise AttributeError(f"the record has no field {field!r}") from None
        return getattr(self._top, signal_name)

    def __repr__(self):
        return f"RecordView({list(self._fields)})"


class IntParam:
    """integer view of a verilated parameter (what the handle of a vhdl generic
    is in the vhdl test bench), everything else is forwarded to the real
    handle"""

    def __init__(self, handle):
        self.__dict__["_handle"] = handle

    @property
    def value(self):
        return int(self._handle.value)

    def __getattr__(self, name):
        return getattr(self.__dict__["_handle"], name)

    def __repr__(self):
        return f"IntParam({self.value})"


def _clock_start_low(self, start_high = False, **kwargs):
    return _ORIG_CLOCK_START(self, start_high = start_high, **kwargs)

_ORIG_CLOCK_START = _clock.Clock.start
_clock.Clock.start = _clock_start_low


def _get_with_records(self, key, discovery_method = _ch.GPIDiscovery.AUTO):
    handle = _ORIG_GET(self, key, discovery_method)

    if self is cocotb.top and isinstance(key, str):
        # a parameter of the verilated model, for the test an integer
        if handle is not None and key in _INT_PARAMS:
            return IntParam(handle)

        # a record (dict) or an alias (str) of a plain signal of the top. The
        # alias of a registered parameter is an integer as well, the vhdl dut
        # has the name as a generic
        if handle is None and key in _VIEWS:
            view = _VIEWS[key]
            if isinstance(view, str):
                alias = getattr(self, view)
                return IntParam(alias) if key in _INT_PARAMS else alias
            return RecordView(self, view)

    return handle

_ORIG_GET = _ch._HierarchyObjectBase._get
_ch._HierarchyObjectBase._get = _get_with_records


def vhdl_like_dut(views : dict, int_params = ()):
    """Register the records and the integer parameters of the top of this test
    bench (see the module comment), called by the python module the test of the
    test bench imports"""

    global _VIEWS, _INT_PARAMS

    _VIEWS      = {**_VIEWS, **views}
    _INT_PARAMS = frozenset(_INT_PARAMS | set(int_params))
