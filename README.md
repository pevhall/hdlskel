**HDLSkel — HDL Skeleton — Give your FPGA project Good Bones.**

*The primary focus of this repo is a feature rich, flexible and intuitive way to
control FPGA projects from software.*

HDLSkel describes the register map of an FPGA/ASIC design **once, in software**,
and generates everything around it: the VHDL (and SystemVerilog) register module
that goes into the design, and matching **Python** and **C++** drivers. Software
talks to the firmware through *regio*, a small register-I/O protocol over TCP (or
through a cache file), so the very same driver code runs against a simulator, a
board, or a captured snapshot of a run.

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
   VHDL / SystemVerilog     Python driver (.py)      C++ driver (.hpp/.cpp)
   module in the design     skmap.Module subclass    hdlskel::skmap::Module
   (same addresses, twin)           │                      │
              └─────────────────────┼──────────────────────┘
                                    │  same id, version and recipe checksum
                                    ▼
      firmware  ◄── ramface (vhdl & sv) ◄── regio (TCP server / cache file)
                                                     ▲
                          software: python · c++ · TUIs · plot
```

A design is a **tree of modules** at fixed base addresses; software reads the
module head, resolves the 8-character id against the generated classes it has
imported and builds the tree from there. A checksum mismatch is refused: software
can never talk to a design whose map it was not generated for.

Two layers, both are usable on their own:

| layer | what it is | firmware | python | c++ |
|-------|------------|----------|--------|-----|
| **regio** | raw byte read/write at a 32-bit address: TCP protocol + cache file | the `ramface` request/reply interface (`fw/lib/vhdl/ramface`, SV port `fw/lib/sv/ramface`) | `pip/regio` | `sw/lib/cpp/regio{,_tcp}` |
| **skmap** | typed register map on top of regio: modules, registers, flags, external memories, asserts, tree of modules | `fw/lib/vhdl/skmap` (SV `sksv_skmap_module`) | `pip/skmap` | `sw/lib/cpp/skmap` |

A guided first example — one small recipe, its generated VHDL design (and the
SystemVerilog twin), the Python driver and a cocotb test bench running the
two — is in [doc/example.md](doc/example.md).

# SkMap

## Recipe toml
Define firmware SkMap control modules through a toml recipe file.

```toml
name      = "recipe_test_bench_module" # name of module
sw_module = "RecipeTestBenchModule" # Software class name: used in Python and C++
fw_module = "recipe_test_bench_module" # Firmware module name: used in VHDL and SystemVerilog
id        = "TBRecip" # ID char[8]: unique identifier for this module
version   = 1  # Version: allows older and newer firmware versions to be supported with one set of software

ipkg = [ {name = "INT_2", value = 2}, {name = "INT_16", value = "{INT_2*8}"} ]

k = [
  {name = "RO_LEN",  t = "u8", desc = "RO length"},
  {name = "RW_MULT", t = "u8", desc = "RW multiple"},
]

derived = [ {name = "BUF_W", value = "{$max(RO_LEN, INT_2)}"} ]

var = [
  {name = "ctrl_flags", t = "b", acc = "rw", desc = "control flags", flags = [
     {name = "ctrl_enable", bit = 0,  desc = "enable"},
     {name = "ctrl_mode",   bit = 8,  desc = "mode"},
     {name = "ctrl_lane",   bit = 16, desc = "per lane", vec_len = 5},
  ]},
  {name = "regs_rw", t = "[{RO_LEN}]s8", acc = "rw", desc = "RW registers", v_type = "f", v_convert_wr = "{ v * 10 }", v_check = "{ (v >= -100) && (v <= 100) }"},
  {name = "temp", t = "s16", acc = "ro", desc = "temperature", v_type = "f", v_convert_rd = "{ v / RW_MULT }", ass = "warn"},
  {name = "temp2", t = "s16", acc = "rw", desc = "with a boot value", fw_init = 50},
  {name = "events", t = "b", acc = "rc", desc = "events", flags = [
     {name = "ev_done", ass = "error", desc = "job done"},
  ]},
]

