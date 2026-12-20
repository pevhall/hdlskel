# Example: a module from recipe to simulation

A quick tour of the tool flow: one small recipe, the generated design and
Python driver, and a cocotb test bench that runs the two together. The
firmware is generated for **VHDL and SystemVerilog from the same recipe** —
twin modules, same head, same addresses, same recipe checksum — and the same
test drives either; the VHDL path is shown step by step and the SystemVerilog
twin gets its own section below. Everything here is checked against the
repository; the test bench of
`fw/tb/vhdl/skmap/tb_py_skmap_module_recipe` (and its verilated twin in
`fw/tb/sv/skmap/tb_py_skmap_module_recipe`) is the big brother of this with a
register of every kind.

```
 example_module.toml ──generate──► skmap_example.vhd    (firmware VHDL, the design)
                          │        skmap_example.sv    (firmware SystemVerilog twin)
                          └───────► example_module.py  (software, register access)
                                              │
                        cocotb test drives the design's ramface,
                        the python module reads and writes the registers
```

The tools need python (with `cocotb`) and a simulator, [nvc] for VHDL and
[Verilator](https://www.veripool.org/verilator/) for SystemVerilog; the `skmap`
and `regio` packages run from the source tree, no install needed.

## 1. The recipe

One file describes the module: `example_module.toml`.

```toml
name    = "example_module"   # used for file name prefixes
sw_module = "ExampleModule"  # the python class
fw_module = "example_module" # the vhdl entity / sv module
id      = "EXAMPLE"          # up to 8 chars, the head id of the design
version = 1

k = [
  {name = "LEN", t = "u8", desc = "Number of data lanes"},
]

var = [
  {name = "ctrl",   t = "u8", acc = "rw", desc = "Control byte", fw_init = 1},
  {name = "status", t = "u8", acc = "ro", desc = "Status byte"},
  {name = "data",   t = "[{LEN}]u16", acc = "rw", desc = "Data lanes"},
  {name = "flags",  t = "b", acc = "rw", desc = "Flag bits", flags = [
    {name = "enable", bit = 0, desc = "Enable"},
    {name = "mode",   bit = 1, desc = "Mode"},
  ]},
]
```

`k` registers are compile-time constants (generics in the firmware, read-only
properties in software), `var` registers live at fixed addresses of the
register map. `{LEN}` is a recipe expression, the vector length of `data` is
the value of the `LEN` generic; `acc` is the access: `rw`, `ro` (hardware to
software), `rc` (read clear) and `wt` (write trigger).

## 2. Generate design and driver

```bash
# the vhdl entity, with its own port for every flag and reg value
python3 <hdlskel>/pip/skmap/src/generate_vhdl.py example_module.toml skmap_example.vhd
# the system verilog twin of that entity (same map, flat logic vectors)
python3 <hdlskel>/pip/skmap/src/generate_sv.py  example_module.toml skmap_example.sv
# the python module class with the typed read / write functions
python3 <hdlskel>/pip/skmap/src/generate_py.py  example_module.toml example_module.py
```

`<hdlskel>` is the checkout of this repository. There are also twins for
C++ (`generate_cpp.py`, one header per module) and `generate_all_hpp.py` for a
whole tree of recipes.

The VHDL entity gets a generic per recipe value the instance has to set
(`BASE_ADDR`, the `RAMFACE_*` geometry and `LEN`), the clock, the `ramface_*`
slave interface and one port per register and flag (`ctrl_o`, `status_i`,
`enable_o`, …). The SystemVerilog module is the same with parameters instead
of generics, the `Ramface` struct types of `sksv_ramface_pkg` instead of the
ramface record ports, and flat packed vectors instead of arrays (see
[SystemVerilog twin](#6-systemverilog-twin-of-this-example) below).

## 3. The test bench directory

The same layout the test benches of the repo use, three symlinks so the
simulation's python finds the packages without an install:

```
example/
├── hdldepends.toml       # which vhdl files make up the design
├── example_module.toml   # the recipe
├── skmap_example.vhd     # generated
├── example_module.py     # generated
├── run.py                # generate, compile, simulate
├── test_example_module.py# the cocotb test
├── skmap  -> <hdlskel>/pip/skmap/src/skmap
├── regio  -> <hdlskel>/pip/regio/src/regio
└── tbskel -> <hdlskel>/fw/pip/tbskel/src/tbskel
```

(The SystemVerilog twin of §6 adds `skmap_example.sv`, the cocotb top and a
shim to this directory; recipe, test and python driver are shared.)

`hdldepends.toml` lists the design; the generated file is compiled into the
`hdlskel` library together with the register library (relative paths resolve
from the directory of the toml):

```toml
vhdl_files_glob = { 'hdlskel' = [ '<hdlskel>/fw/lib/vhdl/*.vhd',
                                  '<hdlskel>/fw/lib/vhdl/*/*.vhd',
                                  './skmap_example.vhd' ] }
```

`run.py` regenerates the two files from the recipe, analyses the design with
`hdldepends` and runs the test with the cocotb runner:

```python
from pathlib import Path
from tbskel.cocotb_run import parse_run_args, run_cocotb

args = parse_run_args("skmap example module", sim_default="nvc")
script_dir = Path(__file__).resolve().parent

run_cocotb(
    script_dir    = script_dir,
    test_module   = 'test_example_module',
    args          = args,
    lookup_config = script_dir/'hdldepends.toml',
    top_entity    = 'example_module',
    generics      = { "BASE_ADDR"      : 0,
                      "RAMFACE_ADDR_W" : 12,
                      "RAMFACE_DATA_W" : 32,
                      "LEN"            : 4 },
)
```

## 4. The test

`skmap.make_module()` reads the head the design reports at its base address,
finds the matching recipe and returns the generated class bound to the
register face of the simulation:

```python
import cocotb
import tbskel.ramface
import skmap
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

@cocotb.test()
async def test_example_module(dut):
    dut.ramface_ce_i.value = 1
    dut.status_i.value     = 0x2A
    cocotb.start_soon(Clock(dut.clk_i, 1, unit="ns").start())

    # the register face of the design, driven as a byte master
    ramface_ctrl = tbskel.ramface.make_RamfaceCtrlBytes_default_ports(dut)
    await RisingEdge(dut.clk_i)

    # reads the head of the design, builds ExampleModule behind it
    module = await skmap.make_module(ramface_ctrl, 0)
    module.print_reg_map_cached()

    # k register (the LEN generic) and the read-only input driven by the tb
    assert module.LEN == 4
    assert await module.status_read() == 0x2A

    # rw register, written by the test, read back from the design
    assert await module.ctrl_read() == 1      # fw_init = 1
    await module.ctrl_write(0x55)
    assert await module.ctrl_read() == 0x55
    assert dut.ctrl_o.value == 0x55

    # vector register, all lanes at once and one lane at a time
    await module.data_write([1, 2, 3, 4])
    assert await module.data_read() == [1, 2, 3, 4]
    await module.data_write_idx(2, 300)
    assert await module.data_read_idx(2) == 300

    # flags, one bit at a time
    await module.enable_write(True)
    await module.mode_write(True)
    assert await module.enable_read() == True
    await module.flags_update_cache()
    assert module.mode_read_cached() == True
```

## 5. Run it

```bash
cd example
python3 run.py            # nvc, pass --sim verilator for sv work, -g NAME=VALUE
```

The generated map prints straight from the design:

```
┌ Addr ┬────── T ┬ Acc ┬ Name   ┬ Value ┬ Description ────────────────┐
│ 0x10 │      u8 │ k   │ LEN    │     4 │ Number of data lanes        │
│ 0x14 │      u8 │ rw  │ ctrl   │     1 │ Control byte                │
│ 0x15 │      u8 │ ro  │ status │    42 │ Status byte                 │
│ 0x16 │ [4]u16  │ rw  │ data   │  [0…] │ Data lanes                  │
│ 0x1e │      b2 │ rw  │ flags  │  0b00 │ Flag bits                   │
└──────────────────────────────────────────────────────────────────────┘
```

## 6. SystemVerilog twin of this example

The design language is a choice, not a fork of the flow: the recipe, the
python driver, the test file and the addresses stay byte-for-byte the same,
only the compiled files and the simulator change. Every test bench of the
repository has a twin under `fw/tb/sv` that runs the *same python test*
(a symlink) on the verilated design.

Two things differ, both only in the test bench, not in the test:

* A verilated packed struct has no children for cocotb to walk into, so an SV
  test bench adds a small **cocotb top**, a wrapper that exposes the ramface
  as plain signals, and a small **python shim** that registers record-like
  views on them (`dut.ramface_rqst_i.addr` → `ramface_rqst_addr_i`). The views
  and the integer view of the parameters come from `tbskel/sv_dut.py`, so the
  shim is only a table of names.
* Verilog knows no libraries, `run_cocotb` gets `lib = None` and
  `sim_default = "verilator"`, and the parameter `RAMFACE_LATENCY` (which
  `tbskel.ramface` reads from the dut) is a parameter of the cocotb top.

For the example, add `tb_skmap_example_cocotb_top.sv` — the wrapper holding
the generated module, the twin of the recipe twin top
`fw/tb/sv/skmap/tb_py_skmap_module_recipe/tb_skmap_recipe_cocotb_top.sv`:

```systemverilog
module tb_skmap_example_cocotb_top
  import sksv_basic_pkg::*;
  import sksv_ramface_pkg::*;
  import sksv_skmap_pkg::*; #(
  parameter int unsigned BASE_ADDR       = 0,
  parameter int unsigned RAMFACE_ADDR_W  = 12,
  parameter int unsigned RAMFACE_DATA_W  = 32,
  parameter int unsigned RAMFACE_WREN_W  = RAMFACE_DATA_W/8,
  // the value tbskel.ramface reads from the dut, the module latency without
  // external memories, the same expression the generated module carries as its
  // RAMFACE_LATENCY default (replica of skhd_skmap_module_ipkg.get_RAMFACE_LATENCY,
  // two reply sources: the register bank and the empty-memory dummy)
  parameter int unsigned RAMFACE_LATENCY = sksv_ramface_pkg::RAMFACE_REGS_LATENCY
      + sksv_ramface_pkg::ramface_rply_combine_get_latency(2),
  parameter int unsigned LEN             = 0
) (
  input  wire logic clk_i,
  input  wire logic ramface_ce_i,
  // the plain signal view of the ramface records of the vhdl dut, the python
  // shim below registers them back as dut.ramface_rqst_i / dut.ramface_rply_o
  input  wire logic                      ramface_rqst_vld_i,
  input  wire logic [RAMFACE_ADDR_W-1:0] ramface_rqst_addr_i,
  input  wire logic [RAMFACE_WREN_W-1:0] ramface_rqst_wren_i,
  input  wire logic [RAMFACE_DATA_W-1:0] ramface_rqst_data_i,
  output logic                           ramface_rply_vld_o,
  output logic                           ramface_rply_error_o,
  output logic [RAMFACE_DATA_W-1:0]      ramface_rply_data_o,
  // the design side, the signals the test drives and samples
  input  wire logic [8-1:0]  status_i,
  output logic [8-1:0]       ctrl_o,
  output logic [LEN-1:0][16-1:0] data_o,
  output logic               enable_o,
  output logic               mode_o
);
  typedef Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W, RAMFACE_WREN_W)::rqst_t ramface_rqst_t;
  typedef Ramface #(RAMFACE_DATA_W)::rply_t                                 ramface_rply_t;
  ramface_rqst_t ramface_rqst;
  ramface_rply_t ramface_rply;

  // no pipeline stage anywhere: tbskel.cocotb_run runs the verilated simulation
  // with COCOTB_TRUST_INERTIAL_WRITES=0, a write of the test lands in the time
  // step it is issued in and the module sees the same cycle as in vhdl
  always_comb begin
    ramface_rqst.vld  = ramface_rqst_vld_i;
    ramface_rqst.addr = ramface_rqst_addr_i;
    ramface_rqst.wren = ramface_rqst_wren_i;
    ramface_rqst.data = ramface_rqst_data_i;
  end

  example_module #(
    .BASE_ADDR (BASE_ADDR), .RAMFACE_ADDR_W (RAMFACE_ADDR_W),
    .RAMFACE_DATA_W (RAMFACE_DATA_W), .RAMFACE_WREN_W (RAMFACE_WREN_W),
    .RAMFACE_LATENCY (RAMFACE_LATENCY), .LEN (LEN)
  ) i_example_module (
    .clk_i (clk_i), .ramface_ce_i (ramface_ce_i),
    .ramface_rqst_i (ramface_rqst), .ramface_rply_o (ramface_rply),
    .status_i (status_i), .ctrl_o (ctrl_o), .data_o (data_o),
    .enable_o (enable_o), .mode_o (mode_o)
  );

  assign ramface_rply_vld_o   = ramface_rply.vld;
  assign ramface_rply_error_o = ramface_rply.fail;
  assign ramface_rply_data_o  = ramface_rply.data;
endmodule
```

and the shim `example_module.py` — `run.py` regenerates the driver as
`example_module_autogen.py`, the shim registers the views and re-exports the
class under the name the test imports. `test_example_module.py` does not
change by one line:

```python
from tbskel.sv_dut import vhdl_like_dut

vhdl_like_dut(
    views = {
        "ramface_ce_i"   : "ramface_ce_i",
        "ramface_rqst_i" : { "en"   : "ramface_rqst_vld_i",
                             "addr" : "ramface_rqst_addr_i",
                             "wren" : "ramface_rqst_wren_i",
                             "data" : "ramface_rqst_data_i" },
        "ramface_rply_o" : { "en"   : "ramface_rply_vld_o",
                             "fail" : "ramface_rply_error_o",
                             "data" : "ramface_rply_data_o" },
    },
    int_params = ("LEN", "RAMFACE_LATENCY"),
)

from example_module_autogen import ExampleModule  # noqa: F401
```

`hdldepends.toml` lists SV files instead of VHDL ones (and a `sub` on the
repository toml keeps the VHDL library as the single source of truth without
compiling it), and `run.py` asks for the other simulator and library:

```toml
sub = '<hdlskel>/hdldepends.toml'
verilog_files = { 'work' = [ './skmap_example.sv', './tb_skmap_example_cocotb_top.sv' ] }
top_entity = { 'work' = 'tb_skmap_example_cocotb_top' }
```

```python
args = parse_run_args("skmap example module (sv)", sim_default="verilator")
run_cocotb(..., lookup_config = script_dir/'hdldepends.toml',
           lib = None,          # verilog has no libraries, work is the default
           generics = { ... },  # the same values as the vhdl run
           verilator_trace_depth = 4)   # see the note in tbskel/cocotb_run.py
```

For the design itself: the SV module carries the same head in the same
addresses (both firmware languages are verified by the same python tests of
the VHDL twins), its units are the `sksv_` prefixed library
(`fw/lib/sv`: `sksv_basic_pkg`, `sksv_ramface_*`, `sksv_skmap_module`), and
vector registers leave as flat packed vectors (`data_o` above is
`[LEN-1:0][16-1:0]`); unpacked lane arrays appear only in test bench tops
where the vhdl test indexes lanes. Two conventions to know: verilator 5.020
hands a `-G` value as a 32 bit constant, so 1 bit parameters keep the default
of the top, and latencies are never hardcoded (the top works them out of the
package latencies, like the `RAMFACE_LATENCY` generic of the vhdl top does).

## 7. The same module without the design

The python side only needs an object with `dev_read` / `dev_write` (a
`regio.Regio`), so a module can also be tested with pure software: any of

- `regio.tcp_client.RegioTcpClient` — a device or an `nvc` simulation served
  over TCP (`test/data/test_recipe.skmap` is such a capture, load it with
  `skmap --load-cache-file` from `pip/skmap/src/skmap/cli_utils.py`),
- `regio.cache.RegioCache` — the saved register map of a device or simulation,
- a handful of lines of a memory dict, the `MemRegio` of
  `pip/skmap_ui/src/skmap_ui/demo.py`.

The GUIs `regio_ui` (raw address space) and `skmap_ui` (register tree) attach
to the same objects.

## Register API quick reference

The generated class has, for every register `name` (python; the C++ library
mirrors it, see `sw/lib/cpp/skmap`):

| Register kind        | read                    | write                       |
|----------------------|-------------------------|-----------------------------|
| `ro` / `rw` scalar   | `await name_read()`     | `await name_write(v)`       |
| vector               | `await name_read_idx(i)` / `await name_read()` | `await name_write_idx(i, v)` / `await name_write(list)` |
| flags register `f`   | `await bit_read()`, `await f_update_cache()` | `await bit_write(b)`, `await f_write_cache()` |
| `rc` (read clear)    | the read clears in hardware | `await name_write_zero()` |
| `wt` (write trigger) | —                       | `await name_write_trigger(v)` |
| k constant           | `module.NAME` (property)| —                           |

Every function also has a `_cached` variant that works on the module's local
cache with no bus traffic (`name_read_cached()`, `name_write_cached(v)`), the
whole module with `read_all()` / `write_all_cached()`. Float (`v_type = "f"`)
registers use their `v_convert` scale, they read and write `float` values.

## Next

Zynq integration (embedding a generated module in a block design, the
processing-system side of the ramface) will be added here later. Until then
the `fw/tb/vhdl/skmap` and `fw/tb/sv/skmap` test benches — twins running the
same python tests on nvc and Verilator — show the design in a full system,
and the `test/` scripts regenerate every artifact of the repo from its
recipe.

[nvc]: https://github.com/nickg/nvc
