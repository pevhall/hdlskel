**HDLSkel — HDL Skeleton — Give your FPGA project Good Bones.**

*Primary focus of this repo is currently to create a feature rich. felxiable and intuative
way to control FPGA projects*

*** This Readme is a work in progress**

# SkMap


## Recipe toml
Define firmware SkMap control modules through a toml recipe file.

```toml
name      = "recipe_test_bench_module" # name of module
sw_module = "RecipeTestBenchModule" # Software class name: used in Python and CPP
fw_module = "recipe_test_bench_module" # Firmware module name: used in VHDL and SystemVerilog
id        = "TBRecip" # ID char[8]: Unqiue identify for this module
version   = 1  # Version: Allows older and newer version to be support with one set of software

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
### Name / identifiers
- name     : name of module
- sw_module: Software class name: used in Python and CPP
- fw_module: Firmware module name: used in VHDL and SystemVerilog
- id       : ID char[8]: Unqiue identify for this module
- version  : Version: Allows older and newer version to be support with one set of software

### Recipe Constants `ipkg`
`ipkg` (inbuilt package) contains Recipe constants. These constans are defined
when the recipe is parsed and never change. They are exponsed in both software
as static constants and firmware through package constants.

This section does not consume any firmware resouces.

### Parameters/Generics `k`
Firmware build time register constants. These constans are defined and FPGA build time.
They are in through VHDL generics or SystemVerilog Parameters. They are defined
when the class is created in software and the module read.

This section will consume LUTs.

### Variable `var`
Variable reigsters, contain all the values that can change at run time. They connect to VHDL/
SystemVerilog ports and mapped to read, and potentially write, functions in software.

This section will consume registers.

### Memory `mem`
External memory that exist outside the Firmware SkMap module but is controled via SkMap. Normally
connected to external RAM components.

## Registers
All registers must have these feilds:
- `name`: used in the firmware / software interace
- `t`: Data type
- `acc`: Access Type
   - Access type `k` build type constant is assumed registers in `k` section.
- `desc`: Description used for documentation

Optional feilds
- `ass`: Optional assert

### Access `acc`
- `k` : Firmwware build time constant
   - NOTE: These reigster should all exit under the toml `k = [...]`. So the
     firmware can properly optimise this into fixed LUTs.
- `ro`: Read only, software can only read this register
- `rc`: Read clear, software can read, will clear on a software write (write value is ignored)
- `rw`: Read Write, Software can read and write. Firmware only reads this register.
- `wt`: Write Trigger, Like `rw` except a strob is sent with a write to trigger an action in firmare.

### Data Types `t`
Data type is broken into 3 parts:
- Optional vector length
- Value Kind
- Element width (number of bits)
eg `[{VEC_LEN}]u{ELEM_W}`, `x11`, `[4]x32`

#### Value Kind
- `x`: bits (type agnostic)
- `u`: unsigned
- `s`: signed
- `c`: char
- `b`: boolean

#### Element Width
This is the number of bits per element. This defined the size of the reigster access operation.

#### Vector Length
Vectors are also supported.



# Layers

Layers Firmware:
 * Physical
 * RAM interface
 * SkMap
Layers Software
 * Physical
 * Regio
 * SkMap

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

MIT licensed, see [LICENSE](LICENSE).
