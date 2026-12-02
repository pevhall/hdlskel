**HDLSkel — firmware designs controlled from software.**

HDLSkel describes the register map of an FPGA/ASIC design **once, in software**,
and generates everything around it: the VHDL register module that goes into the
design, and matching **Python** and **C++** drivers. Software talks to the
firmware through *regio*, a small register-I/O protocol over TCP (or through a
cache file), so the very same driver code runs against a simulator, a board, or a
captured snapshot of a run.

The project is in use and considered mature for its main path: recipe → generated
VHDL / Python / C++ → live simulation, FPGA hardware or cache file, watched by the
TUIs and the plot. See [Maturity](#maturity) for the parts still marked work in
progress.

MIT licensed, see [LICENSE](LICENSE).

## How it works

```
                    ┌───────────────────────── recipe (.toml) ──────────────────────┐
                    │  ipkg constants · k registers · var registers (acc, flags,    │
                    │  asserts, value checks / conversions) · external memories     │
                    └───────────────┬───────────────────────────────────────────────┘
                                    │ skmap code generators
              ┌─────────────────────┼──────────────────────┐
              ▼                     ▼                      ▼
   VHDL module (.vhd)      Python driver (.py)      C++ driver (.hpp/.cpp)
   in the design           skmap.Module subclass    hdlskel::skmap::Module
              └─────────────────────┼──────────────────────┘
                                    │  same id, version and recipe checksum
                                    ▼
      firmware  ◄── ramface (VHDL records) ◄── regio (TCP server / cache file)
                                                    ▲
                          software: python · c++ · TUIs · plot
```

A design is a **tree of modules** at fixed base addresses; software reads the
module head, resolves the 8-character id against the generated classes it has
imported and builds the tree from there. A checksum mismatch is refused: software
can never talk to a design whose map it was not generated for.

Two layers, and both are usable on their own:

| layer | contents |
|-------|----------|
| **regio** — raw byte read/write at a 32-bit address | `pip/regio` (async TCP client and servers, cache file, MTU chunking), `sw/lib/cpp/regio{,_tcp}`, firmware-side `ramface` interface (`fw/lib/vhdl/ramface`), `axi4_ramface_ctrler` bridge |
| **skmap** — typed register map on top of it | `pip/skmap` (modules, registers, flag bits, external memories, asserts, generators), `sw/lib/cpp/skmap`, `fw/lib/vhdl/skmap` |

## Register access codes

Every register and every external memory carries one access code, understood the
same way by the firmware, both runtimes and both TUIs:

| acc | meaning |
|-----|---------|
| `na` | no access, the address is not part of the map |
| `k`   | constant, hardwired in the firmware — read-only, never read back |
| `ro`  | read-only |
| `rc`  | **read-clear**: reading the register *is* the event handshake, writing zero clears it |
| `rw`  | read/write |
| `wt`  | **write-trigger**: a write is an event for the firmware — `<reg>_write_trigger()` reaches the device, `<reg>_write_cached()` only the software shadow copy |

Values come in the kinds `u` (unsigned), `s` (signed), `x` (raw bits), `c`
(char), `b` (a flag register of named bits, with vectors of bits); registers can
be vectors, can carry an assert level (`debug` … `fatal`) and a `v_check`
expression / `v_convert_wr` / `v_convert_rd` conversion — so a temperature
register can be *written* as `23.5` and *read* as `23.5` while the hardware holds
a scaled 16-bit integer whose scale is itself a constant register of the module.

## A recipe

```toml
name      = "recipe_test_bench_module"
sw_module = "RecipeTestBenchModule"
fw_module = "recipe_test_bench_module"
id        = "TBRecip"
version   = 1

ipkg = [ {name = "INT_2", value = 2}, {name = "INT_16", value = "{INT_2*8}"} ]

k = [
  {name = "RO_LEN",  t = "u8", desc = "RO length"},
  {name = "RW_MULT", t = "u8", desc = "RW multiple"},
]

var = [
  {name = "ctrl_flags", t = "b", acc = "rw", desc = "control flags", flags = [
     {name = "ctrl_enable", bit = 0,  desc = "enable"},
     {name = "ctrl_mode",   bit = 8,  desc = "mode"},
     {name = "ctrl_lane",   bit = 16, desc = "per lane", vec_len = 5},
  ]},
  {name = "regs_rw", t = "[{RO_LEN}]s8", acc = "rw", desc = "RW registers", v_type = "f", v_convert_wr = "{ v * 10 }", v_check = "{ (v >= -100) && (v <= 100) }"},
  {name = "temp", t = "s16", acc = "ro", desc = "temperature", v_type = "f", v_convert_rd = "{ v / RW_MULT }", ass = "warn"},
  {name = "events", t = "b", acc = "rc", desc = "events", flags = [
     {name = "ev_done", ass = "error", desc = "job done"},
  ]},
]

mem = [ {name = "dmem", t = "[256]u32", acc = "rw", desc = "data", fw_depth = "256", fw_width = "32", fw_latency = "1"} ]
```

(A TOML entry is one line — only the nested `flags = [...]` may wrap.)

`{...}` is the recipe expression language (constants, `k` registers and the
built-ins `$cdiv`, `$clog2`, `$round`, `$ceil`, `$floor`, `$float`); it is
evaluated once and rendered into Python, C++, VHDL and SystemVerilog, so an
equation exists in exactly one place.

Generate everything from it:

```bash
python3 pip/skmap/src/generate_vhdl.py recipe.toml recipe.vhd   # the firmware entity
python3 pip/skmap/src/generate_sv.py   recipe.toml recipe.sv    # the SystemVerilog twin
python3 pip/skmap/src/generate_py.py   recipe.toml recipe.py    # the python driver
python3 pip/skmap/src/generate_cpp.py  recipe.toml recipe.hpp recipe.cpp
```

Use the driver:

```python
import asyncio
import regio.tcp_client                         # the regio TCP client
import skmap
import recipe                                   # registers RecipeTestBenchModule

async def main():
    rio = regio.tcp_client.RegioTcpClient("127.0.0.1", 0x9AB0)   # or a cache file
    module = await skmap.make_module(rio, 0)
    await module.make_tree()                    # the whole design, by address
    await module.read_all()                     # one bus read of the whole module

    await module.temp_read()                    # a real device read …
    print(module.temp_read_cached())            # … and the converted value, e.g. 23.5
    await module.regs_rw_write([1.0, 2.5, -4.0])            # user values, converted
    await module.ctrl_enable_write(True)                    # one bit of a flag register
    print(module.ev_done_read_cached())                     # an rc flag

asyncio.run(main())
```

The generated API of every asset is `<name>_inst` (the `Reg` / `RFlag` /
`RegVec` object), `<name>_read()` / `<name>_write(v)` (device I/O, `await`) and
`<name>_read_cached()` / `<name>_write_cached(v)` (the shadow copy, synchronous),
plus `_raw` variants next to the converted ones and `_idx` variants for a vector
lane.

The C++ side mirrors it (`hdlskel::skmap::Module`, `Reg`, `RegVec`, `ExternalMem`,
the same `*_cached` / device split), and the two CLIs (`sw/build/app/skmap`,
`sw/build/app/regio_op`) offer the same map, tree, assert and cache-file
operations from a shell.

## Components

| component | what it is | docs |
|-----------|------------|------|
| `pip/skmap` | the register-map library and the code generators | this README, `pip/skmap/tests/` |
| `pip/regio` | raw register I/O: async TCP client/servers, cache file, CLIs | `pip/regio/tests/` |
| `pip/skmap_ui` | Textual TUI over a real module tree: module tree, register map, assert log, periodic update, step keys, embedded regio tab | [README](pip/skmap_ui/README.md) |
| `pip/regio_ui` | Textual TUI proxy that logs **every** regio operation between a device and its clients, and can inject new ones | [README](pip/regio_ui/README.md) |
| `pip/skmap_plot_regs` | pyqtgraph plot of registers / vector lanes against time | [README](pip/skmap_plot_regs/README.md) |
| `fw/lib/vhdl` | the firmware library: `ramface`, `skmap_module`, packages, AXI4 bridge | `hdldepends.toml` |
| `sw/lib/cpp` | the C++ runtimes and the `skmap` / `regio_op` apps | `sw/test/` |
| `fw/tb`, `sw/test`, `pip/*/tests`, `test/data` | cocotb test benches, hermetic app regressions, captured register images | `agent.md` |

## Install

```bash
# python (regio and skmap first: the tools depend on them)
pip install -e pip/regio -e pip/skmap
pip install -e pip/regio_ui -e pip/skmap_ui -e pip/skmap_plot_regs

# c++ apps and libraries (meson; CMakeLists.txt are provided as well)
meson setup sw/build && meson compile -C sw/build
```

Firmware simulation needs [nvc](https://github.com/nickg/nvc) and `cocotb`, plus
the sibling tools `hdldepends` (dependency analysis of the VHDL) and
`hdlworkflow` (running the simulators); both are pip-installable and used by the
`run.py` of every test bench.

## Try it

```bash
# the TUI on its built-in demo SoC (no hardware, no simulation)
skmap-ui

# a real design: the simulated module tree, served over regio TCP
python3 fw/tb/vhdl/skmap/tb_py_skmap_tree/run.py -s       # build + simulate + regio server
cd pip/skmap_ui/demo && bash demo_skmap_tree_sim.sh  # or demo_skmap_tree_file.sh (cache)

# register map of a live device / of a captured file
sw/build/app/skmap/skmap -i 127.0.0.1 -p 0x9AB0 -t -m
sw/build/app/skmap/skmap --load-cache-file test/data/test_recipe.skmap -m -s

# plot a register while editing it in the TUI
cd pip/skmap_plot_regs/demo && bash demo_skmap_plot_regs_sim_cli.sh
```

Everything runs headless too (`skmap-ui --smoke`), which is how the demos are
used as regression tests.

## Where the names come from

| name | meaning |
|------|---------|
| **hdlskel** | HDL skeleton: the register map and its plumbing are generated, the design is written around it |
| **skmap** | skeleton **map**: the register-map format, its firmware module and its generators |
| **regio** | **reg**ister **io**: the byte-level read/write protocol below skmap |
| **ramface** | the firmware-side RAM interface (request / reply records) regio is served from |
| **recipe** | the `.toml` description of a module — the single source of the generated code |
| **skelregi / `.skmap`** | a regio cache file: the state of a design, readable and writable without hardware |

## Versions

The skmap format version lives in one place,
`pip/skmap/src/skmap/basic_types.py` (`SKMAP_VER_MAJOR/MINOR/PATCH`, currently
`v1.1.3`); the C++ `version.hpp`, the generated modules and the firmware head all
derive from it. The tool packages have their own release versions (`skmap-ui`,
`regio-ui`, `skmap-plot-regs`).

## Maturity

Stable and in use: the recipe format and its code generators (VHDL, Python, C++),
the skmap module head and tree traversal, the register access codes and the
`*_cached` / device split, the regio protocol (TCP and cache file), both runtimes
(Python, C++), the `skmap` / `regio_op` CLIs, `skmap_ui`, `skmap_plot_regs`, the
VHDL `ramface` / `skmap_module` library, and the cocotb test benches that serve a
design over TCP.

Work in progress — present, but not yet part of the supported path:

- `fw/lib/sv` / `fw/tb/sv`: SystemVerilog port of `ramface` and `skmap_module`
  (register banks only, no external-memory path yet); VHDL is the reference.
- `axi4_ramface_ctrler` and `axi4_pkg`: the AXI4 front end, covered by its own
  test bench only.
- `regio_ui`: intended as a debug tool; still marked draft.

Contributions, issues and forks welcome. See [agent.md](agent.md) for the
conventions, the commands and the test matrix to run after a change.