mem = [ {name = "dmem", t = "[256]u32", acc = "rw", desc = "data", fw_depth = "256", fw_width = "32", fw_latency = "1"} ]
```

(A TOML entry is one line — only the nested `flags = [...]` may wrap.)

The reference recipe of the repository,
`fw/tb/vhdl/skmap/tb_py_skmap_module_recipe/recipe_test_bench_module.toml`,
is commented like documentation — read it before touching the generators.

### Name / identifiers
- name     : name of module
- sw_module: Software class name: used in Python and C++
- fw_module: Firmware module name: used in VHDL and SystemVerilog
- id       : ID char[8]: unique identifier for this module
- version  : Version: allows older and newer firmware versions to be supported
             with one set of software

### Recipe constants `ipkg`
`ipkg` (inbuilt package) contains recipe constants. These constants are defined
when the recipe is parsed and never change. They are exposed in software as
static constants and in the firmware as package / module constants. Values are
integers or strings and may be `{...}` expressions of other `ipkg` values.

This section does not consume any firmware resources.

### Parameters/Generics `k`
Firmware build-time register constants. These values are fixed at FPGA build
time: they enter the design through VHDL generics or SystemVerilog parameters,
and software reads them back from the module's read-only register bank when the
module is read. They can be used by the `{...}` expressions of the rest of the
recipe.

This section will consume LUTs.

### Derived constants `derived`
Constants defined from other recipe constants: an expression of `ipkg`
values, `k` registers and the `derived` constants declared before it. On the
software side a derived constant looks like a `k` constant: a read-only
property (Python) / a read-only function (C++) whose value is computed from
the values of the constants it uses (so it is a value of the module instance,
not of the class like an `ipkg` constant). In the firmware it is an internal
constant of the generated module (a constant of the VHDL entity, a
SystemVerilog `localparam`), never a generic / parameter: a firmware instance
can not override its value. It can be used in the `var` / `mem` sections
everywhere a constant is accepted, e.g. `t = "[{BUF_W}]u8"`. In VHDL it can
not enter a port width (the entity constants are declared after the port
list), the VHDL generator raises an error when one is used there; in
SystemVerilog the ports can use the localparams.

`v_type` is the type of the value (`"u"`/`"s"` int, the default, or `"f"`
float). A derived constant with a float value is a software side constant
only — a float has no meaning in the firmware map geometry, using one in a
width fails generation. The declaration order is the dependency order: a
derived constant may only use names declared before it.

```
derived = [
  { name = "MEM_DEPTH",  value = "{$cdiv(MEM_WIDTH,8)*2**MEM_ADDR_W}" },
  { name = "MAX_TEST",   value = "{$max(MEM_DEPTH,RW_LEN)}" },
  { name = "FLOAT_TEST", v_type = "f", value = "{$float(MAX_TEST)/1024}" },
]
```

This section does not consume any firmware resources by itself (only the
`var` / `mem` entries that use the constants do).

### Variables `var`
Variable registers, contain all the values that can change at run time. They
connect to VHDL / SystemVerilog ports and are mapped to read, and potentially
write, functions in software.

This section will consume registers.

### Memory `mem`
External memories that exist outside the firmware SkMap module but are
controlled via SkMap: accesses to their address region are forwarded to a local
ramface port next to the module. Normally connected to external RAM
components (`fw_depth`, `fw_width` and `fw_latency` describe the memory the port
hangs on).

## Registers
All registers (`k`, `var` and `mem` entries) must have these fields:
- `name`: used in the firmware / software interface
- `t`: data type (see [Data types](#data-types-t) below)
- `acc`: access type (see below); the `k` access is implied inside the `k` section
- `desc`: description used for documentation

Optional fields:
- `flags`: for a `b` register, the named bits of it (a flag may carry `vec_len`
  to become a vector of bits at `bit`, `bit+1`, …)
- `ass`: assert level (`debug` … `fatal`) — a value / flag of this level is
  logged as an assert by the software and the CLIs
- `v_type`, `v_check`, `v_convert_wr`, `v_convert_rd`: a `v_type = "f"` register
  holds a *user value*: `v_check = "{ ... }"` rejects user values outside its
  expression, `v_convert_wr` / `v_convert_rd` convert between the user value and
  the raw register value — a temperature can be written and read as `23.5` while
  the hardware holds a scaled integer whose scale is a `k` register of the module
- `fw_init` (`var` only): the value a register boots with in the firmware — an
  integer / bool / equation, `"k"` for a generic of the register's type,
  `"k_int"` for an integer generic, or 0 when absent

### Access `acc`
- `na`: no access, the address is not part of the map
- `k` : firmware build time constant
   - NOTE: these registers should all live under the toml `k = [...]`, so the
     firmware can properly optimise them into fixed LUTs.
- `ro`: read only, software can only read this register
- `rc`: read clear, software can read, will clear on a software write (the write
  value is ignored); reading the register *is* the event handshake
- `rw`: read write, software can read and write; the firmware only reads this
  register
- `wt`: write trigger, like `rw` except a strobe is sent with a write to trigger
  an action in the firmware

### Data types `t`
The data type is broken into 3 parts:
- optional vector length
- value kind
- element width (number of bits)

eg `[{VEC_LEN}]u{ELEM_W}`, `x11`, `[4]x32`, `b`.

#### Value kind
- `x`: bits (type agnostic)
- `u`: unsigned
- `s`: signed
- `c`: char
- `b`: boolean / flag (with `flags = [...]` the register is a group of named bits)

#### Element width
This is the number of bits per element. It defines the size of the register
access operation in software. A width of `b` or `x` without a number is the
whole register word.

#### Vector length
Vectors are written `[len]kind_width` and hold `len` lanes of the element type
(the length may be an expression: `[{RO_LEN}]s8`). Flag bits can be vectors too,
through `vec_len` on the flag.

### Expressions `{...}`
`{...}` is the recipe expression language (constants, `k` registers, `+ - * /`,
comparisons and the built-ins `$cdiv`, `$clog2`, `$round`, `$ceil`, `$floor`,
`$float`, `$max`, `$min`); it is evaluated once and rendered into Python, C++,
VHDL and SystemVerilog, so an equation exists in exactly one place.

The operators give the same value in every language. Integer `/` and `%`
truncate towards zero (like VHDL / C++): the python generator emits
`recipe_functions.trunc_div` / `trunc_mod` because python's own `//` and `%`
floor. `$cdiv` is the ceiling division, `$clog2` matches Verilog's (0 for 0
and 1, 3 for 8). Float register values (`v_type = "f"`) print the same in
python and C++: the shortest decimal that reads back, `4.0` not `4`.

