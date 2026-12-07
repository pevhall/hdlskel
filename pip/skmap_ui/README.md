# skmap_ui

A debug user interface for the SkMap protocol.

**WARNING**: this part of the project is still in draft and this part was mostly wirrten by AI. It is supposed to be used for debugging purposes only use at own risk.

A [Textual](https://textual.textualize.io/) TUI for browsing
[skmap](https://github.com/pevhall/hdlskel) register maps.

Pass a real `skmap.Module` (e.g. built with `make_module`) and the app shows:

| view | content |
|------|---------|
| **left tree** | the module tree — top module (as the tree root), kids + external memories, laid out like `Module.print_tree_cached` |
| **right table** | the register map of the selected module — `Addr | T | Acc | Name | Value | Description` (mirrors `Module.print_reg_map_cached` / `RegMapTable`), flags expanded as sub-rows; vector registers can be expanded into one row per vector index (`e`) |
| **bottom log** | an **event log** of the triggered register assets (asserts): every check that finds triggered asserts appends a **timestamped table** block (like `print_table_reg_list(list_reg, title='Asserts')`) — the log grows over time |

The workspace is **tabbed** (keys `9` / `0`, the tab strip shows them as
`9 skmap` / `0 regio`): alongside the **skmap** tab (register map:
tree + table + assert log) there is a **regio tab** hosting the embedded [regio_ui](../regio_ui) log — every regio operation the TUI performs (reads, writes, clear-rc, periodic updates) is shown there and new operations can be sent (see *Regio tab*).  Switching to the regio tab uses the **full page** for it (the register map, value input and assert log all belong to the *skmap* tab and are hidden while the regio tab is shown).  Within the skmap tab each of the three panes can be shown / hidden on its own (`1` / `2` / `3`).

Uses skmap's native vocabulary: `Acc` codes `na/k/ro/rc/rw/wt` in the *Acc*
column, and skmap's notion of a **trigger** (register write).

## Layout & controls

The three panes (on the **skmap** tab) are resizable by **dragging a divider with the mouse**
(between tree/table, and between workspace/log). The boundary between the
**Value** and the **Description** column of the register map drags the same
way: the value column takes the width you drop it at (the description gets
the rest, and a too-narrow / too-wide drag is clamped), and a
**double-click** on that boundary gives the value column its default width
back. On a terminal too narrow to show the **Description** column the
boundary is off the table — scroll the register map first (cursor keys or
shift + mouse wheel) to bring it into view. A read update **never makes a row
shorter**: a value that needs fewer lines keeps its row as tall as it got, so
the rows below it do not jump around while a module is read; **resizing a
column with the mouse is what lets the rows shrink again**. The tree starts
**fully expanded**, and the tree node of the module whose register map is
currently displayed is **highlighted** (bold bright blue).

| key | action |
|-----|--------|
| `enter` | tree: open the register map of the node under the cursor; table: **edit** the value of the row under the cursor (a register, a vector lane or a **flag**, see below) |
| `left` / `right` | collapse / expand the tree node under the cursor (`space` toggles too) |
| `a` | re-run `make_tree()` + `check_assert_tree_cached()` and append the triggered asserts to the log |
| `l` | **log cursor**: move the cursor into the assert log (it does not cycle the assert level any more — that is `L`).  While it is inside the log, `up` / `down` move it over the logged asserts (the log scrolls with it and its border title names the selected one), `enter` moves the register map cursor onto that assert (switching the shown module when needed) and `l` / `escape` / `tab` move the cursor back out of the log, to the panel it came from (see *Assert log*). A **click** on a logged assert moves the cursor there too, a click on another panel leaves the log cursor |
| `L` | cycle the **assert level** (debug → info → warn → error → fatal, it starts at `warn`): asserts below the level are no longer logged (see *Assert log*) |
| `u` | cycle the **update period** (off → 1 → 5 → 30 s): every period the app reads from the device what the settings select (by default the registers of the shown module *and* every register of the tree that carries an assert), re-checks the asserts (appending any triggered ones to the log) and clears the `rc` registers **it read** (see *Assert log*, *Settings palette*) |
| `R` | **read all**: a one-shot read — calls `Module.read_all()` on *every* module (registers + external mem caches, from the device), then re-checks the asserts (appending a block to the log if any are triggered) and updates the shown *Value* cells.  Unlike the periodic update it clears **nothing** and does **not** move the row cursor |
| `r` | **read**: read the currently selected value from the device.  With the **register map** focused it reads the asset under the table cursor (register / flag / external mem) — a flag row (a `RegFlags` or one of its `RFlag` bits) reads the whole `RegFlags` and refreshes **every** flag under it; with the **tree** focused it calls `Module.read_all()` on the module under the tree cursor.  The read refreshes the skmap cache and the shown *Value* cells, and appends a block to the assert log for any read `Reg` / `RFlag` (or module) whose assert is triggered |
| `[` / `]` | **previous positions**: every **write** of a table row (`enter`, including the `rc` clears) and every **individual read** (`r` on a table row) pushes the **address** of the touched asset onto a stack (up to 128 addresses, the oldest is dropped when it would grow past that).  `[` walks the stack back, `]` forward again, showing the register map at that address — the address is resolved over the whole module tree (the same walk as the regio tab's `m` key), so the jump switches the shown module / external mem as needed and the table cursor lands on the row.  Like a browser history the stack does not branch: going back with `[` and then writing / reading again drops the forward entries and ends at the new one |
| `+` / `-` | **step value**: add / subtract the **step increment** (1 by default, set with `s`) to the value under the table cursor and write the result.  The step is done on the **bits** of the register (like the hex display and a hex input, so the `v_convert_wr` / `v_convert_rd` of a recipe are not applied), and the result **wraps** in the width of the value (`0xFF` + 1 = `0x00`, `0x00` - 1 = `0xFF`, a `sint` the same way: `0x7F` + 1 = `0x80` = -128).  A bool / flag is one bit, so there a step is a **toggle** — a single bool, every bit of a flag (a **vector flag** toggles all of its vector indexes), or every flag of a flag register (what the `t` key used to do, `+` / `-` replace it).  A lane row steps just that lane, the header row of a vector (or `ExternalMemVec`) every lane.  Only `rw` / `wt` values can be stepped; a stepped value that does not pass the `v_check` of the register is rejected by the register (logged, the shown value stays).  **Holding the key is safe**: a press only *queues* the step and a single worker runs the queued steps one at a time — each write finishes (updating the register cache) before the next step computes its value from that cache — so the device sees a strictly stepping series of values, never overlapping operations and never the same value written twice in a row |
| `s` | **step increment**: set the increment of the `+` / `-` keys.  The value input line doubles as the prompt (prefilled with the current increment): enter parses a decimal or `0x`-hex number of at least one, esc keeps the current one (a value that does not fit is logged and rejected) |
| `C` | **clear RC**: *write-only* — calls `Module.clear_reg_rc()` on the *shown* module and `Module.clear_assert_tree()` on the top module (clearing the triggered `rc` asserts of the whole tree).  It does **no device reads** and does **not** re-check, so it can neither trigger nor log any new assert (the shown values are refreshed from the cache) |
| `x` | **show hex**: toggle the display of `uint` / `sint` values between **int** (decimal, the default) and **bits** (hex, like the `bits` kind — `sint` values sign-extended to the type's byte width); the input prefill follows the display (see *Display options*) |
| `e` | toggle **expanding vector registers** in the register map into one row per vector index (like the `ExternalMemVec` view, see *Display options*) |
| `shift` + `up` / `down` | in the register map or the tree: move the selected row / the cursor **5** lines at a time (instead of one) |
| `shift` + `left` / `right` | in the register map: scroll horizontally by **5×** the amount a plain `left` / `right` moves the cursor (the cursor does not move); in the tree: scroll horizontally by **5** cells (a plain `left` / `right` expands / collapses the cursor node there instead of scrolling) |
| `1` / `2` / `3` | show / hide a **pane** of the skmap tab: the **module tree** / the **register map** (with the value input line, which edits its rows) / the **assert log**.  The panes that stay **take the freed space** (the tree fills the workspace without the register map, the workspace the page without the log, and a workspace with nothing left in it steps back for the log), and they get their size — the stylesheet one or the one a divider drag left — back when the hidden pane returns.  Hiding the pane that has the focus moves the focus to a pane that stays (the `tab` cycle skips hidden panes too); a pane a key needs is shown again by it — `l` brings a hidden log back, `enter` on a logged assert a hidden register map |
| `/` | open the **settings palette**: the periodic update (on / off, its rate in seconds, what it reads, whether it clears `rc`), the assert log level (stepped with `+` / `-`) and the `+` / `-` step increment.  Everything applies as it is edited, `escape` closes it (see *Settings palette*) |
| `9` / `0` | switch to the **skmap** tab (register map) / the **regio** tab (the embedded regio_ui log — see *Regio tab*); the tab strip shows the labels `9 skmap` / `0 regio` |
| `p` | on the **regio tab**: start / stop **capturing** the regio operation log (the regio_ui view's own key) |
| `m` | on the **regio tab** only: **reg map** — switch to the skmap tab and put the register map cursor on the register that contains the regio address under the cursor (the address of the operations-log row under its cursor, or the address typed in the form's address field, see *Regio tab*).  The vanilla `regio_ui` has no such key, and on the skmap tab it is disabled |

On start the top module is selected (its register map is shown right away),
the assert check runs automatically and the **cursor starts in the module
tree** (`tab` moves it to the register map).

### Editing register values

Pressing `enter` on a register-map row edits its value in the input bar
between the workspace and the log.  The input is **prefilled with the
current value in the very form the row shows** (`0x..` for a `bits` kind,
`0b..` / `True` / `False` for a flag, hex for a `uint` / `sint` while
the `x` hex display is on, decimal otherwise) so it can be edited in
place; input accepts decimal, `0x`-hex and `0b`-binary:

| row's `Acc` | `enter` does |
|------|--------|
| `rw` / `wt` | focuses the input bar and prefills the current value; `enter` writes it to the **device** via `Reg.write_uint` (or `Reg.write_sint` for a `sint` reg); `escape` cancels, `tab` or a click elsewhere abandons the edit (nothing is written) |
| `rc` | **clears** the register immediately (writes zero to the device) |
| `ro` | nothing (read-only; use `r` (read) to read it from the device) |
| `k` / `na` | nothing — the value is hardwired / has no access, so it is never read back |

**Flag rows** (a flag of a `RegFlags` bitfield register, the indented
sub-rows like `ctrl_flag_8` or `ctrl_flag_16_vec`) are edited the same
way and write the **whole** register they share: skmap's
`RFlag.write_bool` / `write_list_bool` read-modify-write the cached
value of the parent register, so every other flag of it keeps its value
(the row of the parent register updates with them).  The input is
prefilled with what the row shows:

| flag row | prefill | writes |
|------|--------|--------|
| a single flag bit | `True` / `False` | `RFlag.write_bool` (the placeholder names the bit) |
| a **vector flag** (`vec_len`) | `0b00000`, one bit per vector index with index 0 right-most (the same order the row prints) | `RFlag.write_list_bool` (the placeholder names the bit range) |
| a flag of an `rc` register | — | enter **clears the whole register** (skmap only ever writes an all-zero value to an `rc` register), like enter on the register's own row |
| a flag of a `k` register | — | nothing (hardwired) |

A single flag takes `1` / `0` (or `true` / `false`, `on` / `off`, `yes` /
`no`), a vector flag a `0b` / decimal / `0x` number of at most `vec_len`
bits; anything else keeps the input open for a fix, nothing is written.
The bits the other flags keep come from the register **cache**, so `r`
(read) first to pick up a change another agent made to the same register.

**`sint` values may be negative**: a signed register / lane accepts a
negative decimal (`-8`) **and** a hex *bit pattern* — a hex value only
has to fit the element width (`elem_w`), and if the MSB of the width
is set the value is negative, like a static cast from unsigned to
signed (a 12-bit `sint`: `0xFF8` → `-8`, `0xFFF` → `-1`; `0xF8` has
the 12-bit MSB clear, so it is `+248`).  Hex that does not fit the
width (`0xFFF8` in 12 bits) or decimal outside the signed range is
rejected in the input bar (it stays open for a fix).  Signed values
are written with `Reg.write_sint` / `write_idx_sint` (the device
holds the two's-complement bits).

**Vector registers** open one input column per vector index instead of
a single input line; each column is prefilled with its current lane
value (`Reg.read_idx_value_cached`) and `enter` writes every lane to
the device with `Reg.write_idx_uint` (or `Reg.write_idx_sint` for
signed lanes — negative values accepted); `escape` cancels and
restores the single input line.  `tab` moves to the next lane input, and a
`tab` past the last one (like a click anywhere else) abandons the edit: the
lane inputs close and the single input line comes back, so the next edit —
a scalar register or the same vector again — opens normally.  With the `e` option on, a vector
register is shown expanded (see *Display options*): `enter` on the
register's own (header) row still opens all lane inputs, while `enter`
on a **lane row** prefills and edits just that lane
(`write_idx_uint(idx, value)` / `write_idx_sint(idx, value)`), and
`enter` on an `rc` lane row clears just that lane.

**Min / max limits**: a register can carry configured `min` / `max`
limits (shown in the Value column as e.g. `(-2 <= v <= 100)`).  A
value outside the limits is rejected **in the input bar** — the same
condition skmap's `Reg.check_value_limit()` raises on, checked locally
so the write is aborted before it reaches the device.  Triggering
such a register (the `action_trigger_selected` method) picks a random
value *within* the limits.

Value cells that are wider than the Value column **wrap over multiple
lines** (auto-height table rows) instead of being clipped; a row is
re-measured when its value changes length.  The Value column is
left-aligned (a right-aligned value looks odd when it wraps).

A flag row is edited in the single input line, never in the per-lane
input row (a vector flag is one row of bits, not a row per vector index).
Device errors are reported on stderr (Python `logging`), never in the
log view.

If a periodic refresh is in progress when a write is made (input bar
`enter`, or an `rc` clear), the write is **held** and only goes
to the device once the refresh has finished — a refresh reads the
whole tree and then clears the `rc` registers, so a write landing in
the middle of it would be observed (or wiped) by the refresh.

### Display options (`x` / `e`)

Two table display options are toggled with keys (the active options
are shown in the table's border title, e.g.
`0x70000000 EDITTOP {…}  (bits, expand vec)`):

* **`x` — value display (hex)**: off (the default) shows `uint` / `sint`
  values as **int** (decimal, `sint` signed); on shows them as
  **bits** (hex, the same zero-padded hex the `bits` kind uses — `sint`
  values sign-extended; the same digit count as skmap's
  `Reg._str_num(v, 16)` = `ceil_div(value_type.width, 4)` hex digits,
  e.g. an 8-bit `-85` as `0xAB`, a 12-bit `-40` as `0xFD8`, a 4-bit
  `-1` as `0xF`).  `bits`
  / `flag` / `char` kinds are unaffected.  The input prefill follows
  the display; the input still accepts decimal, `0x`-hex and `0b`-binary
  (a sign-extended sint hex prefill like `0xFD8` parses back to the
  negative value — see *Editing register values*).  A flag is not
  affected: it is always prefilled the way its row shows it, `0b..` or
  `True` / `False`.
* **`e` — expand vector registers**: off (the default) shows a vector
  register as one row (its value cell shows all lanes); on expands it
  **the same way an `ExternalMemVec` view is shown** — the register's
  own row becomes a header row (full value, all-lane editing) plus
  **one row per vector index** (lane address, `name[idx]`, the lane's
  value via `Reg.read_idx_value_cached` / `read_idx_uint_cached`).  A
  register with a `v_convert` shows the value of the module user of the
  lane (`Reg.read_converted_idx_cached`), the same value the row of the
  register itself shows (the `x` hex display keeps showing the bits of
  the register).
  `enter` on a lane row edits just that lane (`rw`/`wt`) or clears it
  (`rc`, writes zero); `+` / `-` on a lane row step just that lane (a
  bool lane toggles, see *step value*).

### Editing an external mem (`ExternalMemVec`)

An external mem whose value type is a vector is an
`skmap.external_mem.ExternalMemVec`.  Selecting it in the tree opens a
**vec view**: a header row (the border title shows the mem's addr,
type, acc, name and description) plus **one row per vector index**, the
value cells formatted **like the cells of a register lane** (hex for
`bits` and with `x` on, decimal otherwise — see *Display options*) and the
whole mem read from the device on open.  Pressing `enter`:

| row | `enter` does |
|------|--------|
| a lane row, `rw` / `wt` | prefills the input bar with the lane's value; `enter` writes it with `write_idx_uint` (or `write_idx_sint` for signed lanes) |
| the header row, `rw` / `wt` | opens one input column per lane (all prefilled); `enter` writes every lane |
| a lane row, `rc` | writes zero to that lane (`write_idx_uint(idx, 0)`) |
| the header row, `rc` | writes zero to every lane |

A `sint` lane is **masked to its value width and sign extended from it**,
exactly like a register of the same value type: a 12-bit signed lane
stored in a 16-bit element shows `-8` (and `0xFF8` with `x` on), not the
unsigned number of the stored bits (61432).  skmap's
`ExternalMemVec.read_idx_uint_cached` masks the stored bytes to the value
width (`RegVec` does the same, an element can be wider than its value),
and `skmap_ui.app._mem_lane_value` reads the lane through it.

### Clearing `rc` registers (update / `C`)

The `C` key (clear RC) is a **write-only** action: it calls
`Module.clear_reg_rc()` on the *shown* module (the register map only
shows that module) and `Module.clear_assert_tree()` on the top module
(clearing the triggered `rc` asserts of the whole tree).  It performs
**no device reads** and does **not** re-check the asserts, so it can
neither trigger nor log any new assert; the shown *Value* cells are
simply refreshed from the (now updated) cache.

The periodic update (the `u` key) reads what the settings select (see
*Settings palette*: the registers of the module the register map shows,
every register of the tree that carries an assert, or both), re-checks
the asserts (appending to the log), and then clears the
shown module's `rc` registers (`clear_reg_rc()`) and the triggered
asserts of the whole tree (`clear_assert_tree()`) — the same clear
step as `C`, only preceded by a device read + re-check — so the next
update only logs new events.  Only **what the update read** is cleared:
an `rc` register that was not read has not been served, and clearing it
would drop an event the next read never sees.

Whether the update clears at all is the **`clear rc`** box of the
settings palette (`/`), off it skips that clear step and nothing is
cleared:

| `clear rc` | update period (`u`) | reads / re-checks / logs | `clear_reg_rc()` + `clear_assert_tree()` |
|------------|---------------------|--------------------------|------------------------------------------|
| on (default) | off → 1 → 5 → 30 s | yes | **yes** — the next update only logs new events |
| off | off → 1 → 5 → 30 s | yes | **no** — an assert keeps being logged until *someone else* clears it |

Turn it off when other software on the SoC reads (and clears) the `rc`
registers too: skmap_ui then only watches them, so it can never clear an
`rc` register that the other software has not served yet (and loose that
event for it).  The price is that skmap_ui keeps appending the *same*
triggered assert on every tick until whoever owns the clearing clears it
— which is exactly what shows that the event is still unserved.  The
log border title shows `keep RC` while nothing is cleared; cycling the
rate with `u` never changes the box, so a tick never silently starts
clearing again.

## Settings palette (`/`)

The keys of the register map do what they do; the **`/` key** opens a
modal palette with the options they only touch part of (it is modal:
while it is open the keys of the register map do not fire, `escape`
closes it again).  It is one column of **three groups** — `update`,
`assert log`, `step` — each of them a plain form: the name of a field in
its column, the widget that holds it next to it:

```
 update
   ▐X▌ updating   ▐X▌ reg map   ▐X▌ asserts   ▐X▌ clear rc
   rate (s)     [   1   ]

 assert log
   level        warn   + / -

 step
   increment    [   1   ]

        enter / esc: close
```

Every widget applies **as it changes**, so the palette can stay open
while the update it just enabled ticks; a number input applies while it
is typed in and on `enter` (which closes the palette).

| widget | default | what it does |
|--------|---------|--------------|
| `updating` | off | a periodic update runs — the same switch as `u`, which cycles the fixed off / 1 / 5 / 30 s periods while the palette takes any rate |
| `rate (s)` | `1` | the period of that update in **seconds**, any float (`0.05` ticks fast on a simulation, `30` is slow on hardware).  A running update is re-timed at once; a rate <= 0 is refused |
| `reg map` | on | the update reads the registers the register map **currently shows**: the module of its rows (`Module.read_all()`), or the external mem when a mem view is shown |
| `asserts` | on | the update reads **every register of the tree that carries an assert** (a `RegFlags` is read as a whole, its flags are bits of it).  What an assert monitor watches, without reading the registers that can never assert |
| `clear rc` | on | the update clears the `rc` registers **it read** (see *Clearing `rc` registers*).  Off, it only watches them — for a SoC where other software serves those registers |
| `level` | `warn` | the assert log level (the lowest severity the log shows), stepped with `+` / `-` — `L` cycles the same level |
| `increment` | `1` | what `+` / `-` add to / take from a value, an integer >= 1 (`0x`-hex accepted) — `s` prompts for the same value in the input bar |

With **both** `reg map` and `asserts` off the update reads nothing: it
only re-checks the cached values and logs what triggers (no bus traffic,
but also no new values).  With `clear rc` off nothing is cleared.

## Regio tab (embedded regio_ui)

The workspace is tabbed (the strip shows `9 skmap` / `0 regio`, keys
`9` / `0` switch): between the **skmap** tab (the
register map) and the **regio tab**, which embeds the
[regio_ui](../regio_ui) view (the
`Time | Address | Op | Data` operations log, a status line and the
new-operation form).  The regio tab uses the **full page** — the
register map, value input and the assert log all belong to the
*skmap* tab and are hidden while it is shown.  No extra TCP hop is
involved — a `regio_ui.RegioTap` attaches to the same regio device the
TUI itself uses, so:

* every operation the TUI performs (reads, writes, clear-rc, the
  periodic update, …) shows up in the log, and
* the form at the bottom of the tab sends **new** operations (a write,
  a read, a peek at some address) through the same device, serialized
  with the TUI's own traffic.

**Capture**: skmap_ui starts the view **not capturing**, so the
boot-time traffic (tree build, first read-all, assert check) does not
flood the log.  Press `p` on the regio tab to start (and stop) the
capture; the status line shows `capture: on/off`.  (regio_ui started
on its own captures from the start — see its `--no-capture` flag.)

On the regio tab the operations log has the focus: `t` toggles the
form's `wr`/`rd` op, `c` clears the log, `p` toggles the capture, and
`enter` on a log row autofills the form (see the regio_ui docs).  The
footer there shows only `c` (clear — clears the log of the **shown**
tab), `p` (capture) and `m` (reg map): the register-map keys (`r`, `R`,
`a`, `x`, the pane keys `1` / `2` / `3`, the `/` palette, …) are
*disabled* on the regio tab; the tab keys `9` / `0` —
which switch between the tabs — keep working while staying out of the
footer.

**`m` (reg map)** is the regio tab's own key: it switches to the skmap
tab and puts the register map cursor on the register that contains the
regio address under the cursor — the address of the operations-log row
under its cursor, or the address typed in the form's address field (so
`m` is a command there, not text; an address with no register / external
mem behind it is logged and the tab stays put).  The vanilla `regio_ui`
has no use for this key: the address field of the standalone view stays
a plain input, and `m` is typed into it normally.

## Assert log

The bottom log is an **event log, not a snapshot** (append-only): every
assert check — the initial one on start, the `a` key, a periodic
refresh, or `R` (read all) — that finds triggered asserts appends one
block.  A single `r` (read) also appends a block when the asset(s) it
reads have a triggered assert (a register, a `RegFlags` + its flags, or
all of a module's registers):

1. a header line starting with a **time stamp** and the current options:  
   `2026-08-30 05:54:04.519  asserts level >= debug  —  3 triggered, worst: error`, and
2. a table (same columns as the register map: `Addr | T | Acc | Name |
   Value | Description`) with one row per **triggered** assert — the same
   assets/rows as `print_table_reg_list(list_reg, title='Asserts')`.

Assert level names are shown in their `Ass` colors
(`Ass.level.color`, e.g. `error` in `orange_red1`) — the header's log
and worst level, and each value's evaluated level — matching the
colors of the register map view.

Checks without triggered asserts append nothing, so the log **grows
after every refresh that contains triggered asserts** and is otherwise
left alone (`c` clears it).  Because a periodic refresh clears the
triggered `rc` registers after logging them (see below), a refresh only
re-logs an `rc` assert if it was re-triggered in the meantime, while
`ro`/`rw` asserts keep being logged until their value changes.

The log view's border shows the **date and time of the last assert check
and what it found**, plus the current options, e.g.
`asserts (level >= warn)  ·  last check: 2026-08-30 05:54:04  ·  2
triggered, worst error  ·  update: 5 s` (or `update: off`, plus
`·  keep RC` while the update does not clear).  A check that found nothing says
`nothing triggered`, so the empty log of a healthy module is clearly a
check that ran and not an update that never happened.  While the `l` log
cursor is inside the log it also names the assert the cursor is on:
`...  ·  cursor 3/7 SYSCTRL.STATUS`.

### Log cursor (`l`)

A plain log only scrolls; `l` gives it a **cursor over the logged
asserts** (one entry per table row of every logged block). Clicking a
logged assert moves the cursor there as well, so the log can be worked
with the mouse: click the assert, `enter` to see it in the register map.
A click on any other panel (the tree, the register map) leaves the log
cursor again, the highlighted row drawn away with it.

| key | inside the log |
|-----|----------------|
| click | put the cursor on the logged assert at that line (a click on a block header, or anywhere that is not a logged assert, leaves the cursor where it is) |
| click outside the log | leave the log cursor, its highlighted row is drawn away (the same as `l`, `escape` and `tab`) |
| `up` / `down` | move the cursor to the previous / next logged assert — the log scrolls with it, the selected row is drawn reversed and named in the border title |
| `enter` | put the **register map cursor on that assert**: the module / external mem of the assert is shown (its tree node highlighted) and the row cursor lands on its row; the cursor stays inside the log to pick another assert |
| `l`, `escape`, `tab` | leave the log: the cursor goes back to the panel it came from (the tree or the register map) — inside the log `tab` does **not** cycle the two panels |

Outside of the log cursor `up` / `down` keep scrolling the log as usual,
and every other key works as it does with the focus on the panel the
cursor came from.

The log always shows values the way skmap renders them (int for
`uint` / `sint`, hex for `bits`), independent of the table's `x`
display option.

The four options:

| option | CLI | key | effect |
|--------|-----|-----|--------|
| assert level | `--asserts-level {debug,info,warn,error,fatal}` (default `warn`) | `L` | asserts below the level still count for the *worst* level, but are **not** listed in the log — the log starts at `warn`, so it shows what is wrong and not every debug and info assert of the design; the `l` key is the log cursor (see *Log cursor*) |
| update period | `--refresh SECS` (default `0` = off) | `u` (cycles off/1/5/30) | every period the app 1. reads from the device what the settings select (the shown module via `Module.read_all()`, every register of the tree that carries an assert, or both — see *Settings palette*), 2. re-checks the asserts — appending a block to the log if any are triggered — and updates the *Value* cells of the displayed table, and 3. clears the `rc` registers **it read**: those of the *selected* module via `Module.clear_reg_rc()` and, when the assert registers were read, the triggered asserts of the *whole tree* via `Module.clear_assert_tree()`, so the next update only logs **new** events. Register writes made while an update / read-all is in progress are **held** until it has finished (see *Editing register values*) |
| read all | — | `R` | a **one-shot** read: calls `Module.read_all()` on every module (registers + external mem caches, from the device), then re-checks the asserts (appending a block to the log if any are triggered) and updates the shown *Value* cells — clears **nothing** (the `rc` registers stay set) |
| keep rc | — | `/` → `clear rc` | the periodic update clears **nothing** (neither `clear_reg_rc()` nor `clear_assert_tree()`) and only watches the `rc` registers — for a SoC where other software serves them (see *Clearing `rc` registers*) |
| read | — | `r` | reads the currently selected value from the device: the asset under the **register map** cursor (a flag row reads the whole `RegFlags` and refreshes **every** flag under it), or `Module.read_all()` on the **tree**'s selected module — refreshes the skmap cache and the shown *Value* cells, and appends a block to the log for any read `Reg` / `RFlag` (or module) whose assert is triggered |
| step value | — | `+` / `-` | (register map focused) add / subtract the step increment to the bits of the value under the cursor, wrapping in its width (a bool / flag toggles); a lane row steps that lane, a vector header row every lane; held keys queue their steps and are written one at a time (a strictly stepping series, no duplicate consecutive writes) |
| step increment | — | `s` | the increment of the `+` / `-` keys (1 by default); the value input line asks for it (decimal or `0x`-hex, `>= 1`, enter sets / esc keeps) |
| clear RC | — | `C` | writes zero to the `rc` registers of the shown module (`clear_reg_rc()`) and the triggered asserts of the whole tree (`clear_assert_tree()`); **no** device read, **no** re-check |

`make_tree()` is only re-run by `a` (it loads uninitialised kids); the
periodic update, `R` (read all), `r` (read) and `C` work on the
already-built tree, so they never block on an unreadable module.

## Device I/O

All register / flag / external-mem device accesses use skmap's **async
*non-cached* regio reads and writes** (never `*_cached`), so the value
really goes to / comes from the regio — a live TCP server, a simulation,
or a cache file — and skmap's cache is refreshed as a side effect. Each
operation runs in a Textual worker **on the app's event loop** (asyncio
sockets require it), serialized by a lock so the single regio
connection never sees concurrent requests.  A write updates skmap's
cache, and the app refreshes the *Value* cell **from that cache** — it
does **not** read the value back from the device after a write (a write
would only cost an extra bus transaction). Assets with `Acc.k`
(hardwired) or `Acc.na` (no access) are never read from the device at
all (reading them is redundant, or would fault
the firmware).  All of this device traffic is also what the **regio
tab** taps into (see *Regio tab*).

## Install

```bash
# siblings first (they live in this repo's pip/ dir)
pip install ../regio ../skmap ../regio_ui
pip install -e .
```

## Run the demo

The console script builds a small, self-contained demo SoC (a real
`skmap.Module` tree backed by an in-memory fake `Regio`, see
`src/skmap_ui/demo.py`) and opens the TUI:

```bash
skmap-ui          # console script
python -m skmap_ui
```

The demo tree:

```
DEMO_TOP @ 0x40000000
├── 📔 DMEM @ 0x50000000 (external mem, rw, 1024 B)
├── DEMO_SYSCTRL @ 0x40001000
│   ├── STATUS (ro, error assert set → triggers)
│   ├── CTRL   (rw)
│   └── DEMO_UART @ 0x40001100
│       ├── K_BAUD (k)
│       └── RSR    (rc, info assert, not set)
└── DEMO_PMU @ 0x40002000
    └── V_EVENT (rc, info assert set → triggers)
```

plus `K_ID` (k), `V_RESET` (rw) and `FLAGS` (rw flag reg: `f0` with a warn
assert set → triggers, `f1` clear, and `f2` a 3-bit **vector flag** shown
as `0b001`) on the top module itself. On start the log view shows the
three triggered asserts (worst level `error`).

## Use a real module (file or TCP)

The CLI can build the top module from a **skelregi cache file** (via the
`regio` package) or a **live TCP regio**:

```bash
skmap-ui --load-cache-file tree.skmap -I test_skmap_tree_module.py   # cache file
skmap-ui -i <host> -p <port> -a 0x40000000 -I module.py  # live TCP
```

| flag | meaning |
|------|---------|
| `--load-cache-file` | build the module from a skelregi cache file (writes are applied to the in-memory cache) — primarily a debug feature: the cache replays a captured register dump, there is no firmware behind it |
| `-i/--host`, `-p/--port` | connect to a live regio over TCP |
| `-a/--addr` | module regio address (default `0`, decimal or `0x`-prefixed) |
| `-I/--import` | python module name **or** generated skmap module `.py` path to import first (its `skmap.register_Module` calls make the head IDs known); repeatable; replaces the old `-m/--module-file` |
| `--asserts-level` | initial assert level, `warn` by default (see *Assert log*); cycle at runtime with `L` |
| `--refresh` | initial refresh (update) period in seconds, `0` = off (see *Assert log*); cycle at runtime with `u` |
| `--smoke` | headless: start, wait for the assert check, print the result and exit |

With neither `-f` nor `-i`, the built-in demo is used. `regio`'s
`--debug-print-regio` flag is also available.

## Plot registers over time

The pyqtgraph register plot (`skmap_plot_regs`, module
`pip/skmap_plot_regs`) has moved out of this project into its own
project — see `pip/skmap_plot_regs/README.md`. Its
`demo/demo_skmap_plot_regs_sim_cli.sh` / `demo_skmap_plot_regs_sim_class.sh`
scripts run this TUI and the plot side by side on a simulated module.

## Examples

### Example: `demo/demo_skmap_tree_file.sh`

`demo/` contains symlinks `tree.skmap` (the tracked regio image captured
from the tree test bench, `test/data/test_tree.skmap`) and
`test_skmap_tree_module.py` (the module driver generated for the same
recipe); the script runs the TUI against the cache file, no simulation and
no VHDL simulator needed:

```bash
cd demo
bash demo_skmap_tree_file.sh            # interactive TUI on the tree.skmap cache
bash demo_skmap_tree_file.sh --smoke    # headless: prints e.g. "smoke OK: ... worst=passed asserts=0"
```

The image is a snapshot; re-capture it (and the recipe one) with
`bash test/data/generate_test_skmap_files.sh` when a recipe changes.

### Example: live simulation (`demo/demo_skmap_tree_sim.sh`)

The script starts the cocotb testbench
(`fw/tb/vhdl/skmap/tb_py_skmap_tree/run.py -s`), which simulates the module
with nvc and serves it over regio TCP, waits until the server port
accepts connections, then runs the TUI against the live server:

```bash
cd demo
bash demo_skmap_tree_sim.sh     # Ctrl+Q quits and kills the simulation
```

`demo/demo_skmap_recipe_vhdl_sim.sh` is the same for the recipe testbench
(`fw/tb/vhdl/skmap/tb_py_skmap_module_recipe`, the module with the `v_check` /
`v_convert` registers, simulated with nvc).
`demo/demo_skmap_recipe_sv_sim.sh` is the same demo against the SystemVerilog
twin of that testbench (`fw/tb/sv/skmap/tb_py_skmap_module_recipe`, Verilator
+ cocotb, no VHDL simulator needed).

Every trigger / edit then does real regio I/O against the simulation.
The server location can be overridden with `HOST` / `PORT` env vars; both
scripts refuse to start while something is still listening on `PORT` (a
leftover simulation would answer instead of the one they start).  Extra
arguments reach the TUI, as arguments or through `SKMAP_UI_ARGS`, which is
how they run headless:

```bash
bash demo_skmap_tree_sim.sh --smoke
SKMAP_UI_ARGS="--smoke" bash demo_skmap_recipe_vhdl_sim.sh
SKMAP_UI_ARGS="--smoke" bash demo_skmap_recipe_sv_sim.sh
```
Module build and TUI run happen in a single asyncio loop
(`App.run_async()`), so the regio TCP connection created while building
the module stays alive inside the TUI event loop.

## Use your own module (programmatically)

```python
import asyncio
from skmap import make_module
from skmap_ui import SkmapUiApp

async def main():
    # any skmap Regio implementation (see the skmap package)
    regio = ...
    module = await make_module(regio, 0x40000000)
    app = SkmapUiApp(module, asserts_level=Ass.debug, refresh=5.0)
    await app.run_async()    # same event loop as the regio connection

asyncio.run(main())
```

Notes:

- Build the module and run the app in **one asyncio loop**
  (`await app.run_async()`): the regio TCP client is asyncio-based, so a
  connection created while building the module must keep living inside
  the TUI event loop.
- Trigger / edit actions use the non-cached async regio I/O (see
  *Device I/O*), so device accesses never block the UI thread.
- Modules that fail to load (unknown ID) are shown in the tree as
  *Uninitalised module* and asserts of the loaded modules are still checked.

## Develop

```bash
pip install -e '.[dev]'
pytest            # headless smoke tests (no pytest-asyncio needed)
textual run       # dev server
```
