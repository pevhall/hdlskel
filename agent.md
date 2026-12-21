# HDLSkel — guide for coding agents

Read this before changing anything. It describes the layout, the conventions that
are *load bearing* (breaking them breaks firmware, generated code or another
language's runtime), and the commands that actually run here.

## 1. What the project is

HDLSkel describes a firmware register map **once, in software**, and generates
everything around it: the VHDL register module that goes into the design, plus
matching **Python** and **C++** drivers. Software reaches firmware through
**regio**, a tiny register-I/O protocol (byte read/write at 32-bit addresses)
over TCP or through a cache file — so the *same* driver code runs against a
simulator, a board, or a captured file.

Two layers, both named in the code:

| layer | what it is | firmware | python | c++ |
|-------|------------|----------|--------|-----|
| **regio** | raw byte read/write at an address, TCP protocol + cache file | `ramface` request/reply interface | `pip/regio` | `sw/lib/cpp/regio{,_tcp}` |
| **skmap** | typed register map on top of regio: modules, registers, flags, external memories, asserts, tree of modules | `fw/lib/vhdl/skmap` | `pip/skmap` | `sw/lib/cpp/skmap` |

`skmap` is the versioned part of the format (`skmap v1.1.3` today, see §5).

## 2. Repository map

```
doc/example.md            guided first example: one small recipe, its generated
                          VHDL design and python driver, a cocotb test bench
                          (read it before fw/tb if you never ran the flow)
fw/                       firmware (hardware side)
  lib/vhdl/               VHDL library, all in the `hdlskel` VHDL library,
                          every unit `skhd_` prefixed
    pkg/                  skhd_basic_pkg, skhd_vec_pkg, skhd_misc_pkg
                          (generic helpers)
    ramface/              the RAM-interface protocol: rqst/rply records, regs_k,
                          regs_rw, map_local, rqst/rply adapters, rply_combine,
                          axi4_ramface_ctrler (AXI4 → ramface bridge)
    axi4/skhd_axi4_pkg.vhd AXI4 record types
    skmap/                skhd_skmap_pkg (module head layout), skhd_skmap_module
                          (the generated-register-map entity),
                          skhd_skmap_map_acc_pkg, skhd_skmap_recipe_functions_pkg
  lib/sv/                 SystemVerilog port, every unit `sksv_` prefixed:
                          pkg/sksv_basic_pkg.sv (the general maths, replica of
                          vhdl skhd_basic_pkg), the general purpose modules at the top
                          level (sksv_mux_1hot,
                          sksv_reduce_bitwise_tree, sksv_reduce_num_tree — no
                          `ramface` in their names, they know nothing about the
                          ram protocol), delay/sksv_delay_fixed and
                          delay/sksv_delay_variable, ramface/sksv_ramface_* (the ramface
                          port) and skmap/sksv_skmap_module.sv
                          (skmap_module replica) — §9
  tb/vhdl/                VHDL test benches, grouped by protocol: ramface/ (the
                          axi4 bridge tb lives here too) and skmap/. The python
                          driven cocotb ones are under skmap/:
                          tb_py_skmap_module_recipe (the recipe
                          every tool demo uses), tb_py_skmap_tree (module tree),
                          tb_py_skmap_module_basic, tb_skmap_*
  tb/sv/                  SystemVerilog test benches (Verilator): the c++
                          driven ones are skmap/tb_cpp_skmap_tree (module tree),
                          skmap/tb_cpp_skmap_recipe (recipe) and
                          skmap/tb_skmap_module; ramface/tb_ramface_regs is the
                          verilated twin of the vhdl ramface tb; tb_py_skmap_module_recipe and
                          tb_py_skmap_tree are driven by cocotb and run the
                          python test of the vhdl twin (§9). The `tb_py_` prefix
                          always means "run by the python/cocotb test of the vhdl
                          twin"
  pip/tbskel/             `tbskel`: cocotb RamfaceCtrl driver, the shared
                          cocotb runner of the test benches (`cocotb_run.py`,
                          with the patched verilator harness of `cocotb_share/`)
                          and the dut adaptations of the verilated ones
                          (`sv_dut.py`) (not pip-installed,
                          reached through the tb symlinks / PYTHONPATH)

pip/                      python packages (each: src/<pkg>/, tests/, pyproject.toml)
  regio/                  Regio ABC (+ async read/write, MTU chunking), async TCP
                          client, TCP servers (single / multi), RegioCache file,
                          shared CLI args (cli_utils). Scripts: regio_op.py,
                          regio_proxy_headless.py
  skmap/                  the core: Head, Module, Reg/RegVec/RegFlags/RFlag,
                          ExternalMem, Acc/Ass/ValueKind/ValueType, regio re-export,
                          recipe parser + **6 code generators**, rich tables,
                          library logging, cli_utils (the `skmap` CLI behaviour)
                          Scripts in pip/skmap/src/: generate_py.py,
                          generate_vhdl.py, generate_sv.py, generate_cpp.py,
                          generate_version_hpp.py, generate_all_hpp.py, check_recipe.py
  skmap_ui/               Textual TUI over a real skmap tree (register map, module
                          tree, assert log, embedded regio tab). `skmap-ui`, demo/
  regio_ui/               Textual TUI that proxies/taps a regio device and logs
                          every operation; embeddable (RegioUiView / RegioTap)
  skmap_plot_regs/        pyqtgraph register-vs-time plot (CLI + SkmapPlotRegs class)

sw/                       c++ side
  lib/cpp/regio/          regio.hpp + cache.hpp (byte device interface, cache file)
  lib/cpp/regio_tcp/      TCP client + shared CLI args (mirrors regio/cli_utils.py)
  lib/cpp/skmap/          module.hpp, reg.hpp, external_mem.hpp, head.hpp,
                          basic_types.hpp, recipe_functions.hpp, log.hpp, version.hpp
  lib/cpp/skmap_autogen_test/  generated c++ modules of the two test recipes
  app/skmap/              CLI: map / tree / asserts / clear / cache-file I/O
  app/regio_op/           CLI: single raw regio read/write
  test/                   meson + cmake tests (test_skmap_check.cpp, test_skmap_file.sh,
                          *_sim.sh test-bench scripts)
  subprojects/            fetched CLI11 and tabulate (gitignored; the .wrap
                          files that fetch them are tracked)

test/data/                captured regio cache images (test_recipe.skmap,
                          test_tree.skmap) + generate_test_skmap_files.sh
build/, nvc/, sw/build/   build output, gitignored
```

## 3. The flow, end to end

1. **Recipe** — a `.toml` file describes one module: `ipkg` constants, `k`
   (hardware-constant registers), `derived` (constants computed from `ipkg` /
   `k` / earlier `derived` values, read-only software properties, internal
   firmware constants — vhdl entity constants / sv localparams, never
   generics: not overridable by an instance, and a vhdl port width can not
   use them), `var` (variable registers, with `acc`, `flags`,
   `ass`, `v_check` / `v_convert_wr` / `v_convert_rd` / `v_type` / `fw_init`),
   `mem` (external memories), and `SKMAP_ID` / version.
   Reference recipe: `fw/tb/vhdl/skmap/tb_py_skmap_module_recipe/recipe_test_bench_module.toml`
   (it is commented like documentation — read it before touching generators).
   A tree example: `fw/tb/vhdl/skmap/tb_py_skmap_tree/test_skmap_tree_module.toml`.
2. **Generation** (`skmap.generate_vhdl_module` / `generate_sv_module` /
   `generate_py_module` / `generate_cpp_module`, or the scripts in `pip/skmap/src/`) emits, from that one
   recipe:
   - the VHDL entity (`recipe_test_bench_module.vhd`) instantiated in the design,
     generics for every `k` register and `ipkg` value,
   - the SystemVerilog module (`..._module.sv`, twin of the VHDL entity with
     flat `logic` vectors and `ADDR_BYTES_*` address localparams, see §9),
   - the Python driver class (`..._module.py`, subclass of `skmap.Module`,
     registered with `skmap.register_Module`),
   - the C++ header/source pair under `include/hdlskel/skmap/autogen*/`.
   All three carry a **recipe checksum** in the module head; software refuses a
   module whose head does not match its generated class (id, version, checksum).
3. **Firmware** presents the map through a **ramface** port; `skmap_module`
   decodes `BASE_ADDR`, answers its own bank, forwards external-memory accesses
   to local ramface ports, and combines replies with a **fixed latency** computed
   from `skmap_module_ipkg.get_RAMFACE_LATENCY` — never hardcode a latency, ask
   the package.
4. **Runtime**: software builds the tree with
   `module = await skmap.make_module(regio, addr)` + `await module.make_tree()`;
   each module head is looked up by id in the registry of imported/generated
   classes. The regio device is either a TCP server (a cocotb testbench runs
   `regio.tcp_server_single` over its ramface driver in `tbskel`) or a
   `RegioCache` file — which is why `skmap-ui` can browse a captured run.

## 4. Conventions that are load bearing

**Generated files must never be hand-edited.** They say so in the banner
(`NOTE: this file is autogenerated`). Edit the `.toml` recipe and regenerate;
`run.py` of the test benches regenerates on every run. If you hand-edit
generated VHDL/py/hpp, the next run silently throws the change away. The python
module the skmap generator writes quotes every string it emits with `"`
(`py_str` of `code_generator_py.py`, which escapes a `"` of a recipe name or
desc); keep it that way, the generated modules of the test benches in the repo
are checked in with it.

**`*_cached` vs non-cached is a hard API line.**
`read_uint_cached()` / `write_uint_cached()` etc. only touch the module's shadow
cache and are **synchronous**; the non-cached `await reg.read_uint()` /
`write_uint()` do real device I/O and update the cache as a side effect. Never
call a cached function where a device access is intended (or vice versa) — the
tools rely on the difference (`skmap_ui` only uses non-cached I/O; assert checks
use the cached values).

**Python, C++ and VHDL must behave identically.** The recipe expression
language (`{...}` equations and the `$cdiv` / `$clog2` / `$round` / `$ceil` /
`$floor` / `$float` / `$max` / `$min` built-ins), the recipe checksum, the module head layout, the
`sint` sign-extension rules and the `v_check` / `v_convert_*` semantics all have
three implementations:
`pip/skmap/src/skmap/recipe_functions.py` ↔
`sw/lib/cpp/skmap/include/hdlskel/skmap/recipe_functions.hpp` ↔ the VHDL the
generators emit; expressions are parsed once by
`code_generator_parse_resolvable.py` / `code_generator_parse_recipe.py` and
rendered per target. A semantic change is only done when all three changed and
the parity tests pass.

**SystemVerilog: flat packed arrays on every signal that is not mapped in a
memory component.** Ports and inter-module signals are a single packed vector
(`REGS_LEN*REGS_DATA_W-1:0`, element ii at bit `ii*REGS_DATA_W`), never an
unpacked array `[0:LEN-1]`: unpacked ports make the Verilator/C++ testbench API
awkward and add pointless flatten loops. Unpacked arrays stay where the storage
itself is a memory (the `regs` / `rom` arrays inside `sksv_ramface_regs_rw` /
`sksv_ramface_regs_k`). So e.g. the `sksv_skmap_module` var-register ports are
`regs_var_wr_data_o [REGS_VAR_LEN*32-1:0]`,
`regs_var_wr_wren_o [REGS_VAR_LEN*REGS_WREN_W-1:0]` (byte strobe bb at bit bb)
and `regs_var_rd_data_i [REGS_VAR_LEN*32-1:0]`, and the generated modules drive
their flat `regs_var_*_flat` images into them directly. The rule binds every
signal a test bench or a generated module can see; the internal source vectors
of the general purpose modules (`sksv_mux_1hot`, `sksv_reduce_bitwise_tree`,
`sksv_reduce_num_tree`, `sksv_ramface_rply_combine`) are the first exception and stay
unpacked (`input logic [DATA_W-1:0] src_vec_data_i [0:SRC_LEN-1]`): every stage
of their trees indexes the lanes, and the vectors never leave the library — the
modules at its boundary (`sksv_skmap_module`, the generated module) do the flattening
at their ports. The second exception is the vectors that are mapped in a memory
component: the `vec_ramface_external_mem_*`
vectors of `sksv_skmap_module` and the generated module keep the unpacked struct-array
form (the image of the VHDL `vec_ramface_rqst_t`), the vector *value* register
ports of the generated module are typed 2d packed
(`[LEN-1:0][W-1:0]`, the twin of the vhdl `vec_signed_t(0 to LEN-1)(W-1 downto
0)`: same contiguous layout, lane 0 at the lsb, but the lane is visible in the
type and indexed `port[ee]`; flag group / trigger / clear ports stay flat bit
vectors), and the recipe's `ipkg`
values are emitted as a `<fw_module>_ipkg` package in the same file, ahead of
the module (the twin of the VHDL `*_ipkg`: toml constants are package
localparams, they can never change and can be used outside the module, e.g. by
a test bench top computing a port width); the module imports the package, so
the register type expressions of the
recipe (`s{$cdiv(INT_33,5)}`) resolve inside the module.

**SystemVerilog: an input port names its net kind, an internal signal does not.**
Vivado 2021.1 rejects an input whose net kind is left implicit, so every port of
the library, of a test bench and of a generated module is
`input  wire logic clk_i` / `input  wire Ramface #(RAMFACE_DATA_W, RAMFACE_ADDR_W,
RAMFACE_WREN_W)::rqst_t ramface_rqst_i` (an output keeps the default variable kind,
`output logic ...`). The other way round, no internal signal carries a `wire`:
`Ramface #(RAMFACE_DATA_W, MEM_ADDR_W, RAMFACE_WREN_W)::rqst_t mem_rqst;` and not
`wire Raminf #(...)::rqst_t mem_rqst;` (a struct or a `logic` declaration is a
variable, `assign` to one is fine for Verilator). The rule is only for ports: the
arguments of a package function keep `input logic [W-1:0] x`, a net kind there is
not legal SystemVerilog.

**SystemVerilog: the elaboration checks are `final` blocks with `if` / `$fatal`,
not `initial` ones.** The config asserts of the library and of the generated
modules are replicas of the VHDL architecture asserts, and a VHDL assert also
fires in synthesis — so the SV checks may not live in an `initial` block, which
Vivado synthesis ignores. Use `final begin if (bad) $fatal(1, ...); end`. Do NOT
write the checks as assertions: `assert final (..) else $fatal;` at module scope
and `assert` inside a `final` block are both dropped **silently** by verilator
5.020 unless verilator runs with `--assert`, which none of the flows here do.
The simulation executes a `final` block when the model's `final()` is called:
every `tb_main.cpp` calls `final()` right after the construction (and again
before the `delete`), so a misconfiguration still stops a c++ run before its
first clock edge; the cocotb harness of `cocotb_share/` only calls it at the end
of the simulation, where a misconfigured verilated `tb_py_` run therefore
reports the fatal after its (failing) tests. Keep the checks free of side
effects — they run more than once. The checks of a test bench top itself stay
`initial`: a test bench is never synthesized and the `initial` reports at time 0
in every flow (the cocotb harness has no early `final()`).

**Everything VHDL lives in the `hdlskel` library, not `work`.** See
`hdldepends.toml` and `vhdl_ls.toml` at the root: the design refers to its own
files as `work.*`, which is the simulator's *current* library, so a top named by
entity must also name the library
(`analyse(config_files='hdldepends.toml', top_entity=..., top_lib='hdlskel')`,
`hdldepends ... --top-vhdl-lib=hdlskel`) and the simulator has to run with
`--work=hdlskel` / `work='hdlskel'` in `HdlWorkflow`. Left at the `nvc` default
an old `work/` directory in a build dir elaborates stale code **with no error**.

**VHDL style**: ports `_i` / `_o` suffixed (the generators' `port_name()` enforces
it), generics and constants `UPPERCASE`, types `lower`, package-private packages
named `*_ipkg` holding deferred constants and helper functions, architecture
names `rtl` for synthesis and `sim` for test benches. Records (`ramface_rqst_t`,
`ramface_rply_t`, `axi4_m2s_t`) carry constrained vectors as index attributes, so
entity ports are written `ramface_rqst_t(addr(ADDR_W-1 downto 0), ...)`.

**Test benches symlink the Python packages** (`skmap -> ../../../pip/skmap/src/skmap`,
same for `regio`, `tbskel`) so the simulator's cocotb python finds them without an
install. Keep the symlinks; do not replace them with copies, or a test bench will
import a stale library.

**Typos are part of the public API.** `allow_unknowen` (the python keyword
argument; the CLI flag is `--allow-unknown` now, the old misspelled spellings
stay accepted as aliases in the python and the c++ cli), `ModuleUnkowen`,
`BultiInOperation`, `Recipe._caculate_checksum`, `ass` (assert) … are referenced
by generated code, the C++ port and the tests. Grep **both spellings** before
"fixing" one, and do not rename casually; if you must, regenerate everything.

**Counters count DOWN and underflow into the negative; the msb is the flag.** An RTL
expiry or warm-up condition is never a magnitude comparison of a counter with
zero or with a constant. Load the counter (with the value, or with 0 for a
count-of-events), **decrement** every tick — the tick that crosses zero is the
plain two's-complement underflow, no special case — and read the expiry from
the **msb (the sign bit)** of the counter or of the counter's sum with the
constant threshold: `pushes >= K` becomes `msb(-pushes + K - 1) == 1`, one
adder and one wire, no comparator. Two rules come with the idiom: **(1) the
counter must stand still once expired** — a free-running count down wraps from
the most negative count back to a non-negative one and silently re-triggers the
expiry flag (the freeze condition is the same sign-bit trick, on the sum with
the constant that bounds the count), and **(2) the width must keep every count
and every guard sum inside the signed range** `[-2^(W-1), 2^(W-1)-1]` (the
elaboration checks of the modules guarantee it). The carrier is
`fw/lib/sv/delay/sksv_delay_variable.sv`: the reset hold counter of the option
(loaded `LATENCY - 1`, the hold is the non-negative counts, it freezes on the
first negative) and the push counter `wr_cnt` (down from 0, the valid test is
the msb of `wr_cnt + rd_dist - 1`, it freezes on the negative of its sum with
`RD_DIST_LAST`); a test bench models these from the spec with plain ints, so
the bit trick is cross-checked, not mirrored. Read this paragraph before
"simplifying" one of those counters back to an up-count with a `>=`.

**Long explanatory comments are wanted.** The repo's style is heavy, prose-like
commenting (see the recipe toml, `test/data/generate_test_skmap_files.sh`,
`sw/test/test_skmap_file.sh`, `skmap_ui`'s README): comments explain *why* and
what breaks otherwise, not what the line does. Match that voice when editing.

## 5. Versions

- The skmap **format/protocol** version is the single source of truth in
  `pip/skmap/src/skmap/basic_types.py` (`SKMAP_VER_MAJOR/MINOR/PATCH`, currently
  1.1.3). The C++ `sw/lib/cpp/skmap/include/hdlskel/skmap/version.hpp` is
  *generated* from it (`sw/lib/cpp/skmap/update_version_hpp.sh`) and every
  generated module embeds it. To bump: edit `basic_types.py`, run
  `sw/lib/cpp/skmap/update_version_hpp.sh`,
  `sw/lib/cpp/skmap_autogen_test/update_all_hpp.sh`, regenerate the test-bench
  modules, re-capture `test/data/*.skmap`.
- The pip package versions (`skmap-ui 0.21.0`, `regio-ui 0.3.0`,
  `skmap-plot-regs 0.1.0`, `skmap`/`regio` 0.1.0) are independent of it and only
  drive the tool releases.

## 6. Environment

```bash
# python packages (editable; order matters only for the deps)
pip install -e pip/regio -e pip/skmap
pip install -e pip/regio_ui -e pip/skmap_ui -e pip/skmap_plot_regs
```
`tbskel` is not installed; it is reached through the test-bench symlinks or
`PYTHONPATH`. Simulation needs `nvc` and `cocotb`; `hdldepends` (VHDL dependency
analysis) is a separate pip package — on this machine it is checked out as a
sibling of this repo. The cocotb test benches call `cocotb_tools.runner` itself
(through `tbskel/cocotb_run.py`), only `fw/tb/vhdl/ramface/` still runs the
`hdldepends`/`hdlworkflow` command line. C++ needs meson (or cmake)
and the fetched subprojects (`sw/subprojects/*.wrap`, downloaded on first setup).

## 7. Commands

**Generate from a recipe**

```bash
python3 pip/skmap/src/check_recipe.py     <recipe.toml>
python3 pip/skmap/src/generate_py.py      <recipe.toml> <out.py>
python3 pip/skmap/src/generate_vhdl.py    <recipe.toml> <out.vhd>
python3 pip/skmap/src/generate_sv.py      <recipe.toml> <out.sv>
python3 pip/skmap/src/generate_cpp.py     <recipe.toml> <out.hpp> <out.cpp>
python3 pip/skmap/src/generate_version_hpp.py  sw/lib/cpp/skmap/include/hdlskel/skmap/version.hpp
python3 pip/skmap/src/generate_all_hpp.py      <dir with headers>
sw/lib/cpp/skmap_autogen_test/update_from_toml_recipe.sh   # and _tree.sh
```

**Python tests** (all hermetic, no simulator needed)

```bash
python3 -m pytest pip/skmap/tests -q
python3 -m pytest pip/regio/tests -q
python3 -m pytest pip/skmap_ui/tests -q          # headless textual smoke tests
python3 -m pytest pip/skmap_plot_regs/tests -q
```

**C++**

```bash
meson setup sw/build            # once; CMakeLists.txt exist as an alternative
meson compile -C sw/build
meson test -C sw/build          # includes sw/test/test_skmap_file.sh (apps vs images)
```

**Firmware simulation** (needs `nvc`; `-s` also starts a regio TCP server, `-g` a GUI)

```bash
python3 fw/tb/vhdl/skmap/tb_py_skmap_module_recipe/run.py -s     # recipe test bench
python3 fw/tb/vhdl/skmap/tb_py_skmap_tree/run.py -s              # module-tree test bench
bash fw/tb/vhdl/ramface/tb_ramface_regs/run.sh              # hdldepends/hdlworkflow direct

# SystemVerilog (Verilator + C++ driver, no VHDL simulator needed)
bash fw/tb/sv/skmap/tb_skmap_module/run.sh                # sksv_skmap_module checks
bash fw/tb/sv/skmap/tb_cpp_skmap_tree/run.sh               # generated module + tree
bash fw/tb/sv/skmap/tb_cpp_skmap_recipe/run.sh             # recipe tb, external memories

# SystemVerilog (Verilator + cocotb, runs the same python test as the vhdl tb)
python3 fw/tb/sv/skmap/tb_py_skmap_module_recipe/run.py -s # recipe tb, external memories
python3 fw/tb/sv/skmap/tb_py_skmap_tree/run.py -s          # module-tree test bench
```

**Apps / CLIs**

```bash
sw/build/app/skmap/skmap -p 39601 -t -m          # tree + register map over TCP
sw/build/app/skmap/skmap --load-cache-file test/data/test_recipe.skmap -m -s
python3 pip/regio/src/regio_op.py -p 39601 -a 0x0 -s 4 --rd   # one raw regio op
python3 pip/regio/src/regio_proxy_headless.py …               # second TCP client slot
skmap-ui --load-cache-file test/data/test_tree.skmap -I fw/tb/vhdl/skmap/tb_py_skmap_tree/test_skmap_tree_module.py
skmap-ui --smoke                                # headless check of the TUI (built-in demo)
regio-ui -i 127.0.0.1 -p 39601
```

`--load-cache-file` (python `regio.cli_utils.add_parser_args`, mirrored by
`sw/lib/cpp/regio_tcp/src/regio_cli_utils.cpp`) picks a captured regio cache
instead of a TCP server. It is **primarily a debug feature**: the app runs on a
register dump (written with `--read-into-regio-cache-file`), there is no
firmware behind it and writes only change the in-memory cache. It has no short
form and is deliberately not a bare `--file`, so it is never confused with an
input recipe file.

**Demos** (`pip/skmap_ui/demo/`, `pip/skmap_plot_regs/demo/`) start a simulation,
a proxy when needed, and the TUI/plot on top; build the matching test bench once
first (only the `*_sim` ones — the file demos read the tracked
`test/data/*.skmap` images through a `demo/` symlink). They **refuse to start
when something already listens on their port** — a leftover simulation would
answer instead of the one they start. That check is not noise; do not remove it.

**Captured images** — `test/data/*.skmap` are dumps of the simulations and the
input of the hermetic tests (C++ `skmap_file` test, `test_recipe_checksum.py`).
After a recipe or format change:

```bash
bash test/data/generate_test_skmap_files.sh    # needs the app + nvc
```

## 8. What to run after a change

| you changed | run |
|-------------|-----|
| a `.toml` recipe | regenerate its py/vhd/cpp outputs, `pytest pip/skmap/tests` (checksum + fw_init tests), re-capture `test/data`, `meson test -C sw/build` |
| a code generator | `pytest pip/skmap/tests` (includes a `-fsyntax-only` compile matrix of every kind/acc/option combination), then the recipe test bench |
| python `skmap`/`regio` | `pytest` of both packages, `skmap-ui --smoke` on a demo, `sw/test/test_skmap_file.sh` for cross-language output parity |
| c++ library/apps | `meson test -C sw/build`; `sw/test/test_skmap_*_sim.sh` against a live simulation |
| VHDL library | the owning test bench under `fw/tb/…` (`run.py` / `run.sh`), plus the tree test bench if skmap/ramface latency or the head format is involved |
| `skmap_ui` / `regio_ui` | `pytest pip/skmap_ui/tests` (headless), then one demo script by hand |

If you changed anything that moves register values or the module head, the
captured images are stale — re-capture them, do not "fix" a failing checksum test
by loosening the test.

## 9. Work in progress — do not treat as API

- `fw/lib/sv/` (`pkg/sksv_basic_pkg.sv`, the general modules `sksv_mux_1hot` /
  `sksv_reduce_bitwise_tree` / `sksv_reduce_num_tree` at the top level and the
  delay lines `delay/sksv_delay_fixed` / `delay/sksv_delay_variable`,
  `ramface/sksv_ramface_*`, `skmap/sksv_skmap_module.sv`), the SV backend (`pip/skmap/src/skmap/code_generator_sv.py`,
  `pip/skmap/src/generate_sv.py`) and `fw/tb/sv/`: SystemVerilog port of
  ramface / `skmap_module`. Every unit carries the `sksv_` prefix, the modules of
  the ram protocol live in `fw/lib/sv/ramface`; the general ones sit in
  `fw/lib/sv` (the replicas of `skhd_delay_fixed`, `skhd_mux_1hot`,
  `skhd_reduce_bitwise_tree` and `skhd_reduce_num_tree`). The elaboration maths (`ceil_div`, `ceil_log2`,
  `ceil_root`, …) is in `pkg/sksv_basic_pkg.sv`, the replica of `skhd_basic_pkg.vhd`, and
  not in `sksv_ramface_pkg`; the op enums and the latency models of the general modules
  are the part of `sksv_ramface_pkg` they still import (the VHDL has them in the
  `*_ipkg` packages). Every module that uses a package names it in its header
  (`module foo import sksv_basic_pkg::*; import sksv_ramface_pkg::*; #(...) (...)`), hdldepends
  orders the files over those imports. `Ramface::DATA_W` and the
  `RAMFACE_DATA_W` parameter of a generated module have **no default**: the user
  of the module gives the width of the ramface it hangs on (a lint run with a
  generated module as its top needs a `-GRAMFACE_DATA_W=32`). External memories
  are mapped like the VHDL does
  (`sksv_ramface_map_local` per memory inside `sksv_skmap_module`) but with the equal data
  width restriction: all memories must have the data width of the bus (the
  VHDL width adapters are pass-throughs for equal widths and report a failure
  otherwise, the SV port applies `$fatal`). The memory vector of the VHDL
  generic `SKMAP_VEC_EXTERNAL_MEM` travels as flat packed parameters (one
  field per vector: `EXT_MEM_DEPTH_FLAT` / `EXT_MEM_DATA_W_FLAT` 32 bits per
  memory, `EXT_MEM_LATENCY_FLAT` / `EXT_MEM_ACC_FLAT` 8 bits per memory,
  memory 0 at the lsb). The generated module is the twin of the VHDL entity
  (same head, same addresses, verified by `fw/tb/sv/skmap/tb_cpp_skmap_tree`
  against the VHDL reference); every register start address is an
  `ADDR_BYTES_<name>` localparam (the external memories included). Its
  var-register ports are flat packed vectors (see §4); three test benches run
  the generated modules: `fw/tb/sv/skmap/tb_cpp_skmap_recipe` (a c++ driver replaying the
  python test through `sw/lib/cpp/skmap`, like the `skmap` app) and
  `fw/tb/sv/skmap/tb_py_skmap_module_recipe`, which runs the cocotb test of
  `fw/tb/vhdl/skmap/tb_py_skmap_module_recipe` (same recipe, same python
  driver and test file) on the verilated module, covering the two-memory
  recipe; and `fw/tb/sv/skmap/tb_py_skmap_tree` runs the tree test of
  `fw/tb/vhdl/skmap/tb_py_skmap_tree` on the tree of `tb_cpp_skmap_tree` (one
  single wiring of the tree, a symlink for both test benches). Both need the
  same adaptations, documented in the files they live in: the shared runner
  `tbskel/cocotb_run.py` (the cocotb call, the patched verilator harness of
  `tbskel/cocotb_share/` -- the cocotb 2.0 one requires verilator >= 5.024 --
  and `COCOTB_TRUST_INERTIAL_WRITES=0`, which makes a write of a test land in
  the time step it is issued in and the first clock edge come at half a clock
  period, the way nvc hands them to the vhdl test), `tbskel/sv_dut.py` (record
  like views of the plain signals of the top, a verilated packed struct has no
  children for cocotb, plus a clock that starts low) and a `*_cocotb_top.sv`
  that names the signals the python test expects. Nothing of a bus path may be
  pipelined there: a stage makes the reply of the design answer a cycle off the
  latency the bus cycles of the test count. With `-g` the tree verilates with
  `--trace-depth 7` (the trace init of verilator 5.020 declares the parameters
  of the `sksv_ramface_pkg::Ramface` class scopes with codes beyond the table it
  allocated for them and corrupts its own heap; the scopes hold no signal, the
  wave is the same), `run_cocotb` documents it. VHDL remains the reference
  implementation.
- `fw/lib/vhdl/ramface/axi4_ramface_ctrler.vhd` + `fw/lib/vhdl/axi4/axi4_pkg.vhd`:
  AXI4 → ramface bridge, untracked, only its own test bench exercises it.
- `pip/skmap/src/skmap/regio` is a **symlink** to `pip/regio/src/regio`, so
  `import skmap.regio` and `import regio` are the same code (and a `pip install`
  of `regio` shadows nothing). Created with `ln -s` — a checkout on a filesystem
  without symlinks, or a copy, silently forks the protocol implementation.
- Local `pip` metadata versions and installed `skmap-ui` may lag the repo; use
  the code, not `pip show`, as the reference.

## 10. Things that will bite you

- **Latency** of the register bank comes from `skmap_module_ipkg.get_RAMFACE_LATENCY(...)`
  and grows with every external memory and every combined worker; a wrong
  constant in a test bench shows up as garbled or missing replies, not an error.
- **`rc` (read-clear) registers** are an event-handshake: reading them *is* the
  service, writing zero clears. Tools must not clear registers they did not read
  (see `skmap_ui`'s `clear rc` option).
- **Writes never read back**: a write updates the shadow cache, and the tools
  refresh their display from the cache, not with an extra bus read.
- The **regio protocol** request header `sync/flag_we/size/addr` is 8 bytes, little endian, `RQST_SYNC 0x9A` /
  `RPLY_SYNC 0x9B`, size ≤ 65535, address 32 bit, MTU-chunked (default 4096) —
  see `pip/regio/src/regio/tcp.py`. A single TCP server serves one client, which
  is why demos start `regio_proxy_headless.py` when a plot and a TUI run together.
- `.gitignore` hides `build/`, `nvc/`, `*.pickle`, `compile_order.txt`,
  `subprojects` (except `.wrap`), `vivado*` and `pi_session.txt`; generated
  test-bench outputs under `fw/tb/*/*/*/*.py|.vhd|.hpp` **are** tracked, so a
  regeneration shows up in the diff — that is intended and is how a recipe change
  gets reviewed.