## Using the generated code

Generate everything from a recipe:

```bash
python3 pip/skmap/src/check_recipe.py  recipe.toml                              # parse + check only
python3 pip/skmap/src/generate_vhdl.py recipe.toml recipe.vhd   # the firmware entity
                                                # (--ports-use-basic-types: ports as
                                                #  plain std_logic[_vector], was a
                                                #  fw_opts recipe option)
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
lane. The `*_cached` / device split is a hard API line: cached functions never
touch the bus, device functions update the cache as a side effect.

The C++ side mirrors it (`hdlskel::skmap::Module`, `Reg`, `RegVec`, `ExternalMem`,
the same `*_cached` / device split), and the two CLIs (`sw/build/app/skmap`,
`sw/build/app/regio_op`) offer the same map, tree, assert and cache-file
operations from a shell. A head that matches no loaded recipe fails the CLI
unless `-x` / `--allow-unknown` builds it as a raw unknown module.

## Components

| component | what it is | docs |
|-----------|------------|------|
| `pip/skmap` | the register-map library and the code generators | this README, `pip/skmap/tests/` |
| `pip/regio` | raw register I/O: async TCP client/servers, cache file, CLIs | `pip/regio/tests/` |
| `pip/skmap_ui` | Textual TUI over a real module tree: module tree, register map, assert log, periodic update, step keys, embedded regio tab | [README](pip/skmap_ui/README.md) |
| `pip/regio_ui` | Textual TUI proxy that logs **every** regio operation between a device and its clients, and can inject new ones | [README](pip/regio_ui/README.md) |
| `pip/skmap_plot_regs` | pyqtgraph plot of registers / vector lanes against time | [README](pip/skmap_plot_regs/README.md) |
| `fw/lib/vhdl` | the firmware library: `ramface`, `skmap_module`, packages, AXI4 bridge | `hdldepends.toml` |
| `fw/lib/sv` | the SystemVerilog port: `pkg/sksv_basic_pkg.sv`, the general modules (`sksv_mux_1hot`, `sksv_reduce_*_tree`, the delay lines under `delay/`), the `ramface/` protocol modules (`sksv_ramface_*`) and `skmap/sksv_skmap_module.sv` | `agent.md` §9 |
| `sw/lib/cpp` | the C++ runtimes and the `skmap` / `regio_op` apps | `sw/test/` |
| `fw/tb`, `sw/test`, `pip/*/tests`, `test/data` | cocotb test benches (VHDL and verilated), hermetic app regressions, captured register images | `agent.md` |

## Install

```bash
# python (regio and skmap first: the tools depend on them)
pip install -e pip/regio -e pip/skmap
pip install -e pip/regio_ui -e pip/skmap_ui -e pip/skmap_plot_regs

# c++ apps and libraries (meson; CMakeLists.txt are provided as well)
meson setup sw/build && meson compile -C sw/build
```

Firmware simulation needs [nvc](https://github.com/nickg/nvc) and `cocotb` for
the VHDL and [Verilator](https://www.veripool.org/verilator/) for the
SystemVerilog test benches. The python driven benches drive
`cocotb_tools.runner` themselves (through `fw/pip/tbskel`); the dependency
analysis of the sources runs over `hdldepends.toml` with the pip package
`hdldepends`.

## Try it

```bash
# the TUI on its built-in demo SoC (no hardware, no simulation)
skmap-ui

# a real design: the simulated module tree, served over regio TCP
python3 fw/tb/vhdl/skmap/tb_py_skmap_tree/run.py -s       # build + simulate + regio server
cd pip/skmap_ui/demo && bash demo_skmap_tree_sim.sh  # or demo_skmap_tree_file.sh (cache)

# the very same python test on the SystemVerilog (verilated) twin
python3 fw/tb/sv/skmap/tb_py_skmap_tree/run.py -s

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
| **skhd\_ / sksv\_** | name prefixes of the firmware libraries (**sk**ele**t**on **h**D**l** / **sk**ele**t**on **s**System**V**erilog), so the VHDL and SystemVerilog libraries can coexist in one project without a name clash |
| **recipe** | the `.toml` description of a module — the single source of the generated code |
| **skelregi / `.skelregio` / `.skmap`** | a regio cache file (magic `skelregi`): the state of a design, readable and writable without hardware; `.skmap` snapshots written by skmap use the same format |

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

- `fw/lib/sv` / `fw/tb/sv` and `generate_sv.py`: the SystemVerilog port of
  `ramface` and `skmap_module` (`sksv_ramface_*`, `sksv_skmap_module`). The generated module is
  the twin of the VHDL entity — same head, same addresses — and external
  memories are mapped like the VHDL does, but with the equal-data-width
  restriction (all memories must have the data width of the bus). Two test
  benches run the *python* tests of the VHDL twins on the verilated design, so
  both firmware languages are verified by the same checks. VHDL remains the
  reference implementation. See [agent.md](agent.md) §9 for the conventions.
- `axi4_ramface_ctrler` and `axi4_pkg`: the AXI4 front end, covered by its own
  test bench only.
- `regio_ui`: intended as a debug tool; still marked draft.

Contributions, issues and forks welcome. See [agent.md](agent.md) for the
conventions, the commands and the test matrix to run after a change.
