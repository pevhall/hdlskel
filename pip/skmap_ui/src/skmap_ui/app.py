"""Textual TUI for browsing a real ``skmap.Module`` register map.

Layout (skmap tab)::

    +-----------------------------------------------------------+
    | header                                                    |
    +------------------------+----------------------------------+
    | module tree            | register map table of the        |
    | (kids + external mems, | selected module:                 |
    | like print_tree_cached | Addr | T | Acc | Name | Value |  |
    | )                      | Description                      |
    +------------------------+----------------------------------+
    | value input line                                            |
    +-----------------------------------------------------------+
    | log of triggered register assets                          |
    +-----------------------------------------------------------+
    | footer                                                    |
    +-----------------------------------------------------------+

The workspace is **tabbed** (keys ``9`` / ``0`` switch, the strip
shows them as ``9 skmap`` / ``0 regio``): the first tab (``9 skmap``)
is the register map above (tree + table + assert log), the second
(``0 regio``) a **regio tab** hosting the embedded ``regio_ui`` view (its ``RegioUiView``),
which then uses the **full page** (the assert log belongs to the
register-map tab and is not shown on the regio tab).  A
``regio_ui.RegioTap`` attaches to the same regio device this app uses,
so every operation the TUI performs (reads / writes / clear-rc / the
periodic update) is logged on that tab and its form can send new
operations through the same device.  The view starts **not capturing**
so the boot-time traffic does not flood it — the ``p`` key (the view's
own binding) starts / stops the capture; regio_ui run on its own
captures from the start.

The three panes of the skmap tab are shown / hidden with ``1`` / ``2`` /
``3`` (module tree / register map — with the value input line that
edits its rows — / assert log).  The panes that stay take the space a
hidden one frees (see ``_reflow_panes``) and get their size back when it
returns; a pane a key needs is shown again by it (``l`` brings the log
back, enter on a logged assert the register map), and hiding the focused
pane moves the focus to a pane that stays.

The ``/`` key opens the **settings palette**: the periodic update
(on / off, its rate in seconds as any float, and what it reads), the
assert log level and the ``+`` / ``-`` step increment — see the update
options below and :mod:`skmap_ui.settings`.

Pass a real ``skmap.Module`` (e.g. built with ``make_module``):

    from skmap import make_module
    from skmap_ui import SkmapUiApp

    module = await make_module(regio, addr)
    SkmapUiApp(module).run()

On start (and with the ``a`` key) the app runs ``make_tree()`` and
``check_assert_tree_cached()``; the top module's register map is shown
right away and the **cursor starts in the module tree**.  The bottom log
view is an *event log* of the triggered register assets (skmap's
"asserts": registers
/ flags whose value is set and that carry an ``Ass`` level):
every assert check that finds triggered asserts appends one block —
a time stamp followed by a table with one row per triggered assert
(same columns as ``print_table_reg_list``) — so the log grows after
every refresh that contains triggered asserts; checks without
triggered asserts append nothing.  The border title of the log always
shows the date and the time of the last assert check with what it found
(``N triggered, worst X`` / ``nothing triggered``), so it can be seen at
a glance if the last update flagged the asserts, also when it flagged
nothing (which appends no log block).  The register map table mirrors
``print_reg_map_cached`` (skmap's ``RegMapTable``): address, value
type, access, name, value, description; ``k`` registers are shown
(value is fixed, never read from the device).

The log has its own **log cursor** (``l`` key): with the cursor inside
the log ``up`` / ``down`` move it over the logged asserts (the log
scrolls with it and the selected assert is shown in the log's border
title), ``enter`` moves the register map cursor onto that assert (the
shown module is switched when needed) and ``l`` / ``escape`` / ``tab``
move the cursor back out of the log to the panel it was in.  A **click**
on a logged assert moves the log cursor onto it too (see
``log_cursor_click``), so the log can be worked with the mouse; a click on
another panel leaves the log cursor again, the highlighted row drawn away with
it (see ``log_cursor_exit``).

Assert options: ``--asserts-level`` / the ``L`` key selects the
``Ass`` level at which asserts are logged (debug -> info -> warn
-> error -> fatal, it starts at ``warn``; lower levels are still
evaluated, just not
logged).  ``--refresh SECS`` / the ``u`` (update) key periodically
re-reads from the device what the settings select (the ``/`` key: the
registers the register map shows, every register of the tree that
carries an assert, or both — by default both), re-checks all asserts
(logging the triggered ones, if any), updates the register map, then
clears the ``rc`` registers *it read*: all ``rc`` registers of the
*selected* module (``clear_reg_rc()`` — the register map only shows that
module) and — when the assert registers were in the read — the triggered
asserts of the *whole tree* (``clear_assert_tree()`` — the log checks
recursively), so the next refresh only logs new events (0 = off).  Whether
it clears at all is the settings palette's ``clear rc`` box: with it
off, neither ``clear_reg_rc()`` nor ``clear_assert_tree()`` is called —
for a SoC where other software also clears the ``rc`` registers and the
TUI must not clash with it (the log title shows ``keep RC``).  The ``R``
(read all) key
does a one-shot read: it calls ``Module.read_all()`` on *every*
module (registers + external mem caches, from the device), then
re-checks the asserts (appending a block to the log if any are
triggered) and updates the shown values — without clearing anything
and without moving the selected (highlighted) table row.  The ``r``
(read) key reads the currently selected value from the device: with
the register map focused it reads the asset under the table cursor,
and with the tree focused it calls ``Module.read_all()`` on the module
under the tree cursor (the read refreshes the skmap cache, and the
shown value is refreshed from it).  Every write of a table row
(``enter``, including the ``rc`` clears) and every individual read
(``r`` on a table row) pushes the **address** of the touched asset
onto a **previous-position stack** (up to 128 addresses, the oldest is
dropped when it would grow past that); the ``[`` key walks the stack
back and the ``]`` key forward, showing the register map at that
address — the address is resolved over the whole module tree (the same
walk as the regio tab's ``m`` key), so a jump switches the shown
module / external mem as needed and the table cursor lands on the
row.  Like a browser history the stack does not branch: going back
with ``[`` and then writing / reading again drops the forward entries
and ends at the new one.  The ``+`` / ``-`` keys add /
subtract the *step increment* (1 by default, set with the ``s`` key)
to / from the value under the table cursor and write the result.
(Their increment is the ``s`` key's value, which the ``/`` palette
holds as a number box too.)
The step is done on the *bits* of the register (like the hex display
and a hex input) and the result *wraps* in the width of the value (all
ones + 1 is 0, 0 - 1 is all ones), so on a bool / flag — a single bool,
an individual flag bit, a flag register or a vector of them — it is a
toggle (what the ``t`` key used to do, ``+`` / ``-`` replace it); a
lane row steps that lane, the header row of a vector every lane, and a
value that does not pass the ``v_check`` of the register is not
written.  Holding ``+`` / ``-`` is safe: a press only *queues* the
step and a single pump worker runs the steps one at a time (each write
finishes — updating the skmap cache — before the next step computes
its value from that cache), so holding a key writes a strictly stepping
series of values to the device — never overlapping operations, never
the same value twice in a row.  The ``C`` (clear RC) key is *write-only*: it calls ``Module.clear_reg_rc()`` on
the *shown* module and ``Module.clear_assert_tree()`` on the top
module (clearing the triggered ``rc`` asserts of the whole tree); it
performs no device reads and does not re-check the asserts, so it can
neither trigger nor log any new assert (the shown values are just
refreshed from the updated cache).  Register
writes (``enter``) are **held** while a read-all / refresh is in
progress and only go to the device once it has finished.  A value that does not pass a register's
configured ``v_check`` is caught locally (the same condition
``Reg.check_value_limit()`` raises on) and the write is aborted
before it reaches the device.  A register with a recipe value conversion
(see the recipe options ``v_type`` / ``v_check`` / ``v_convert_wr`` /
``v_convert_rd``) is
edited in the domain of the user of the module (the lane rows of an
expanded vector show the value of the user of that lane,
``read_converted_idx_cached``): a decimal input is the
value of the user and the register converts it, a **0x-prefixed (hex)
input sets the bits of the register directly** (the same as the
generated ``<reg>_write_*_raw`` functions, no conversion), so a hex value is
not checked against ``v_check`` (the register checks the user value its bits
stand for).  The description column of such a register starts with the
conversion, eg. ``={ v * 16 }``, in the color of ``Ass.none``.  Device I/O
errors are reported on the console via ``logging`` so the log view only
ever contains triggered asserts.

The tree starts fully expanded; ``enter``
selects the module under the cursor and shows its register map (mirrors
``print_reg_map_cached``), and the node of the module whose register map
is currently shown is highlighted in the tree.  ``left`` / ``right``
collapse / expand the cursor node.  ``shift`` + ``up`` / ``down`` moves
the selected row (register map) / the cursor (tree) 5 lines at a time;
``shift`` + ``left`` / ``right`` scrolls the register map or the tree
horizontally by 5 cells (the register-map cursor is unchanged; in the
tree a plain ``left`` / ``right`` still expands / collapses the node).  ``enter`` on a table row edits the
value of ``rw`` / ``wt`` registers: the input line is prefilled with
the *current* value and can be edited in place (``enter`` to write,
``escape`` to cancel, hex / binary / decimal accepted; a ``sint`` value
may be negative — decimal ``-8`` or hex *bit pattern*, where a hex
value only has to fit the value width and the width-MSB set makes it
negative, like a static cast (``0xFF8`` -> ``-8`` for a 12-bit sint,
written with ``Reg.write_sint``)); a *flag* row (a flag of a
``RegFlags`` register) edits that flag and writes the whole register it
shares: prefilled ``True`` / ``False`` for a single flag, ``0b00000``
for a vector flag (one bit per vector index, index 0 rightmost),
``rc`` flags cleared; a *vector*
register opens one input column per vector index (each prefilled with
the current lane value via ``Reg.read_idx_value_cached``), written
lane by lane with ``Reg.write_idx_uint`` / ``Reg.write_idx_sint``;
``rc`` registers are cleared (writes zero).  An edit that is neither
submitted (``enter``) nor cancelled (``escape``) -- ``tab`` moves the focus
to the next lane input and out of the input row on the last one, a click
moves it anywhere -- is abandoned: the lane inputs are removed and the
single input put back (see ``_abandon_value_edit``), nothing is written.
Long values wrap over multiple lines in the *Value* column, which is
left-aligned.  A read
update only ever makes a row taller, a row that would need fewer lines
keeps the height it reached (the rows below it do not jump around while
a module is read); only resizing a column with the mouse lets the rows
shrink again.  An external mem that is an ``ExternalMemVec`` (vec-typed
external mem)
opens a vec view: a header row (the border title shows the mem's
addr, type, acc, name and description) plus one row per vector index;
the value cells are formatted by the app like the cells of a register
lane (see ``_mem_lane_value`` and ``_bits_str``: a ``sint`` is masked to
its width and sign extended from it, in decimal and in hex — skmap's
``ExternalMemVec`` reads mask to the value width, like ``RegVec`` does).
``enter`` on a lane row edits that lane (written with
``ExternalMemVec.write_idx_uint`` / ``write_idx_sint``), on the
header row it opens one input per lane; ``rc`` lanes are cleared
(writes zero) on ``enter``.  Triggering the selected register row
(``action_trigger_selected`` — no key): writable registers / flags
are *written* (a register with a ``v_check`` picks a random value that
*passes* it), read-only ones are *read* (skmap's "trigger" =
register write).  ``tab`` / ``shift+tab`` move the focus between the
two panels only (the tree and the register map table).  On the **regio
tab** the ``m`` (reg map) key shows the skmap tab with the register that
contains the address under the regio cursor: with the regio operations
log focused that row's address, with the form's address field focused
the address typed in it (the vanilla ``regio_ui`` has no such key).  In
the bits (``x``) display, hex values have ``ceil_div(value_type.width, 4)``
digits and ``sint`` values are sign-extended (a 4-bit -2 shows as
``0xE``).  All
register / flag / mem device accesses use skmap's async *non-cached*
regio reads/writes (never ``*_cached``), so the value really goes to
/ comes from the regio (live TCP server or cache file) and the skmap
cache is refreshed; ``k`` (hardwired) and ``na`` (no access) assets
are never read from the device.  Everything is resizable with the mouse: the
divider between tree and table, the one between the table and the log,
and the boundary between the *Value* and the *Description* column of the
register map (double-click that boundary to give the value column its
default width back).  The ``x`` key toggles the display of ``uint`` / ``sint`` values
between int (decimal) and bits (hex, like the ``bits`` kind — ``sint``
values sign-extended to the type's byte width, e.g. a 12-bit -40 as
``0xFFD8``) — the input prefill follows the display; the ``e`` key
expands vector
registers in the register map into one row per vector index (like the
``ExternalMemVec`` view): ``enter`` on a lane row edits just that lane
(``enter`` on an ``rc`` lane clears it).  The active options are shown
in the table's border title.
"""

from __future__ import annotations

import argparse
import asyncio
import importlib.util
import logging
import random
import sys
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

import regio.cli_utils
import skmap.cli_utils
from regio_ui.tap import RegioTap
from regio_ui.view import RegioUiView
from rich.table import Table
from rich.text import Text
from skmap import (
    Acc,
    Ass,
    ExternalMem,
    Module,
    RFlag,
    Reg,
    RegFlags,
    RegVec,
    ValueKind,
    make_module,
)
from skmap.basic import cast_uint_to_sint
from skmap.external_mem import ExternalMemCached, ExternalMemVec
from textual import actions
from textual import events
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal
from textual.geometry import Region
from textual.widget import Widget
from textual.message import Message
from textual.timer import Timer
from textual.widgets import (
    DataTable,
    Footer,
    Header,
    Input,
    RichLog,
    TabbedContent,
    TabPane,
    Tree,
)

from skmap_ui import __version__
from skmap_ui.settings import SettingsScreen

# register map table column keys (mirror skmap RegMapTable columns)
COL_ADDR, COL_T, COL_ACC, COL_NAME, COL_VALUE, COL_DESC = (
    "addr",
    "t",
    "acc",
    "name",
    "value",
    "desc",
)

# object stored per table row: a register, a flag, or an external mem
RowObj = Union[Reg, RFlag, ExternalMem]

#: assert levels the user can select (``--asserts-level`` / ``L`` key, the
#: default of the app is ``warn``, see ``SkmapUiApp.__init__``)
asserts_levels = (Ass.debug, Ass.info, Ass.warn, Ass.error, Ass.fatal)

#: periodic refresh periods in seconds (``--refresh`` / ``r`` key);
#: None = refresh off
refresh_intervals = (None, 1.0, 5.0, 30.0)


def _timestamp() -> str:
    """Current local time stamp, e.g. ``2025-01-01 12:00:00.123``."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]


def _hex(value: int, width: int) -> str:
    """Hex string with as many digits as the value width has bytes."""
    return f"0x{value:0{-(-width // 4)}X}"


def _regio_desc(regio) -> str:
    """Short human-readable description of a regio device (for the
    regio tab's status line): ``tcp <host>:<port>`` for a TCP client,
    otherwise the device's class name (e.g. a cache)."""
    host = getattr(regio, "host", None)
    port = getattr(regio, "port", None)
    if host is not None and port is not None:
        return f"tcp {host}:{port}"
    return type(regio).__name__


def _mem_lane_value(mem: ExternalMemVec, idx: int) -> int:
    """Value of one ``ExternalMemVec`` lane for the decimal display: the
    value the lane's type says, a ``sint`` masked to the value width and
    sign extended from it — the same value a register lane of that type
    reads as (skmap masks in ``ExternalMemVec.read_idx_uint_cached``, an
    element can be wider than its value; see ``_bits_str`` for the hex
    form of it)."""
    if mem.value_type.kind is ValueKind.sint:
        return mem.read_idx_sint_cached(idx)
    return mem.read_idx_uint_cached(idx)


def _bits_str(value: int, width: int, kind: ValueKind) -> str:
    """Hex string for the bits display of a ``width``-bit value.

    With as many hex digits as ``ceil_div(width, 4)`` (half the type's
    bit width), and, for ``sint``, *sign-extended* to that width — so
    negative numbers show as their (positive) two's complement hex:
    a 4-bit -2 shows as ``0xE``, a 4-bit -1 as ``0xF``, a 12-bit -40
    as ``0xFD8``.
    """
    hex_digits = -(-width // 4)  # ceil_div(width, 4)
    v = value & ((1 << width) - 1)
    if kind is ValueKind.sint and v & (1 << (width - 1)):
        v |= (1 << (hex_digits * 4)) - (1 << width)
    return f"0x{v:0{hex_digits}X}"


#: a one bit value written as a word, the way skmap shows it (True/False)
_TRUE_WORDS = frozenset(("1", "true", "t", "yes", "y", "on"))
_FALSE_WORDS = frozenset(("0", "false", "f", "no", "n", "off"))


def _bool_word(text: str) -> Union[int, None]:
    """``1`` for a true word (``true`` / ``t`` / ``yes`` / ``y`` / ``on`` /
    ``1``), ``0`` for a false word, None for anything else."""
    t = text.strip().lower()
    if t in _TRUE_WORDS:
        return 1
    if t in _FALSE_WORDS:
        return 0
    return None


def _flag_str(flag: RFlag) -> str:
    """Current value of a flag, exactly as its row shows it: ``True`` /
    ``False`` for a single flag bit, ``0b`` plus one bit per vector index
    for a vector flag (index 0 rightmost, like a binary number — the same
    order ``RFlag._value_rich_str`` prints)."""
    if flag.vec_len is None:
        return "True" if flag.read_bool_cached() else "False"
    return "0b" + "".join(
        "1" if bit else "0" for bit in flag.read_list_bool_cached()[::-1]
    )


def _flag_toggled(flag: RFlag) -> Union[bool, list[bool]]:
    """Value that toggles a flag: the inverted bit of a single flag, every
    bit of a vector flag inverted (like a flag register, which toggles all
    of its flags)."""
    if flag.vec_len is None:
        return not flag.read_bool_cached()
    return [not bit for bit in flag.read_list_bool_cached()]


def _parse_flag(flag: RFlag, text: str) -> Union[bool, list[bool], None]:
    """Value input of a flag row: the bits of the flag as an int — a
    ``0b``-binary literal (what the row shows), decimal or ``0x``-hex, with
    vector index 0 as the least significant bit — or a word for a single
    bit (``true`` / ``on`` / ...).

    Returns the value ``RFlag.write_bool`` (a single bit) /
    ``RFlag.write_list_bool`` (a vector flag) takes, or None when the text
    is not a value that fits the flag (its bits)."""
    width = 1 if flag.vec_len is None else flag.vec_len
    word = _bool_word(text) if width == 1 else None
    if word is not None:
        return word != 0
    try:
        value = int(text.strip(), 0)   # 0b.. / 0x.. / decimal
    except ValueError:
        return None
    if not 0 <= value < (1 << width):
        return None
    if flag.vec_len is None:
        return value != 0
    return [bool(value & (1 << idx)) for idx in range(flag.vec_len)]


def _is_raw_write(reg, text: str) -> bool:
    """Does ``text`` write the bits of ``reg`` directly?

    A 0x-prefixed (hex) input of a register with a recipe value conversion
    sets the bits of the register as typed, it does *not* go through the
    conversion (the same as the generated ``<reg>_write_*_raw``
    functions).  A decimal input stays in the domain of the user of the
    module and is converted.
    """
    return (
        isinstance(reg, Reg)
        and reg.has_v_convert
        and _is_hex_literal(text.strip())
    )


def _assert_value_str(obj: Union[Reg, RFlag]) -> str:
    """Plain (markup-free) value string of a triggered assert asset."""
    if isinstance(obj, RFlag):
        return Text.from_markup(obj._value_rich_str()).plain
    return Text.from_markup(obj.read_rich_str_cached()).plain


def _is_hex_literal(text: str) -> bool:
    """True if ``text`` is a 0x-prefixed integer literal (``int(t, 0)``
    with a hex prefix, optionally signed)."""
    return text.strip().lower().lstrip("+-").startswith("0x")


@dataclass
class _LogBlock:
    """One appended block of the assert log.

    The block keeps the pieces written to the log (its header line and
    the table of triggered asserts) plus the triggered asset of every
    table row — the ``l`` log cursor selects one of those rows, and
    ``enter`` shows it in the register map (see ``AssertLog``).
    """

    header: Text
    table: Table
    assets: list = field(default_factory=list)
    #: content line of the log the first row of `assets` is drawn on, the rows
    #: below it one line each (see `SkmapUiApp.log_cursor_click`, a click in the
    #: log picks the assert at its line). -1 when the block did not render as one
    #: line per row (a description that wraps) or was written before the size of
    #: the log was known, then the rows of this block have no click position.
    first_row_line: int = -1


class AssertLog(RichLog):
    """The triggered-assert log, with the ``l`` log cursor.

    A plain :class:`~textual.widgets.RichLog` only scrolls, so it has no
    cursor of its own: the app keeps the logged asserts (one per table
    row of every :class:`_LogBlock`) and this widget hands the keys over
    to it while the log cursor is *inside* the log (see
    :meth:`SkmapUiApp.action_log_cursor`) — ``up`` / ``down`` move the
    cursor over the logged asserts, ``enter`` asks the app to highlight
    the selected assert in the register map and ``l`` / ``escape`` /
    ``tab`` ask it to leave the log again.

    NB: the base RichLog has no cursor and no ``key_up`` / ``key_down``
    handler of its own — it takes those keys as the ``scroll_up`` /
    ``scroll_down`` *bindings* it inherits from ScrollableContainer.  So
    while the log cursor is not inside the log every handler below
    returns False (key not handled), the key falls through to those
    bindings and the log keeps scrolling as it always did.

    A click on a logged assert does the same as moving the cursor to it (see
    :meth:`SkmapUiApp.log_cursor_click`), so the log can be driven with the
    mouse: click the assert, then ``enter`` to see it in the register map.
    """

    def _cursor_in_log(self) -> bool:
        """Is the app's log cursor currently inside this log?"""
        app = self.app
        return isinstance(app, SkmapUiApp) and app._log_nav

    def _nav_key(self, event: events.Key, action: str, *args) -> bool:
        """Run one of the app's log cursor actions.

        Returns False (key not handled) when the log cursor is not inside
        the log, which lets the key through to the plain RichLog bindings
        — that is how ``up`` / ``down`` keep scrolling the log.
        """
        if not self._cursor_in_log():
            return False
        event.stop()
        getattr(self.app, action)(*args)
        return True

    def key_up(self, event: events.Key) -> bool:
        return self._nav_key(event, "log_cursor_move", -1)

    def key_down(self, event: events.Key) -> bool:
        return self._nav_key(event, "log_cursor_move", 1)

    def key_enter(self, event: events.Key) -> bool:
        return self._nav_key(event, "log_cursor_select")

    def key_l(self, event: events.Key) -> bool:
        return self._nav_key(event, "log_cursor_exit")

    def key_escape(self, event: events.Key) -> bool:
        return self._nav_key(event, "log_cursor_exit")

    def key_tab(self, event: events.Key) -> bool:
        # inside the log, tab leaves the log instead of cycling panels
        return self._nav_key(event, "log_cursor_exit")

    def _key_shift_tab(self, event: events.Key) -> bool:
        return self._nav_key(event, "log_cursor_exit")


class ModuleTree(Tree):
    """Module tree with left/right arrow expand/collapse of the cursor node.

    The base :class:`~textual.widgets.Tree` already binds ``enter`` to
    select the node under the cursor (which shows the module register
    map) and ``space`` to toggle expansion; this adds plain ``left`` /
    ``right``.  ``auto_expand`` is disabled so that selecting a node is
    pure selection (no expand/collapse side effect).  The node whose
    register map is currently shown is *highlighted* (see
    :meth:`set_highlighted`).
    """

    BINDINGS = [
        Binding("left", "node_collapse", "Collapse", show=False),
        Binding("right", "node_expand", "Expand", show=False),
    ]

    #: style of the node whose register map is currently shown
    HIGHLIGHT = "bold bright_blue"

    def __init__(self, label, **kwargs) -> None:
        super().__init__(label, **kwargs)
        self.auto_expand = False
        #: node whose register map is currently shown (highlighted)
        self.highlighted: Tree.Node | None = None

    def set_highlighted(self, node: Tree.Node | None) -> None:
        """Highlight the node whose register map is being shown."""
        if self.highlighted is node:
            return
        old = self.highlighted
        self.highlighted = node
        if old is not None:
            old.refresh()  # re-render the old line (un-highlight it)
        if node is not None:
            node.refresh()  # re-render the new line (highlight it)

    def render_label(self, node, base_style, style):
        text = super().render_label(node, base_style, style)
        if node is self.highlighted:
            text.stylize(self.HIGHLIGHT)
        return text

    def action_node_collapse(self) -> None:
        node = self.cursor_node
        if node is not None and node.children:
            node.collapse()

    def action_node_expand(self) -> None:
        node = self.cursor_node
        if node is not None and node.children:
            node.expand()

    def _key_shift_up(self, event: events.Key) -> bool:
        """'shift+up' on the tree: move the cursor 5 lines up.

        Overrides the base Tree's 'shift+up' (previous sibling) so the
        selected line moves by 5 instead of one sibling.
        """
        self._move_cursor_by(5, up=True)
        event.stop()
        return True

    def _key_shift_down(self, event: events.Key) -> bool:
        """'shift+down' on the tree: move the cursor 5 lines down."""
        self._move_cursor_by(5, up=False)
        event.stop()
        return True

    def _move_cursor_by(self, n: int, up: bool) -> None:
        """Move the tree cursor ``n`` lines up or down (clamped)."""
        if self.cursor_line < 0:
            return
        last = len(self._tree_lines) - 1  # noqa: SLF001
        target = max(0, min(self.cursor_line - (n if up else -n), last))
        self.cursor_line = target
        self.scroll_to_line(target, animate=False)

    def _key_shift_left(self, event: events.Key) -> bool:
        """'shift+left' on the tree: scroll horizontally by 5 cells.

        Overrides the base Tree's 'shift+left' (cursor to parent); the
        cursor node does not move (only the view scrolls).
        """
        for _ in range(5):
            self.scroll_left(animate=False)
        event.stop()
        return True

    def _key_shift_right(self, event: events.Key) -> bool:
        """'shift+right' on the tree: scroll horizontally by 5 cells."""
        for _ in range(5):
            self.scroll_right(animate=False)
        event.stop()
        return True

    def key_tab(self, event: events.Key) -> bool:
        """'tab' on the tree: next panel (the register map table).

        The screen's default tab binding (checked with priority) would
        move the focus to the next focusable widget (value input / log);
        this handler runs first (on the focused widget) and stops the
        event so only the two panels are cycled.
        """
        self.app.action_focus_next_panel()
        event.stop()
        return True

    def _key_shift_tab(self, event: events.Key) -> bool:
        """'shift+tab' on the tree: previous panel (the register map table)."""
        self.app.action_focus_previous_panel()
        event.stop()
        return True


class RegMapTable(DataTable):
    """Register map table where ``enter`` requests editing the row.

    The table's built-in ``enter`` binding (``select_cursor``) is
    overridden: instead of posting a row-selected message it posts
    :attr:`EditRequested`, which the app uses to open the value editor
    for the cursor row.
    """

    class EditRequested(Message):
        """Posted when ``enter`` is pressed on the table."""

    #: how many lines 'shift+up' / 'shift+down' move the cursor
    _SHIFT_ROW_STEP = 5

    #: width (in cells) the Value column is built with; drag the boundary
    #: with the Description column to change it (see the app's mouse
    #: handlers), double-click the boundary to get this width back
    VALUE_COL_DEFAULT = 22
    #: the narrowest the Value column can be dragged
    VALUE_COL_MIN = 6
    #: cells that must stay out of the Value column when dragging, so the
    #: description does not disappear completely
    VALUE_COL_KEEP = 12

    def value_col_width(self) -> int:
        """Current width (in cells) of the Value column."""
        return int(self.columns[COL_VALUE].width)

    def set_value_col_width(self, width: int) -> None:
        """Make the Value column ``width`` cells wide (content, without the
        padding of the cells); the Description column takes what is left.

        The width is a property of the column, so it stays when the table
        is rebuilt (another module selected, a display option toggled).
        """
        # the value column must not swallow the visible part of the table
        limit = max(
            self.VALUE_COL_MIN,
            self.size.width
            - self._col_local_x(COL_VALUE)
            - 2 * self.cell_padding
            - self.VALUE_COL_KEEP,
        )
        self._set_value_col_width(
            min(max(int(width), self.VALUE_COL_MIN), int(limit))
        )

    def reset_value_col_width(self) -> None:
        """Back to the width the table is built with."""
        self._set_value_col_width(self.VALUE_COL_DEFAULT)

    def _set_value_col_width(self, width: int) -> None:
        """Set the width of the Value column and redraw the whole table.

        The rows of a DataTable are cached as rendered strips, and the cache
        key does not contain the column widths: without clearing that cache,
        only a row that is re-rendered for another reason (the cursor or the
        hover moving over it) would show the new width, all the other rows
        would keep the old Value | Description split.

        The height of an auto-height row is only measured when the row is
        added, so every row is re-measured here too: a value / description
        cell that wraps to a different number of lines at the new width
        changes the height of its row.
        """
        col = self.columns[COL_VALUE]
        col.auto_width = False        # a fixed width (not the content width)
        col.width = width
        self._require_update_dimensions = True    # the total width changed
        self._clear_caches()
        # re-measure the auto-height rows at the new width: the DataTable
        # only measures rows whose height is 0 (a row with a height keeps
        # rendering at exactly that many lines), so the heights go back
        # to 0 first — _update_dimensions then renders the rows and
        # stores the resulting height in row.height
        auto_rows = [key for key, row in self.rows.items() if row.auto_height]
        for key in auto_rows:
            self.rows[key].height = 0
        self._update_dimensions(auto_rows)
        self.refresh(layout=True)

    def value_col_width_for_pointer(
        self, screen_x: int, scroll_x: int | None = None
    ) -> int:
        """Width of the Value column when its right boundary is dragged to
        ``screen_x``.  The padding cells of the two columns are not part of
        the width, so grabbing the boundary does not move it.

        ``scroll_x`` is the horizontal scroll the drag started at: making the
        column narrower can make the whole table fit the table area, and then
        the scroll is reset by Textual.  Measuring against the scroll of the
        grab (instead of the current one) keeps the width of the column
        coupled to the pointer, instead of chasing that reset - which would
        otherwise collapse the column to its minimum.
        """
        return (
            int(screen_x)
            - self._to_screen_x(self._col_local_x(COL_VALUE, scroll_x))
            - 2 * self.cell_padding
        )

    def _col_local_x(self, col_key: str, scroll_x: int | None = None) -> int:
        """x of the left edge of the cells of a column, in the scrolled
        content coordinates of the table (``scroll_x`` overrides the current
        horizontal scroll, see ``value_col_width_for_pointer``)."""
        index = self.get_column_index(col_key)
        if index is None:
            return 0
        if scroll_x is None:
            scroll_x = self.scroll_x
        return int(self._get_column_region(index).x - scroll_x)

    def _to_screen_x(self, local_x: int) -> int:
        """Screen x of an x in the content coordinates of the table."""
        return int(self.region.x + self.gutter.left + local_x)

    def value_col_boundary_screen_x(self) -> int:
        """Screen x of the line between the Value and the Description
        column, the one a mouse drag moves (the right edge of the cells of
        the Value column)."""
        return self._to_screen_x(self._col_local_x(COL_DESC))

    def action_select_cursor(self) -> None:
        self.post_message(self.EditRequested())

    def _key_shift_up(self, event: events.Key) -> bool:
        """'shift+up' on the table: move the selected row 5 lines up."""
        self._move_cursor_by(self._SHIFT_ROW_STEP, up=True)
        event.stop()
        return True

    def _key_shift_down(self, event: events.Key) -> bool:
        """'shift+down' on the table: move the selected row 5 lines down."""
        self._move_cursor_by(self._SHIFT_ROW_STEP, up=False)
        event.stop()
        return True

    def _move_cursor_by(self, n: int, up: bool) -> None:
        """Move the table cursor ``n`` rows up or down (clamped, column
        kept, scrolled into view)."""
        if not self.rows:
            return
        n_rows = len(self.rows)
        target = max(0, min(self.cursor_row + (-n if up else n), n_rows - 1))
        self.move_cursor(row=target, column=self.cursor_column, scroll=True)

    def _key_shift_left(self, event: events.Key) -> bool:
        """'shift+left' on the table: scroll horizontally by 5× the
        amount a plain 'left' moves the cursor (the cursor does not
        move, only the view scrolls)."""
        try:
            for _ in range(self._SHIFT_ROW_STEP):
                super(RegMapTable, self).action_scroll_left()
        except actions.SkipAction:
            pass
        event.stop()
        return True

    def _key_shift_right(self, event: events.Key) -> bool:
        """'shift+right' on the table: scroll horizontally by 5× the
        amount a plain 'right' moves the cursor (cursor unchanged)."""
        try:
            for _ in range(self._SHIFT_ROW_STEP):
                super(RegMapTable, self).action_scroll_right()
        except actions.SkipAction:
            pass
        event.stop()
        return True

    def key_tab(self, event: events.Key) -> bool:
        """'tab' on the table: next panel (the module tree).

        The screen's default tab binding (checked with priority) would
        move the focus to the next focusable widget (value input / log);
        this handler runs first (on the focused widget) and stops the
        event so only the two panels are cycled.
        """
        self.app.action_focus_next_panel()
        event.stop()
        return True

    def _key_shift_tab(self, event: events.Key) -> bool:
        """'shift+tab' on the table: previous panel (the module tree)."""
        self.app.action_focus_previous_panel()
        event.stop()
        return True


class ValueInput(Input):
    """Input line for a new register value.

    ``enter`` submits (posts ``Input.Submitted``); ``escape`` cancels
    the edit (posts :attr:`Canceled`).  ``tab`` does neither, it only moves
    the focus (to the next lane input, out of the input row on the last
    one): the app closes the edit when the focus leaves the row, see
    :meth:`SkmapUiApp.on_descendant_blur`.
    """

    BINDINGS = Input.BINDINGS + [
        Binding("escape", "cancel_edit", "Cancel", show=False),
    ]

    class Canceled(Message):
        """Posted when the user cancels the edit with ``escape``."""

    def action_cancel_edit(self) -> None:
        self.post_message(self.Canceled())


class RegioAddrInput(Input):
    """The regio tab's address field, as skmap_ui uses it.

    An :class:`~textual.widgets.Input` consumes every printable key, so
    an app-level ``m`` binding never reaches the form while this field is
    focused (the vanilla ``regio_ui`` view uses a plain ``Input``, and
    there ``m`` is typed like any other character).  skmap_ui swaps this
    subclass in (see :meth:`SkmapUiApp._install_regio_addr_hook`) so that
    ``m`` asks the app to show the entered address in the skmap register
    map instead — see :meth:`SkmapUiApp.action_locate_regmap`.
    """

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "m":
            event.stop()
            event.prevent_default()
            self.app.action_locate_regmap()  # type: ignore[attr-defined]
            return
        await super()._on_key(event)


class SkmapUiApp(App):
    """Register map browser for a real ``skmap.Module`` tree."""

    TITLE = "skmap_ui"
    SUB_TITLE = f"register map explorer v{__version__}"

    CSS = """
    #tabs { height: 1fr; }
    TabPane { height: 1fr; }
    /* the registers pane stacks workspace / value inputs / assert log:
       3fr + 1fr (the log keeps min-height rows) — fractional units so
       the stack always fills the pane exactly (a fixed % of the pane
       plus the log's min-height would overflow on short terminals) */
    #workspace { height: 3fr; }
    #modules { width: 35%; border: round $primary; }
    #registers { width: 1fr; border: round $accent; }
    /* the cursor_type="row" cursor spans the whole row: a subtle
       background tint + a bold cell so the selected row (not just
       the selected cell) stands out */
    #registers > .datatable--cursor {
        background: $accent 25%;
        color: $foreground;
        text-style: bold;
    }
    #value-inputs { height: 3; }
    #value-input { width: 100%; border: round $warning; }
    #value-inputs .lane { width: 1fr; border: round $warning; }
    #log { height: 1fr; min-height: 7; border: round $success; }
    """

    BINDINGS = [
        ("a", "check_asserts", "Check asserts"),
        ("c", "clear_log", "Clear log"),
        # 'L' cycles the assert level, 'l' moves the cursor into the log
        # (see AssertLog) — the shift key is what distinguishes the two
        ("L", "cycle_asserts_level", "Assert level"),
        ("l", "log_cursor", "Log cursor"),
        ("R", "read_all_modules", "Read all"),
        ("r", "read_selected", "Read"),
        # the previous-position stack: '[' steps back through the rows
        # written (enter) or read individually (r), ']' steps forward
        # again (see _hist_push_asset / action_hist_back / action_hist_fwd)
        ("left_square_bracket", "hist_back", "Back"),
        ("right_square_bracket", "hist_fwd", "Fwd"),
        ("+", "value_step_up", "v++"),
        ("-", "value_step_down", "v--"),
        ("s", "set_step_value", "Step"),
        ("u", "cycle_refresh", "Update"),
        ("C", "clear_triggered", "Clear RC"),
        ("x", "toggle_value_bits", "Hex"),
        ("e", "toggle_expand_vec", "Expand vec"),
        ("m", "locate_regmap", "Reg map"),
        ("/", "settings", "Settings"),
        # the pane keys show / hide a pane of the skmap tab; the tab keys
        # are 9 / 0 so that 1 / 2 / 3 are free for them
        ("1", "toggle_tree", "Tree"),
        ("2", "toggle_reg_map", "Reg map"),
        ("3", "toggle_log", "Log"),
        ("9", "show_skmap_tab", "skmap tab"),
        ("0", "show_regio_tab", "regio tab"),
        Binding("enter", "edit_selected_value", "Edit value", show=False),
        # NB: tab / shift+tab are NOT app bindings — the screen's default
        # tab binding (checked with priority) would beat them and move the
        # focus to the value input / log.  Instead the two panels (tree /
        # table) each install a key_tab / _key_shift_tab handler (see
        # ModuleTree / RegMapTable) that cycles between the two panels only.
        # NB: 'm' (reg map) is only enabled on the regio tab (see
        # check_action), and the regio address field consumes printable
        # keys, so there RegioAddrInput handles the key instead.
    ]

    #: the value input line's default placeholder — a class constant so
    #: the 's' step-increment prompt can restore it (see
    #: action_set_step_value / on_input_submitted)
    _VALUE_PLACEHOLDER = (
        "enter: edit (rw/wt) / clear (rc) | L: assert level | "
        "l: log cursor | u: update (/ for its settings) | "
        "R: read all | r: read | "
        "+/-: step value | s: step increment | C: clear RC | tab: panels | "
        "a: check asserts | x: show hex | "
        "e: expand vec | 0: regio view"
    )

    #: mouse hit-zone (cells) around a pane divider that starts a drag
    _RESIZE_EDGE = 3
    #: two presses on the value | description boundary within this many
    #: seconds are a double-click: the value column width is reset
    _DBL_CLICK_TIME = 0.4

    def __init__(
        self,
        top_module: Module,
        *,
        asserts_level: Ass = Ass.warn,
        refresh: float | None = None,
    ) -> None:
        super().__init__()
        self.top_module = top_module
        # the log starts at `warn`: what ends up in the log while the app runs is
        # what a user did wrong, not every debug and info assert of the design
        # ('L' cycles the level, the border title of the log always shows it)
        self.asserts_level = asserts_level
        # NB: must NOT be named "refresh" — that would shadow App.refresh()
        # and break Textual internals (e.g. screen removal when the keys
        # screen is closed: parent.refresh(layout=True) -> TypeError).
        self.refresh_period = refresh
        # whether the periodic update clears what it read
        # (``Module.clear_reg_rc()`` / ``Module.clear_assert_tree()``, see
        # _refresh_worker).  The '/' settings palette holds it as its
        # 'clear rc' box: with it off skmap_ui only watches the rc
        # registers, so it does not clash with other software that owns
        # the rc clears
        self._update_clears_rc = True
        # the settings palette (the '/' key, see skmap_ui.settings) holds
        # the update options: 'updating' (the update_enabled property, off
        # by default — the app does not touch the device on its own), the
        # 'rate' in seconds (a free float; the 'u' key cycles the
        # refresh_intervals list and set it on the way), the 'reg map' /
        # 'asserts' boxes (what the update reads: the registers the
        # register map shows / every register of the tree that carries an
        # assert) and the 'RC' box (the _update_clears_rc above)
        self.update_rate: float = 1.0
        self.update_reg_map: bool = True
        self.update_asserts: bool = True
        # the size a pane had before _fill_pane() gave it its whole
        # container (a hidden neighbour freed the space), so showing that
        # neighbour back restores it: widget id + size -> the old value
        self._pane_sizes: dict[str, object] = {}
        # the 'l' log cursor (see AssertLog): the logged asserts per block,
        # the cursor index into them, and the focus to restore on leaving
        self._log_blocks: list[_LogBlock] = []
        self._log_nav = False
        self._log_nav_idx = -1
        self._log_nav_return = None
        self._refresh_timer: Timer | None = None
        self.last_asserts: list[Union[RFlag, Reg]] = []
        self.last_worst_ass: Ass = Ass.passed
        self.asserts_checked = False
        # time of the last assert check, shown in the border title of the
        # logged asserts (the point: see at a glance when the last update ran
        # and whether it flagged anything)
        self.last_assert_time: Optional[datetime] = None
        # height per table row reached so far: an update only ever grows a
        # row, a row shrinks only when the user resizes a column with the
        # mouse (see _update_row_value and _release_row_heights)
        self._row_min_height: dict[str, int] = {}
        self._asserts_checking = False
        self._log_lines: list[str] = []
        self._row_keys: list[str] = []
        self._row_objs: dict[str, RowObj] = {}
        self._row_module: Module | None = None
        # None, or what a mouse drag moves: "h" (workspace | log), "v"
        # (tree | registers) or "col" (value | description column)
        self._drag: str | None = None
        # last mouse press on a column boundary: ((x, y), time), to detect
        # the double-click that resets the value column width
        self._col_click: tuple[tuple[int, int], float] | None = None
        # horizontal scroll of the table when a column drag was grabbed
        self._col_drag_scroll: int | None = None
        # one regio connection on one event loop: serialize device I/O
        self._regio_lock = asyncio.Lock()
        # '+' / '-' key steps queued as (obj, key, idx, delta) jobs, run
        # one at a time by a single pump worker (_step_pump): each write
        # (and its cache update) finishes before the next step starts, so
        # holding a key writes a strictly stepping series of values and
        # never writes the same value twice in a row (the stepped value
        # is computed when the job RUNS, not when the key was pressed)
        self._step_queue: list[tuple[RowObj, str, int | None, int]] = []
        self._step_pumping = False
        # the '+' / '-' step increment, 1 by default — the 's' key sets
        # it (the value input line doubles as the prompt, _step_prompt)
        self._step_value = 1
        self._step_prompt = False
        # the table row to restore the cursor to after a tree-rebuild
        # re-select (set by the read-all / assert-check workers): the
        # re-select's NodeSelected message is processed *after* the
        # worker's own restore, so it restores the cursor there instead
        # of rebuilding the table (which would reset the cursor)
        self._restore_cursor_key: str | None = None
        # set while no periodic refresh is in flight.  Register writes
        # (enter / t) wait on this, so a write is never made in the
        # middle of a refresh: a refresh reads the whole tree and then
        # clears the rc registers, so a write landing inside it would
        # be observed (or wiped) by the refresh.  The write is held
        # until the refresh has finished.
        self._refresh_idle = asyncio.Event()
        self._refresh_idle.set()
        # last value strings shown in the register map (row key -> plain
        # text), plus the value-column padding used when the table was
        # built.  Used to skip DataTable.update_cell() for unchanged
        # values: every update_cell() call bumps the table's _update_count,
        # which invalidates its whole render cache, so per-tick no-op
        # updates would re-render the table and grow its caches
        # (memory churn).
        self._row_value_str: dict[str, str] = {}
        # ExternalMemVec view: row key -> vec index of the lane rows
        # (the header row's key is _mem_view_header)
        self._row_mem_idx: dict[str, int] = {}
        self._mem_view_header: str | None = None
        # (row key, lane index) the input line is currently editing
        # (index None = every lane: the header row of a vec mem view);
        # the row's obj is an ExternalMemVec or a Reg (a lane row of an
        # expanded vector register)
        self._edit_lane: tuple[str, int | None] | None = None
        # vector register lane rows of the shown module map (row key ->
        # vector index), filled while _expand_vec is on
        self._row_reg_idx: dict[str, int] = {}
        # the external mem currently shown in the table (None: a module
        # map is shown)
        self._row_mem: ExternalMem | None = None
        # value display: False = int (decimal for uint / sint),
        # True = bits (hex, like the bits kind) — the 'x' key
        self._value_bits = False
        # the currently shown tab (the first pane is active at boot);
        # used to ignore the initial TabActivated message so it does not
        # steal the initial table focus (see on_tabbed_content_tab_activated)
        self._active_tab = "tab-registers"
        # the embedded regio_ui view (the regio tab); set in compose
        self._regio_view: RegioUiView | None = None
        # register map: expand vector registers into one row per vector
        # index (like the ExternalMemVec view) — the 'e' key
        self._expand_vec = False
        # the previous-position stack (the '[' / ']' keys): every write
        # of a table row (enter) and every individual read (r) pushes the
        # address of the touched asset, '[' walks back through those
        # addresses, ']' forward again — the addresses are resolved over
        # the module tree with _asset_at, so a history jump also switches
        # the shown module / external mem (like the regio tab's 'm' key)
        self._hist_addr: list[int] = []
        # index of the position the user is currently viewing, len(hist)
        # - 1 right after a push, an earlier entry after a '['; -1 only
        # while the stack is empty
        self._hist_pos = -1

    # ------------------------------------------------------------------
    # layout
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        yield Header()
        # the embedded regio_ui view (the regio tab): a RegioTap
        # watches this app's regio device, so every register operation
        # the TUI performs shows up in its log (and its form can send
        # operations of its own).  It starts **not capturing** so the
        # boot-time traffic (tree build, first read-all, assert check)
        # does not flood the log; the `p` key starts / stops capturing
        # (regio_ui running on its own starts capturing right away)
        self._regio_view = RegioUiView(
            backend_desc=_regio_desc(self.top_module._regio),
            capture=False,
            id="regio-view",
        )
        with TabbedContent(id="tabs"):
            with TabPane("9 skmap", id="tab-registers"):
                with Horizontal(id="workspace"):
                    yield ModuleTree(self.top_module.name(), id="modules")
                    yield RegMapTable(id="registers")
                with Horizontal(id="value-inputs"):
                    yield ValueInput(
                        id="value-input",
                        placeholder=self._VALUE_PLACEHOLDER,
                    )
                # the assert log lives inside the registers pane (not
                # below the tabs): the regio tab then uses the full
                # page and shows no assert log
                yield AssertLog(id="log", markup=True, min_width=0)
            with TabPane("0 regio", id="tab-regio"):
                # the embedded regio_ui view fills the whole page
                # (the registers pane's workspace / inputs / log are
                # all hidden while this tab is shown)
                yield self._regio_view
        yield Footer()

    def on_mount(self) -> None:
        self.tree_view = self.query_one("#modules", ModuleTree)
        self.table = self.query_one("#registers", RegMapTable)
        self.value_input = self.query_one("#value-input", ValueInput)
        self.value_inputs = self.query_one("#value-inputs", Horizontal)
        self.log_view = self.query_one("#log", AssertLog)
        self.workspace = self.query_one("#workspace", Horizontal)
        self.header = self.query_one(Header)
        self.footer = self.query_one(Footer)
        self.tabs = self.query_one(TabbedContent)

        # the regio tab's tap: reports every operation that flows
        # through the app's regio device (register reads / writes,
        # clear-rc, the periodic update) to the view, and sends the
        # view's form operations through it (serialized on the app's
        # regio lock)
        self._regio_tap = RegioTap(
            self.top_module._regio,
            on_op=self._regio_view.op_started,
            on_done=self._regio_view.op_done,
            runner=self._regio,
        )
        self._regio_view.sender = self._regio_tap
        self._regio_view.set_status("regio tap")

        self.table.zebra_stripes = True
        # highlight the whole row of the cursor cell (not just the cell)
        self.table.cursor_type = "row"
        for key, label, width in (
            (COL_ADDR, "Addr", 12),
            (COL_T, "T", 8),
            (COL_ACC, "Acc", 8),
            (COL_NAME, "Name", 24),
            (COL_VALUE, "Value", RegMapTable.VALUE_COL_DEFAULT),
            (COL_DESC, "Description", None),
        ):
            self.table.add_column(label, key=key, width=width)

        root_node = self._build_tree()
        self._force_lines()
        self._update_log_title()
        if root_node is not None:
            # show the top module's register map right away — directly,
            # not via the select_node's (async) NodeSelected message:
            # with the tab strip that message is processed a beat later,
            # which would leave the table empty for a moment at boot
            self.tree_view.select_node(root_node)
            self._show_module(self.top_module)
        # the module tree gets the initial focus — the cursor starts
        # where the browsing starts, and tab / shift+tab cycle the two
        # panels from there.  NB: never the value input line, an Input
        # consumes the printable keys and would swallow the single-key
        # shortcuts l / r / x
        self.tree_view.focus()
        self._install_regio_addr_hook()
        self._set_refresh_timer()
        self.run_worker(self._check_asserts(), name="check_asserts", exclusive=False)

    # ------------------------------------------------------------------
    # tree view (mirrors Module.print_tree_cached)
    # ------------------------------------------------------------------

    def _build_tree(self):
        # textual 8.x trees show the (otherwise hidden) root node, and it
        # starts collapsed — use it as the top module's node and expand it
        self.tree_view.clear()
        root_node = self.tree_view.root
        root_node.set_label(self.top_module.to_one_line_rich_str())
        root_node.data = self.top_module
        root_node.expand()
        self._add_tree_children(root_node, self.top_module)
        return root_node

    def _add_tree_children(self, parent_node, module: Module) -> None:
        for mem in module.arr_external_mem:
            parent_node.add(
                f"📔 [green]{hex(mem.base_addr)}[/green] [cyan]{mem.name}[/cyan] "
                f"[blue]{mem.acc} {mem.size} B[/blue]",
                data=mem,
            )
        for ii, kid in enumerate(module.kids_cached()):
            if kid is None:
                parent_node.add(
                    f"📕 [green]{hex(module._kid_addrs[ii])}[/green] "
                    "[red]Uninitalised module[/red]"
                )
            else:
                # start fully expanded (like print_tree_cached output)
                child_node = parent_node.add(
                    kid.to_one_line_rich_str(),
                    data=kid,
                    expand=True,
                )
                self._add_tree_children(child_node, kid)

    def _force_lines(self) -> None:
        # force the (lazy) line rebuild so node._line values are up to date
        _ = self.tree_view._tree_lines  # private but stable

    def _node_for(self, obj) -> Tree.Node | None:
        if self.tree_view.root.data is obj:
            return self.tree_view.root

        def walk(node: Tree.Node):
            for child in node.children:
                if child.data is obj:
                    return child
                found = walk(child)
                if found is not None:
                    return found
            return None

        return walk(self.tree_view.root)

    def on_tree_node_selected(self, event: Tree.NodeSelected) -> None:
        data = event.node.data
        if isinstance(data, Module):
            if (
                self._restore_cursor_key is not None
                and self._row_module is data
                and self.tree_view.highlighted is not None
                and event.node.data is self.tree_view.highlighted.data
            ):
                # a tree rebuild re-selecting the already-shown module
                # (the read-all / assert-check workers do this after
                # rebuilding the tree): keep the table as is — only
                # the highlight moves — and restore the cursor the
                # worker remembered (this message is processed after
                # the worker's own restore, so it must not be lost).
                # NB: compare by module (data), not node identity — the
                # rebuild creates fresh Tree.Node objects.  NB: also
                # require the module to be the *shown* one: a restore
                # key set by the boot assert check must not swallow
                # the very first selection (which has to build the
                # table).
                self.tree_view.set_highlighted(event.node)
                self._restore_table_cursor(self._restore_cursor_key)
                return
            self.tree_view.set_highlighted(event.node)
            self._show_module(data)
        elif isinstance(data, ExternalMem):
            self.tree_view.set_highlighted(event.node)
            self._show_mem(data)
        # uninitialised module nodes have no register map; pressing 'a'
        # (check asserts) builds the module tree first

    # ------------------------------------------------------------------
    # register map table (mirrors RegMapTable.add_module)
    # ------------------------------------------------------------------

    def _view_options_suffix(self) -> str:
        """Border title suffix with the active display options ('v' / 'e').

        NB: parentheses, not brackets — the border title is rich markup
        and a ``[bits]`` suffix would be parsed as (and swallowed by) a
        style tag.
        """
        opts = []
        if self._value_bits:
            opts.append("bits")
        if self._expand_vec:
            opts.append("expand vec")
        return f"  ({', '.join(opts)})" if opts else ""

    def _reg_value_text(self, reg: Reg) -> Text:
        """Rich value cell of a register's own row (a header row when
        the register is expanded).

        Follows the ``x`` display toggle: when on, ``uint`` / ``sint``
        values are shown as bits (hex, like the ``bits`` kind — sint
        values sign-extended to the type's byte width) instead of int.
        """
        kind = reg.value_type.kind
        if self._value_bits and kind in (ValueKind.uint, ValueKind.sint):
            if reg.value_type.is_vec:
                values = reg.read_list_uint_cached()
                return Text(
                    "[ "
                    + ", ".join(
                        _bits_str(v, reg.value_type.width, kind) for v in values
                    )
                    + " ]"
                )
            return Text(_bits_str(reg.read_uint_cached(), reg.value_type.width, kind))
        return Text.from_markup(reg.read_rich_str_cached())

    def _reg_lane_value_text(self, reg: Reg, idx: int) -> Text:
        """Rich value cell of one lane row of an expanded vector
        register (see ``_reg_value_text``).

        A register with a value conversion shows the value of the module
        user of the lane (``read_converted_idx_cached``), the same value the
        row of the register itself shows, not the value of the register.
        """
        kind = reg.value_type.kind
        if self._value_bits and kind in (ValueKind.uint, ValueKind.sint):
            return Text(
                _bits_str(reg.read_idx_uint_cached(idx), reg.value_type.width, kind)
            )
        if reg.has_v_convert:
            return Text(str(reg.read_converted_idx_cached(idx)))
        return Text(str(reg.read_idx_value_cached(idx)))

    def _mem_lane_value_text(self, mem: ExternalMemVec, idx: int) -> Text:
        """Rich value cell of one ExternalMemVec lane, formatted like a
        register lane (see ``_reg_lane_value_text``): hex with the ``x``
        display on and for a ``bits`` mem (a ``sint`` sign extended to the
        hex digits, see ``_bits_str``), decimal otherwise (see
        ``_mem_lane_value``)."""
        vt = mem.value_type
        if vt.kind is ValueKind.bits or (
            vt.kind in (ValueKind.uint, ValueKind.sint) and self._value_bits
        ):
            return Text(_bits_str(mem.read_idx_uint_cached(idx), vt.width, vt.kind))
        return Text(str(_mem_lane_value(mem, idx)))

    def _reg_desc_text(self, reg: Reg) -> Text:
        """Rich description cell: a register with a recipe value conversion
        starts with the conversion (``={ v * 16 }``) in the color of
        ``Ass.none``, the same text as the skmap reg map (see
        ``Reg.v_convert_marker``)."""
        marker = reg.v_convert_marker()
        if not marker:
            return Text(reg.desc, style="blue")
        return Text.assemble((marker, Ass.none.color), (reg.desc, "blue"))

    def _reg_rows(self, reg: Reg) -> list[tuple[tuple, RowObj, int | None]]:
        """Table rows for a register: the register's own row, plus one
        row per vector index while ``_expand_vec`` is on (like the
        ExternalMemVec view), plus the flag sub-rows of a RegFlags.

        Each row is (cells, obj, vector index or None).
        """
        rows: list[tuple[tuple, RowObj, int | None]] = [
            (
                (
                    Text(hex(reg.addr), style="cyan"),
                    Text(reg.value_type_str(), style="blue"),
                    Text(str(reg.acc), style="blue"),
                    Text(reg.name, style="cyan"),
                    self._reg_value_text(reg),
                    self._reg_desc_text(reg),
                ),
                reg,
                None,
            )
        ]
        if (
            self._expand_vec
            and isinstance(reg, RegVec)
            and reg.value_type.kind
            in (ValueKind.uint, ValueKind.sint, ValueKind.bits)
        ):
            # one row per vector index (like the ExternalMemVec view)
            for idx in range(reg.value_type.vec_len):
                rows.append(
                    (
                        (
                            Text(
                                hex(reg.addr + idx * reg.elem_offset),
                                style="cyan",
                            ),
                            Text("", style="blue"),
                            Text("", style="blue"),
                            Text(f"{reg.name}[{idx}]", style="cyan"),
                            self._reg_lane_value_text(reg, idx),
                            Text("", style="blue"),
                        ),
                        reg,
                        idx,
                    )
                )
        if isinstance(reg, RegFlags):
            for f in reg.flags:
                rows.append(
                    (
                        (
                            Text("-", style="dim"),
                            Text("b", style="blue"),
                            Text(str(f.bit), style="blue"),
                            Text(f.name, style="cyan"),
                            Text.from_markup(f._value_rich_str()),
                            Text(f.desc, style="blue"),
                        ),
                        f,
                        None,
                    )
                )
        return rows

    def _mem_row(self, mem: ExternalMem) -> tuple[tuple, ExternalMem, None]:
        return (
            (
                Text(hex(mem.base_addr), style="cyan"),
                Text(mem.value_type_str(), style="blue"),
                Text(str(mem.acc), style="blue"),
                Text(mem.name, style="cyan"),
                Text(f"(Mem size:{mem.size} B)", style="dim"),
                Text(mem.desc, style="blue"),
            ),
            mem,
            None,
        )

    def _show_module(self, module: Module) -> None:
        self._row_module = module
        self._row_mem = None
        self._row_keys = []
        self._row_objs = {}
        self._row_value_str = {}
        self._row_mem_idx = {}
        self._row_reg_idx = {}
        self._mem_view_header = None
        self._edit_lane = None
        # the rows of another module have nothing to do with the heights the
        # rows of this one reached (their keys are r0, r1, ...)
        self._row_min_height.clear()
        self.table.clear(columns=False)

        rows: list[tuple[tuple, RowObj, int | None]] = []
        for reg in module.arr_reg_k:
            rows.extend(self._reg_rows(reg))
        for reg in module.arr_reg_var:
            rows.extend(self._reg_rows(reg))
        for mem in module.arr_external_mem:
            rows.append(self._mem_row(mem))

        for ii, (cells, obj, idx) in enumerate(rows):
            key = f"r{ii}"
            # remember the shown value so refreshes can skip update_cell()
            # for unchanged values (keeps the table render cache warm)
            self._row_value_str[key] = cells[4].plain
            # height=None: auto-height row, so a long value wraps over
            # multiple lines instead of being clipped (value column is
            # left-aligned: a right-aligned value looks odd when it
            # wraps over two lines)
            self.table.add_row(*cells, key=key, height=None)
            self._row_keys.append(key)
            self._row_objs[key] = obj
            if idx is not None:
                # a lane row of an expanded vector register
                self._row_reg_idx[key] = idx
        if rows:
            self.table.move_cursor(row=0, column=0)
        self.table.border_title = (
            module.info_line_str() + self._view_options_suffix()
        )

    def _show_mem(self, mem: ExternalMem) -> None:
        self._row_module = None
        self._row_mem = mem
        self._row_keys = []
        self._row_objs = {}
        self._row_value_str = {}
        self._row_mem_idx = {}
        self._row_reg_idx = {}
        self._mem_view_header = None
        self._edit_lane = None
        # the rows of another module have nothing to do with the heights the
        # rows of this one reached (their keys are r0, r1, ...)
        self._row_min_height.clear()
        self.table.clear(columns=False)
        if isinstance(mem, ExternalMemVec):
            self._show_mem_vec(mem)
            return
        cells, obj, _ = self._mem_row(mem)
        self._row_value_str = {"r0": cells[4].plain}
        self.table.add_row(*cells, key="r0", height=None)
        self._row_keys.append("r0")
        self._row_objs["r0"] = obj
        self.table.move_cursor(row=0, column=0)
        self.table.border_title = (
            f"{hex(mem.base_addr)} {mem.name} ({mem.acc}, {mem.size} B)"
            + self._view_options_suffix()
        )

    def _show_mem_vec(self, mem: ExternalMemVec) -> None:
        """ExternalMemVec view: a header row plus one row per vector
        index.  The border title contains the mem's addr, type, acc,
        name and description; the lane value cells are read with
        ``read_idx_rich_str_cached()`` and written with
        ``write_idx_uint`` / ``write_idx_sint`` (see the docstring)."""
        self._mem_view_header = "r0"
        cells, obj, _ = self._mem_row(mem)
        self.table.add_row(*cells, key="r0", height=None)
        self._row_keys.append("r0")
        self._row_objs["r0"] = obj
        self._row_value_str["r0"] = cells[4].plain
        for idx in range(mem.vec_len()):
            key = self._mem_lane_key(idx)
            lane_cells = (
                Text(hex(mem.base_addr + idx * mem.elem_size), style="cyan"),
                Text("", style="blue"),
                Text("", style="blue"),
                Text(f"{mem.name}[{idx}]", style="cyan"),
                self._mem_lane_value_text(mem, idx),
                Text("", style="blue"),
            )
            self.table.add_row(*lane_cells, key=key, height=None)
            self._row_keys.append(key)
            self._row_objs[key] = mem
            self._row_mem_idx[key] = idx
            self._row_value_str[key] = lane_cells[4].plain
        self.table.move_cursor(row=0, column=0)
        self.table.border_title = (
            f"{hex(mem.base_addr)} {mem.value_type_str()} {mem.acc} "
            f"{mem.name} — {mem.desc}"
            + self._view_options_suffix()
        )
        # the lane cells start from the (possibly stale / empty) cache:
        # read the whole mem from the device and refresh them
        self._run_regio(
            self._read_mem_vec_async(mem), name=f"read {mem.name}"
        )

    async def _read_mem_vec_async(self, mem: ExternalMemVec) -> None:
        """Read the whole vec mem from the device, then refresh the lane
        cells (if the view is still shown)."""
        try:
            await self._regio(mem.read(0, mem.size))
        except Exception as err:  # noqa: BLE001
            logging.warning("read of %s failed: %s", mem.name, err)
            return
        for key, idx in self._row_mem_idx.items():
            if self._row_objs.get(key) is mem:
                self._update_row_value(key, self._mem_lane_value_text(mem, idx))

    @staticmethod
    def _mem_lane_key(idx: int) -> str:
        """Table row key of lane ``idx`` in an ExternalMemVec view."""
        return f"r{idx + 1}"

    # ------------------------------------------------------------------
    # asserts: check, append log, periodic refresh, clear triggered
    # ------------------------------------------------------------------

    def _remember_table_cursor(self) -> str | None:
        """The key of the table row the cursor is on (or None)."""
        if 0 <= self.table.cursor_row < len(self._row_keys):
            return self._row_keys[self.table.cursor_row]
        return None

    def _restore_table_cursor(self, key: str | None) -> None:
        """Move the table cursor back to ``key`` (when it still exists
        in the rebuilt table)."""
        if key is not None and key in self._row_objs:
            self.table.move_cursor(row=self._row_keys.index(key), column=0)

    async def _check_asserts(self) -> None:
        """'a' key / on start: build the tree and re-check all asserts."""
        if self._asserts_checking:
            return
        self._asserts_checking = True
        log_f: list[Union[RFlag, Reg]] = []
        try:
            try:
                await self.top_module.make_tree()
            except Exception as err:  # noqa: BLE001
                logging.warning(
                    "make_tree failed: %s — checking loaded modules only", err
                )
            if self._kids_loaded(self.top_module):
                worst = self.top_module.check_assert_tree_cached(
                    self.asserts_level, log_f
                )
            else:
                worst = self._check_asserts_partial(self.top_module, log_f)
            self._note_assert_check(worst, log_f)
            self._refresh_shown_values()
            # remember the shown table row: the tree rebuild (and the
            # re-select that follows it) must not move the cursor.  The
            # re-select's NodeSelected message is processed *after* this
            # method returns, so the restore happens there (see
            # on_tree_node_selected); the restore here covers the
            # no-reselect case only.
            cur_key = self._remember_table_cursor()
            self._restore_cursor_key = cur_key
            root_node = self._build_tree()
            self._force_lines()
            # re-select the module that was on show (tree was rebuilt);
            # the NodeSelected it posts is processed after this method
            # returns and restores the cursor there (see
            # on_tree_node_selected); the restore here covers the
            # no-reselect case
            if self._row_module is not None:
                node = self._node_for(self._row_module)
                if node is not None:
                    self.tree_view.select_node(node)
            elif root_node is not None:
                self.tree_view.select_node(root_node)
            self._restore_table_cursor(cur_key)
        except Exception as err:  # noqa: BLE001
            logging.warning("check asserts failed: %s", err)
        finally:
            self._asserts_checking = False

    async def _recheck_asserts(self, rebuild: bool = False) -> None:
        """Re-check asserts from cached values (no make_tree; with
        ``rebuild`` the tree is rebuilt first, so newly loaded kids
        are included too)."""
        if self._asserts_checking:
            return
        self._asserts_checking = True
        log_f: list[Union[RFlag, Reg]] = []
        try:
            # remember the shown table row: the tree rebuild (and the
            # re-select that follows it) must not move the cursor
            cur_key = self._remember_table_cursor() if rebuild else None
            if rebuild:
                try:
                    await self.top_module.make_tree()
                except Exception as err:  # noqa: BLE001
                    logging.warning(
                        "make_tree failed: %s — checking loaded modules only",
                        err,
                    )
                self._build_tree()
                self._force_lines()
                # re-select the shown module (the read-all may have
                # loaded new kids, so the tree was rebuilt).  Its
                # NodeSelected message is processed *after* this method
                # returns, so the cursor restore happens there (see
                # on_tree_node_selected); the restore here covers the
                # no-reselect case only.
                self._restore_cursor_key = cur_key
                if self._row_module is not None:
                    node = self._node_for(self._row_module)
                    if node is not None:
                        self.tree_view.select_node(node)
                else:
                    self.tree_view.select_node(self.tree_view.root)
                self._restore_table_cursor(cur_key)
            if self._kids_loaded(self.top_module):
                worst = self.top_module.check_assert_tree_cached(
                    self.asserts_level, log_f
                )
            else:
                worst = self._check_asserts_partial(self.top_module, log_f)
            self._note_assert_check(worst, log_f)
            self._refresh_shown_values()
        except Exception as err:  # noqa: BLE001
            logging.warning("re-check asserts failed: %s", err)
        finally:
            self._asserts_checking = False

    @staticmethod
    def _kids_loaded(module: Module) -> bool:
        return all(kid is not None for kid in module.kids_cached())

    def _check_asserts_partial(self, module: Module, log_f: list) -> Ass:
        """Like check_assert_tree_cached, but tolerates None kids."""
        worst = module.check_assert_cached(self.asserts_level, log_f)
        for kid in module.kids_cached():
            if kid is None:
                continue
            kid_worst = self._check_asserts_partial(kid, log_f)
            if kid_worst > worst:
                worst = kid_worst
        return worst

    # ------------------------------------------------------------------
    # assert log (appended blocks: time stamp + table of triggered asserts)
    # ------------------------------------------------------------------

    def _note_assert_check(self, worst: Ass, log_f: list) -> None:
        """Remember what the last assert check found and when it ran.

        The border title of the logged asserts shows the date and time of
        the last check with what it found (see _update_log_title), so it can
        be seen at a glance if the last update flagged the asserts, also when
        it flagged nothing (a log block is only appended when something
        triggered, see _append_assert_log)."""
        self.last_asserts = list(log_f)
        self.last_worst_ass = worst
        self.asserts_checked = True
        self.last_assert_time = datetime.now()
        self._update_log_title()
        self._append_assert_log(worst, log_f)

    def _append_assert_log(self, worst: Ass, log_f: list) -> None:
        """Append a time-stamped block of the triggered asserts to the log.

        The log is append-only: one block per assert check that found
        triggered asserts — the time stamp first, then one row per
        triggered assert (register or flag) in the same column layout
        as ``print_table_reg_list``.  So the log grows after every
        refresh that contains triggered asserts; checks without
        triggered asserts append nothing.  The assert level names are
        shown in their ``Ass`` colors (the header's log level and
        worst level, and the evaluated level of each value) — the
        same colors as the register map view.
        """
        if not log_f:
            return
        level = self.asserts_level
        header = (
            f"{_timestamp()}  asserts level >= {level.name}  —  "
            f"{len(log_f)} triggered, worst: {worst.name}"
        )
        # same header with the assert level names in their Ass colors
        # (like the register map view)
        rich_header = Text()
        rich_header.append(f"{_timestamp()}  asserts level >= ")
        rich_header.append(level.name, style=level.color)
        rich_header.append(f"  —  {len(log_f)} triggered, worst: ")
        rich_header.append(worst.name, style=worst.color)
        lines = [header]
        for item in log_f:
            if isinstance(item, RFlag):
                reg = item.reg_flags
                lines.append(
                    f"{hex(reg.addr)}  b{item.bit}  {str(reg.acc)}  "
                    f"{reg.name}.{item.name}  {_assert_value_str(item)}  "
                    f"{item.desc}"
                )
            else:
                lines.append(
                    f"{hex(item.addr)}  {item.value_type_str()}  "
                    f"{str(item.acc)}  {item.name}  "
                    f"{_assert_value_str(item)}  {item.desc}"
                )
        self._log_lines.extend(lines)

        # the log keeps track of the line every triggered assert is drawn on, a
        # click in the log selects it (see log_cursor_click). The header comes
        # first, so its height has to be measured before the table goes in.
        log = self.log_view
        before_header = len(log.lines)
        log.write(rich_header)
        header_lines = len(log.lines) - before_header
        table = Table(expand=True, pad_edge=False, box=None)
        table.add_column("Addr", justify="right", style="cyan", no_wrap=True)
        table.add_column("T", justify="right", style="blue", no_wrap=True)
        table.add_column("Acc", style="blue", no_wrap=True)
        table.add_column("Name", style="cyan")
        table.add_column("Value", justify="right", style=Ass.none.color)
        table.add_column("Description", style="blue", ratio=1)
        for item in log_f:
            if isinstance(item, RFlag):
                reg = item.reg_flags
                table.add_row(
                    hex(reg.addr),
                    f"b{item.bit}",
                    str(reg.acc),
                    f"{reg.name}.{item.name}",
                    # same colored markup as the register map view
                    Text.from_markup(item._value_rich_str()),
                    item.desc,
                )
            else:
                table.add_row(
                    hex(item.addr),
                    item.value_type_str(),
                    str(item.acc),
                    item.name,
                    # same colored markup as the register map view
                    Text.from_markup(item.read_rich_str_cached()),
                    item.desc,
                )
        # one line for the column names, then one line per triggered assert: that
        # is where the rows of this block are drawn
        first_row_line = len(log.lines) + 1
        before_table = len(log.lines)
        log.write(table)
        if len(log.lines) - before_table != 1 + len(log_f) or not header_lines:
            # a row that wrapped over more than one line, or a write that was only
            # deferred (the size of the log was not known yet): no line to point at
            first_row_line = -1
        # the log keeps its own model of what it wrote, one asset per
        # table row: the 'l' log cursor selects one of those rows (see
        # AssertLog / _log_render)
        self._log_blocks.append(
            _LogBlock(
                header=rich_header,
                table=table,
                assets=list(log_f),
                first_row_line=first_row_line,
            )
        )

    def _update_log_title(self) -> None:
        """Border title of the log pane: the date and time of the last
        assert check with what it found, the current assert option values,
        plus where the 'l' log cursor sits."""
        if self.last_assert_time is None:
            checked = "last check: never"
        else:
            # the whole point of the time stamp: the last update and what it
            # flagged, also when it flagged nothing
            checked = (
                f"last check: {self.last_assert_time:%Y-%m-%d %H:%M:%S}"
                + (
                    f"  ·  {len(self.last_asserts)} triggered, "
                    f"worst {self.last_worst_ass.name}"
                    if self.last_asserts
                    else "  ·  nothing triggered"
                )
            )
        update = (
            f"update: {self.refresh_period:g} s"
            if self.refresh_period
            else "update: off"
        )
        if self.refresh_period and not self._update_clears_rc:
            # the 'clear rc' box is off: the update leaves the clears alone
            update += "  ·  keep RC"
        cursor = ""
        if self._log_nav:
            # the log cursor is inside the log: show the selected assert
            entries = self._log_entries()
            if 0 <= self._log_nav_idx < len(entries):
                block, row = entries[self._log_nav_idx]
                asset = self._log_blocks[block].assets[row]
                # a flag is named through its register (like the log rows)
                name = (
                    f"{asset.reg_flags.name}.{asset.name}"
                    if isinstance(asset, RFlag)
                    else asset.name
                )
                cursor = (
                    f"  ·  cursor {self._log_nav_idx + 1}/{len(entries)} {name}"
                )
        self.log_view.border_title = (
            f"asserts (level >= {self.asserts_level.name})  ·  {checked}  ·  "
            f"{update}{cursor}"
        )

    def _update_row_value(self, key: str, value: Text) -> None:
        """Update a register map value cell, unless the value is unchanged.

        Skipping no-op updates keeps the DataTable render cache warm: every
        update_cell() call bumps the table's _update_count, which
        invalidates its whole cell/row/line render cache, so per-tick no-op
        updates would re-render the table and grow its caches (memory churn).
        """
        old = self._row_value_str.get(key)
        plain = value.plain
        if old == plain:
            return
        self._row_value_str[key] = plain
        self.table.update_cell(key, COL_VALUE, value, update_width=True)
        # auto-height rows are only measured when they are added: if the
        # new value needs a different number of lines, re-measure the row
        row = self.table.rows.get(key)
        if (
            row is not None
            and row.auto_height
            and old is not None
            and len(old) != len(plain)
        ):
            # A row is measured again, but an update never makes it shorter:
            # a value that loses a line (an assert goes away, a number gets
            # smaller) keeps the row as tall as it was, so the rows below it
            # do not jump around while the module is read.  Only a manual
            # column resize releases the minimum again (_release_row_heights).
            row.height = 0
            self.table._update_dimensions([key])  # noqa: SLF001
            keep = self._row_min_height.get(key, 0)
            if row.height < keep:
                # the new value needs fewer lines: the row keeps the height it
                # reached.  It has to be set after the measurement, measuring
                # again would give the height of the content back.
                row.height = keep
                self.table._clear_caches()  # noqa: SLF001
                self.table._update_dimensions([])  # noqa: SLF001 (virtual size)
            self._row_min_height[key] = row.height
            self.table.refresh(layout=True)

    def _release_row_heights(self) -> None:
        """Let the rows measure themselves again, a manual column resize.

        An update only grows a row (see _update_row_value); the height a row
        reached is its minimum until the user changes the width of a column
        with the mouse.  Then the rows are allowed to shrink again, the same
        value needs fewer lines in a wider value column.

        Nothing to do when no row grew into the memory, a mouse-move during a
        drag calls it for every event.
        """
        if not self._row_min_height:
            return
        self._row_min_height.clear()
        keys = []
        for key, row in self.table.rows.items():
            if row.auto_height and row.height != 0:
                row.height = 0
                keys.append(key)
        if keys:
            # height 0 is what makes the table measure the content again
            self.table._clear_caches()  # noqa: SLF001
            self.table._update_dimensions(keys)  # noqa: SLF001
        self.table.refresh(layout=True)

    def _update_reg_rows(self, reg: Reg) -> None:
        """Update all the value cells of a register in the shown table:
        its own row and, when expanded (``_expand_vec``), its lane
        rows."""
        for key, obj in self._row_objs.items():
            if obj is reg and key in self._row_reg_idx:
                self._update_row_value(
                    key, self._reg_lane_value_text(reg, self._row_reg_idx[key])
                )
            elif obj is reg:
                self._update_row_value(key, self._reg_value_text(reg))

    def _update_flags_reg_rows(self, reg_flags: RegFlags) -> None:
        """Update the value cells of a RegFlags in the shown table: its
        own (header) row plus every RFlag sub-row under it.  The values
        come from the skmap cache (a flag read updates the whole
        RegFlags, so all of its flags' cells are refreshed)."""
        for key, obj in self._row_objs.items():
            if obj is reg_flags:
                self._update_row_value(key, self._reg_value_text(reg_flags))
            elif isinstance(obj, RFlag) and obj.reg_flags is reg_flags:
                self._update_row_value(
                    key, Text.from_markup(obj._value_rich_str())
                )

    def _refresh_shown_values(self) -> None:
        """Update the value cells of the currently shown table (cached)."""
        for key, obj in self._row_objs.items():
            try:
                if isinstance(obj, Reg):
                    # a lane row of an expanded vector register, else the
                    # register's own row (header row when expanded)
                    idx = self._row_reg_idx.get(key)
                    value = (
                        self._reg_lane_value_text(obj, idx)
                        if idx is not None
                        else self._reg_value_text(obj)
                    )
                elif isinstance(obj, RFlag):
                    value = Text.from_markup(obj._value_rich_str())
                elif isinstance(obj, ExternalMemVec):
                    idx = self._row_mem_idx.get(key)
                    if idx is None:
                        # header row (keeps its meta cell) or summary
                        # row in a module map (shows the first bytes)
                        if self._mem_view_header == key:
                            continue
                        data = obj.read_cached(0, min(8, obj.size))
                        value = Text(f"(Mem {data.hex(' ')})", style="dim")
                    else:
                        value = self._mem_lane_value_text(obj, idx)
                else:
                    data = obj.read_cached(0, min(8, obj.size))
                    value = Text(f"(Mem {data.hex(' ')})", style="dim")
            except Exception:  # noqa: BLE001
                continue
            self._update_row_value(key, value)

    # ------------------------------------------------------------------
    # assert options: level (l), refresh (r), clear triggered (x)
    # ------------------------------------------------------------------

    def action_cycle_asserts_level(self) -> None:
        """'L' key: cycle the assert level of the log (it starts at `warn`, see
        `SkmapUiApp.__init__`) and re-check the asserts.  The '/' settings
        palette steps the same level with '+' / '-' (step_asserts_level)."""
        self.step_asserts_level(+1)

    def action_cycle_refresh(self) -> None:
        """'u' (update) key: cycle the refresh period (off -> 1 -> 5 -> 30 s).

        Whether the update clears the triggered registers is not part of
        the cycle — that is the settings palette's 'clear rc' box ('/'
        key), so cycling the rate never silently re-enables a clear.
        """
        self._cycle_update_rate()

    def _cycle_update_rate(self) -> None:
        """'u' key: cycle the update period through ``refresh_intervals``.
        The rate the cycle lands on is the rate the settings palette shows
        (its 'rate' box takes any float instead of the cycled list)."""
        try:
            idx = refresh_intervals.index(self.refresh_period)
        except ValueError:
            # started with a --refresh period that is not one of the
            # cycled intervals: restart the cycle from off
            idx = 0
        self.refresh_period = refresh_intervals[(idx + 1) % len(refresh_intervals)]
        if self.refresh_period is not None:
            self.update_rate = self.refresh_period
        self._set_refresh_timer()
        self._update_log_title()

    # ------------------------------------------------------------------
    # settings palette: the '/' key (see skmap_ui.settings.SettingsScreen)
    # ------------------------------------------------------------------

    def action_settings(self) -> None:
        """'/' key: open the settings palette (update scope / rate, assert
        log level, '+' / '-' step increment).  It applies as it is edited
        and closes on 'escape'."""
        self.push_screen(SettingsScreen())

    @property
    def update_enabled(self) -> bool:
        """Settings 'updating' box: a periodic update runs.  It is the
        ``refresh_period`` the timer runs at (None = off), so the 'u'
        key and the box are the same switch."""
        return self.refresh_period is not None

    def set_update_enabled(self, enabled: bool) -> None:
        """'updating' box: run / stop the periodic update at the
        ``update_rate`` (the palette takes any rate; the 'u' key cycles
        the ``refresh_intervals`` list)."""
        self.refresh_period = self.update_rate if enabled else None
        self._set_refresh_timer()
        self._update_log_title()

    def set_update_rate(self, rate: float) -> None:
        """'rate' box: the period of the periodic update in seconds, a
        float (0.05 ticks fast on a simulation).  A running update is
        re-timed at once."""
        self.update_rate = rate
        if self.refresh_period is not None:
            self.refresh_period = rate
            self._set_refresh_timer()
        self._update_log_title()

    def set_update_reg_map(self, enabled: bool) -> None:
        """'reg map' box: the update reads the registers the register map
        currently shows (see ``_refresh_worker``)."""
        self.update_reg_map = enabled

    def set_update_asserts(self, enabled: bool) -> None:
        """'asserts' box: the update reads every register of the tree that
        carries an assert (see ``_refresh_worker``)."""
        self.update_asserts = enabled

    def set_update_clears_rc(self, enabled: bool) -> None:
        """'clear rc' box: the update clears the ``rc`` registers *it read*
        (off: it only watches them, for a SoC where other software serves
        those registers — see ``_refresh_worker``)."""
        self._update_clears_rc = enabled
        self._update_log_title()

    def step_asserts_level(self, step: int) -> None:
        """Move the assert log level by ``step`` levels and re-check the
        asserts with it: the log shows the asserts of that severity and
        above ('L' steps +1, the palette steps +1 / -1)."""
        idx = (asserts_levels.index(self.asserts_level) + step) % len(
            asserts_levels
        )
        self.asserts_level = asserts_levels[idx]
        self._update_log_title()
        self.run_worker(
            self._recheck_asserts(), name="recheck_asserts", exclusive=False
        )

    def set_step_increment(self, step: int) -> None:
        """Settings 'step increment' box: what '+' / '-' add to / take from
        a value (the 's' key prompts for the same value)."""
        self._step_value = step
        self.notify(f"step: {step}", timeout=2)

    def action_read_all_modules(self) -> None:
        """'R' (read all) key: a one-shot read of every module.

        Calls ``Module.read_all()`` on all modules (registers +
        external mem caches, from the device), then re-checks the
        asserts (appending a block to the log if any are triggered)
        and updates the shown values.  Nothing is cleared (unlike the
        periodic update).
        """
        if self._asserts_checking:
            return  # a read-all / update / check is still in flight
        self.run_worker(
            self._read_all_worker(), name="read_all", exclusive=False
        )

    async def _read_all_worker(self) -> None:
        """'R' (read all) worker: read every module from the device
        (``read_all()`` on all modules — including the not-yet-shown
        kids, which loads their registers) and refresh the asserts
        and the shown values."""
        self._refresh_idle.clear()
        try:
            # read_all() asserts on cache-file modules (which are
            # pre-loaded), so fall back to the tree read there
            use_read_all = not self.top_module._use_cache
            try:
                if use_read_all:
                    await self.top_module.read_all_tree(
                        read_external_mem_cache=True
                    )
                else:
                    await self.top_module.read_all_tree(
                        read_external_mem_cache=False
                    )
            except Exception as err:  # noqa: BLE001
                logging.warning("read all failed: %s", err, exc_info=True)
                return
            # the read may have loaded (new) kid modules: re-check with
            # a tree rebuild so their asserts join the log
            await self._recheck_asserts(rebuild=use_read_all)
            self._refresh_shown_values()
        finally:
            # register writes held by _wait_refresh_idle() may now go out
            self._refresh_idle.set()

    def action_read_selected(self) -> None:
        """'r' (read) key: read the currently selected value from the
        device.

        If the register map is focused, read the asset selected by the
        table cursor (register / flag / external mem); a flag row (a
        RegFlags or one of its RFlag bits) reads the whole RegFlags and
        refreshes every flag under it.  If the tree is focused, call
        ``Module.read_all()`` on the module selected by the tree cursor.
        The read updates the skmap cache and the shown value cells are
        refreshed from it; any read Reg / RFlag whose assert is now
        triggered is appended to the assert log.
        """
        if self.focused is self.table:
            self._read_selected_row()
        elif self.focused is self.tree_view:
            self._read_selected_module()

    def _read_selected_row(self) -> None:
        """Read the asset of the table's cursor row from the device."""
        if self.table.row_count == 0 or self.table.cursor_row < 0:
            return
        row = self.table.cursor_row
        if row >= len(self._row_keys):
            return
        key = self._row_keys[row]
        obj = self._row_objs[key]
        name = (
            f"{obj.reg_flags.name}.{obj.name}"
            if isinstance(obj, RFlag)
            else getattr(obj, "name", "?")
        )
        # the 'r' read of a row is one of the two actions the previous
        # position stack remembers (the other is the enter write), see
        # _hist_push_asset
        self._hist_push_asset(obj)
        self._run_regio(
            self._read_row_async(key, obj, log_asserts=True),
            name=f"read {name}",
        )

    def _read_selected_module(self) -> None:
        """Read the module under the tree cursor from the device
        (``Module.read_all()``) and refresh the shown values.  If the
        tree cursor is on an external mem, read the mem instead."""
        node = self.tree_view.cursor_node
        if node is None:
            return
        data = node.data
        if isinstance(data, Module):
            self._run_regio(
                self._read_module_async(data), name=f"read {data.name()}"
            )
        elif isinstance(data, ExternalMemCached):
            self._run_regio(
                self._read_mem_async(data), name=f"read {data.name}"
            )

    async def _read_mem_async(self, mem: ExternalMemCached) -> None:
        """Read an external mem from the device, then refresh the
        shown values from the (updated) skmap cache."""
        await self._regio(mem.read(0, mem.size))
        self._refresh_shown_values()

    async def _read_module_async(self, module: Module) -> None:
        """Read one module from the device (``read_all``), then refresh
        the shown values from the (updated) skmap cache."""
        if module._use_cache:
            logging.warning(
                "%s is a cache-file module (no device read)", module.name()
            )
            return
        await self._regio(module.read_all(read_external_mem_cache=True))
        self._refresh_shown_values()
        self._log_module_asserts(module)

    def action_toggle_value_bits(self) -> None:
        """'x' key: toggle the display of ``uint`` / ``sint`` values
        between int (decimal) and bits (hex, like the ``bits`` kind);
        the input prefill follows the display."""
        self._value_bits = not self._value_bits
        self._reshow()

    def action_toggle_expand_vec(self) -> None:
        """'e' key: toggle expanding vector registers into one row per
        vector index (like the ExternalMemVec view)."""
        self._expand_vec = not self._expand_vec
        self._reshow()

    # ------------------------------------------------------------------
    # regio tab (embedded regio_ui view)
    # ------------------------------------------------------------------

    def action_show_skmap_tab(self) -> None:
        """'9' key: show the skmap (register map) tab."""
        self._activate_tab("tab-registers")

    def action_show_regio_tab(self) -> None:
        """'0' key: show the regio tab."""
        self._activate_tab("tab-regio")

    # ------------------------------------------------------------------
    # panes of the skmap tab: '1' / '2' / '3' show / hide them
    # ------------------------------------------------------------------

    #: what a pane key hides: the widget of the pane and the widgets that
    #: belong to it.  The value input line edits the rows of the register
    #: map, so it goes with it.
    _PANE_WIDGETS = {
        "toggle_tree": ("tree_view",),
        "toggle_reg_map": ("table", "value_inputs"),
        "toggle_log": ("log_view",),
    }

    def action_toggle_tree(self) -> None:
        """'1' key: show / hide the module tree pane."""
        self._toggle_pane("toggle_tree")

    def action_toggle_reg_map(self) -> None:
        """'2' key: show / hide the register map pane (with the value
        input line that edits its rows)."""
        self._toggle_pane("toggle_reg_map")

    def action_toggle_log(self) -> None:
        """'3' key: show / hide the assert log pane."""
        self._toggle_pane("toggle_log")

    def _toggle_pane(self, action: str) -> None:
        """Show / hide one pane of the skmap tab (the '1' / '2' / '3' keys).

        Hiding the pane that has the focus moves the focus to a pane that
        stays visible (the 'tab' cycle is built from the visible widgets,
        see Screen.focus_next, so a hidden pane is skipped there too).
        """
        widgets = [getattr(self, attr) for attr in self._PANE_WIDGETS[action]]
        shown = not widgets[0].display
        for widget in widgets:
            widget.display = shown
        self._reflow_panes()
        if shown or not any(widget is self.focused for widget in widgets):
            return
        for attr in ("table", "tree_view", "log_view"):
            other = getattr(self, attr)
            if other.display:
                other.focus()
                return
        self.set_focus(None)  # no pane left to hold the focus

    def _show_pane(self, action: str) -> None:
        """Make a pane visible again (used where a hidden pane would
        otherwise swallow what the key does: the log of 'l', the register
        map of enter on a logged assert)."""
        for attr in self._PANE_WIDGETS[action]:
            getattr(self, attr).display = True
        self._reflow_panes()

    def _reflow_panes(self) -> None:
        """Give the space a hidden pane frees to the panes that stay.

        A pane takes its size from the stylesheet (the tree a %, the
        workspace and the log a fraction of the page) or from the divider
        the mouse dragged — and such a size is kept when a neighbour
        disappears, which would leave the freed space empty.  So a pane
        that is the only one left in its container is made to fill it, and
        gets its old size back when the neighbour returns.  A container
        with nothing left to show (the workspace with the tree *and* the
        register map hidden) steps back as a whole — but only while there
        is a pane left to take its space: with the log hidden too it stays,
        because an empty page would show nothing at all.
        """
        tree, table, log, workspace = (
            self.tree_view,
            self.table,
            self.log_view,
            self.workspace,
        )
        workspace.display = (
            tree.display or table.display or not log.display
        )
        # horizontal split: the tree next to a hidden register map
        self._fill_pane(tree, "width", not table.display)
        # vertical split: the workspace above a hidden log
        self._fill_pane(workspace, "height", not log.display)

    def _fill_pane(self, widget: Widget, size: str, fill: bool) -> None:
        """Give a pane its whole container (``fill``), or back the size it
        had before (its stylesheet size, or the one its divider drag left)."""
        key = f"{widget.id}:{size}"
        if fill:
            if key not in self._pane_sizes:
                self._pane_sizes[key] = getattr(widget.styles, size)
            setattr(widget.styles, size, "1fr")
        elif key in self._pane_sizes:
            setattr(widget.styles, size, self._pane_sizes.pop(key))

    #: skmap-specific actions, disabled while the regio tab is shown
    #: (see check_action): the regio tab footer keeps only 'c' (clear,
    #: that tab's own log) and 'p' (capture); the tab-switch keys '9'
    #: / '0' keep working but stay out of the footer too
    _SKMAP_ACTIONS = frozenset(
        {
            "check_asserts",
            "cycle_asserts_level",
            "log_cursor",
            "read_all_modules",
            "read_selected",
            # the previous-position stack walks the writes / reads of the
            # register map, so it is the skmap tab's key too
            "hist_back",
            "hist_fwd",
            "value_step_up",
            "value_step_down",
            "set_step_value",
            "cycle_refresh",
            "clear_triggered",
            "toggle_value_bits",
            "toggle_expand_vec",
            "edit_selected_value",
            "settings",
            "toggle_tree",
            "toggle_reg_map",
            "toggle_log",
        }
    )

    def check_action(
        self, action: str, parameters: tuple[object, ...] | None
    ) -> bool | None:
        # while the regio tab is shown all skmap actions are disabled:
        # a False action state both hides the binding from the footer
        # and blocks the key (Textual checks the state on dispatch)
        if (
            getattr(self, "_active_tab", None) == "tab-regio"
            and action in self._SKMAP_ACTIONS
        ):
            return False
        if (
            getattr(self, "_active_tab", None) != "tab-regio"
            and action == "locate_regmap"
        ):
            # 'm' (reg map) is the regio tab's own key
            return False
        return super().check_action(action, parameters)

    #: keys that switch tabs; their footer entries are hidden while
    #: the regio tab is shown but the keys keep working (a 'show'
    #: swap, see _apply_tab_footer).  9 / 0 (not 1 / 2): the 1 / 2 /
    #: 3 keys show and hide the panes of the skmap tab.
    _TAB_KEYS = {"9": "show_skmap_tab", "0": "show_regio_tab"}

    def _apply_tab_footer(self) -> None:
        """Curate the footer for the shown tab.

        The skmap tab shows the full keymap; the regio tab only shows
        'c' (clear log) and 'p' (capture) — the skmap actions are
        disabled there (check_action hides them) and the tab-switch
        keys must keep working to get back, so their (frozen)
        bindings are swapped for show=False copies in this app's own
        bindings map (the class-level list is never mutated —
        BindingsMap.copy is shallow).
        """
        shown = self._active_tab != "tab-regio"
        key_to_bindings = self._bindings.key_to_bindings
        for key, action in self._TAB_KEYS.items():
            bindings = key_to_bindings.get(key)
            if bindings:
                key_to_bindings[key] = [
                    replace(b, show=shown)
                    if b.action == action and b.show != shown
                    else b
                    for b in bindings
                ]
        self.refresh_bindings()

    def _activate_tab(self, pane_id: str) -> None:
        """Show a tab and move the focus into it.

        The focus must move into the newly shown pane synchronously:
        TabbedContent follows the focus (a focus event in a pane sets
        it active), so leaving the focus on a widget of the pane that
        is about to be hidden would switch straight back.
        """
        self._focus_tab(pane_id)
        self.tabs.active = pane_id
        self._active_tab = pane_id
        self._apply_tab_footer()

    def _focus_tab(self, pane_id: str) -> None:
        """Focus the main widget of a tab's pane — the first pane of it
        that is shown (the '1' / '2' / '3' keys may have hidden one)."""
        if pane_id == "tab-regio":
            self._install_regio_addr_hook()
            self._regio_view.ops.focus()
            return
        for attr in ("table", "tree_view", "log_view"):
            widget = getattr(self, attr)
            if widget.display and (attr != "table" or self.table.row_count):
                widget.focus()
                return

    def on_tabbed_content_tab_activated(
        self, event: TabbedContent.TabActivated
    ) -> None:
        # keep _active_tab in sync (a tab clicked with the mouse does
        # not go through _activate_tab); NB: the *tab* widget id is
        # prefixed, compare the pane id
        pane_id = event.pane.id
        if pane_id is not None and pane_id != self._active_tab:
            self._active_tab = pane_id
            self._focus_tab(pane_id)
            self._apply_tab_footer()

    def _reshow(self) -> None:
        """Rebuild the shown table with the current display options,
        keeping the cursor on the same row (when it still exists)."""
        cur_key = None
        if 0 <= self.table.cursor_row < len(self._row_keys):
            cur_key = self._row_keys[self.table.cursor_row]
        if self._row_module is not None:
            self._show_module(self._row_module)
        elif self._row_mem is not None:
            self._show_mem(self._row_mem)
        if cur_key is not None and cur_key in self._row_objs:
            self.table.move_cursor(row=self._row_keys.index(cur_key), column=0)

    def _set_refresh_timer(self) -> None:
        if self._refresh_timer is not None:
            self._refresh_timer.stop()
            self._refresh_timer = None
        if self.refresh_period:
            self._refresh_timer = self.set_interval(
                self.refresh_period, self._on_refresh_tick, name="refresh"
            )

    def _on_refresh_tick(self) -> None:
        if self._asserts_checking:
            return  # previous check / refresh still in flight: skip tick
        self.run_worker(self._refresh_worker(), name="refresh", exclusive=False)

    async def _refresh_worker(self) -> None:
        """Periodic tick, with the scope the settings palette (the '/' key)
        selected: read the registers the register map shows ('reg map' box)
        and / or every register of the tree that carries an assert
        ('asserts box'), re-check the asserts (appending a time-stamped
        block to the log if any are triggered, so the log grows), update
        the register map, and clear the ``rc`` registers *this tick read*
        (the 'clear rc' box, see ``_update_clears_rc`).

        Reading only what is shown and what can assert is the point: an
        update on a big SoC should not read registers that are neither
        looked at nor asserted on."""
        self._refresh_idle.clear()
        try:
            # the 'reg map' scope: the module whose rows are shown, or the
            # external mem the register map shows (its mem view)
            module = self._row_module if self.update_reg_map else None
            mem = self._row_mem if self.update_reg_map else None
            if module is not None and module._use_cache:
                logging.warning(
                    "%s is a cache-file module (no device read)", module.name()
                )
                module = None
            try:
                if mem is not None:
                    await self._regio(mem.read(0, mem.size))
                if module is not None:
                    await self._regio(
                        module.read_all(read_external_mem_cache=False)
                    )
                if self.update_asserts:
                    await self._read_assert_regs()
            except Exception as err:  # noqa: BLE001
                logging.warning("update read failed: %s", err, exc_info=True)
                return
            await self._recheck_asserts()
            self._refresh_shown_values()
            if self._update_clears_rc:
                # the update clears the triggered registers the settings
                # select; with the 'clear rc' box off it does not, so other
                # software reading and clearing them never looses an event
                # to this TUI.  Only
                # what this tick read is cleared: an rc register that was
                # not read was not served, clearing it would drop an event
                # the next read never sees
                try:
                    if module is not None:
                        await module.clear_reg_rc()
                    if self.update_asserts:
                        await self.top_module.clear_assert_tree()
                except Exception as err:  # noqa: BLE001
                    logging.warning(
                        "clear triggered failed: %s", err, exc_info=True
                    )
        finally:
            # register writes held by _wait_refresh_idle() may now go out
            self._refresh_idle.set()

    async def _read_assert_regs(self) -> None:
        """Read every register of the tree that carries an assert (the
        'asserts' scope of the periodic update).

        Only the asserting registers are read: the registers that can
        never assert are of no interest to the assert log.  A RegFlags is
        read as a whole (its flags are bits of it).  The modules backed by
        a regio cache file have no device to read from."""
        stack = [self.top_module]
        while stack:
            module = stack.pop()
            if not module._use_cache:
                for reg in module.arr_reg_var:
                    if reg.has_ass():
                        await self._regio(self._async_read_coro(reg))
            stack.extend(k for k in module.kids_cached() if k is not None)

    def action_clear_triggered(self) -> None:
        """'C' (clear RC) key: clear the ``rc`` registers.

        Calls ``Module.clear_reg_rc()`` on the module shown in the
        register map (the register map only shows that module) and
        ``Module.clear_assert_tree()`` on the top module (clears the
        triggered ``rc`` asserts of the whole tree).  The writes update
        the skmap cache in place, so the shown *Value* cells are
        refreshed from the cache afterwards.  This is a write-only
        action: it does not re-check (or re-log) the asserts, so it
        cannot trigger or log any new assert.
        """
        self.run_worker(
            self._clear_triggered_worker(), name="clear_triggered", exclusive=False
        )

    async def _clear_triggered_worker(self) -> None:
        self._refresh_idle.clear()
        try:
            try:
                # clear the rc registers of the shown module (register map)
                if self._row_module is not None:
                    await self._row_module.clear_reg_rc()
                # ...and the triggered rc asserts of the whole tree
                await self.top_module.clear_assert_tree()
            except Exception as err:  # noqa: BLE001
                logging.warning("clear RC failed: %s", err, exc_info=True)
                return
            # the writes updated the skmap cache in place; refresh the
            # shown values from the cache (no device read, no re-check ->
            # no new asserts are triggered or logged)
            self._refresh_shown_values()
        finally:
            # register writes held by _wait_refresh_idle() may now go out
            self._refresh_idle.set()

    def action_value_step_up(self) -> None:
        """'+' key: add the step increment (1 by default, set with 's')
        to the value under the table cursor."""
        self._step_selected(self._step_value)

    def action_value_step_down(self) -> None:
        """'-' key: subtract the step increment (set with 's') from the
        value under the table cursor."""
        self._step_selected(-self._step_value)

    def action_set_step_value(self) -> None:
        """'s' key: set the '+' / '-' step increment (1 by default).

        The value input line doubles as the prompt: prefilled with the
        current increment, enter parses the text (decimal or 0x-hex,
        at least one) and esc keeps the current one — a text that is
        not a number of at least one is rejected (logged).
        """
        self._step_prompt = True
        self.value_input.placeholder = (
            f"step increment (current {self._step_value}): decimal or "
            "0x-hex, >= 1 — enter sets, esc keeps"
        )
        # prefill with the current increment so it can be edited in place
        self.value_input.value = str(self._step_value)
        self.value_input.focus()

    def _step_selected(self, delta: int) -> None:
        """'+' / '-' keys: add / subtract ``delta`` to the value under the
        table cursor and write the result to the device.

        The step is done on the *bits* of the register, like the hex
        display and a hex input (so the ``v_convert_wr`` / ``v_convert_rd`` of a recipe are not
        applied, see _is_raw_write), and the result wraps in the width of
        the value (all ones + 1 is 0, 0 - 1 is all ones).  A bool / flag
        is one bit — or a list of bits — so there the step is a toggle
        (what the 't' key used to do, '+' / '-' replace it).

        A lane row of an expanded vector (register or ExternalMemVec)
        steps that lane, its header row every lane.  What is written is
        checked by the register itself, a value that does not pass the
        ``v_check`` of the register is rejected (logged, the shown value
        stays).  Only 'rw' / 'wt' values can be stepped, anything else
        reports why not.

        A press does NOT start the device I/O directly: the step is
        queued and a single pump worker (_step_pump) runs the steps one
        at a time — each write finishes (updating the skmap cache) before
        the next queued step computes its value from the now-updated cache.
        Holding '+' or '-' therefore writes a strictly stepping series
        of values, never the same value twice in a row (and never N
        overlapping device operations).
        """
        if self.focused is not self.table:
            return
        if self.table.row_count == 0 or self.table.cursor_row < 0:
            return
        row = self.table.cursor_row
        if row >= len(self._row_keys):
            return
        key = self._row_keys[row]
        obj = self._row_objs[key]
        # the vector lane a row stands for (a lane row of an expanded
        # register, or of an ExternalMemVec view), None on a normal row
        idx = (
            self._row_mem_idx.get(key)
            if isinstance(obj, ExternalMem)
            else self._row_reg_idx.get(key)
        )
        # a bool / flag type: +1 / -1 wrap to the other value, a toggle
        if isinstance(obj, RFlag) or (
            isinstance(obj, Reg) and obj.value_type.kind is ValueKind.flag
        ):
            # an RFlag is one bit of its RegFlags, a RegFlags is the field
            reg = obj.reg_flags if isinstance(obj, RFlag) else obj
            if self._check_writable(obj.name, reg.addr, reg.acc):
                self._queue_step(obj, key, idx, delta)
            return
        if isinstance(obj, Reg):
            if not self._check_writable(obj.name, obj.addr, obj.acc):
                return
            if obj.value_type.kind is ValueKind.char:
                logging.warning("%s is a char value: edit it with enter", obj.name)
                return
            self._queue_step(obj, key, idx, delta)
        elif isinstance(obj, ExternalMem):
            if not isinstance(obj, ExternalMemVec):
                logging.warning("%s is not a vec mem: edit it with enter", obj.name)
                return
            if not self._check_writable(obj.name, obj.base_addr, obj.acc):
                return
            if not isinstance(obj, ExternalMemCached):
                logging.warning(
                    "%s @ %s not cached yet (run read_cache_tree first)",
                    obj.name, hex(obj.base_addr),
                )
                return
            self._queue_step(obj, key, idx, delta)

    def _queue_step(self, obj: RowObj, key: str, idx: int | None, delta: int) -> None:
        """Queue one '+' / '-' step and make sure the pump worker runs.

        The pumping flag is set *here* (before ``run_worker`` returns):
        a key press in between cannot start a second pump.
        """
        self._step_queue.append((obj, key, idx, delta))
        if not self._step_pumping:
            self._step_pumping = True
            self.run_worker(self._step_pump(), name="step keys", group="regio-step")

    async def _step_pump(self) -> None:
        """Run the queued '+' / '-' steps one at a time (see _queue_step).

        Each step — the write and its cache update — completes before the
        next queued step computes its stepped value from the (now updated)
        cache, so holding a key writes a strictly stepping series of
        values instead of N overlapping writes of the same value.
        """
        try:
            while self._step_queue:
                obj, key, idx, delta = self._step_queue.pop(0)
                try:
                    if isinstance(obj, RFlag) or (
                        isinstance(obj, Reg)
                        and obj.value_type.kind is ValueKind.flag
                    ):
                        await self._toggle_bool_async(key, obj)
                    elif isinstance(obj, Reg):
                        await self._step_reg_async(key, obj, idx, delta)
                    elif isinstance(obj, ExternalMem):
                        await self._step_mem_async(key, obj, idx, delta)
                except Exception as err:  # noqa: BLE001
                    # one failing step must not kill the pump (the
                    # *_async writers catch the device errors already,
                    # this is the unexpected-exception net)
                    logging.warning(
                        "step of %s failed: %s",
                        getattr(obj, "name", obj), err,
                    )
        finally:
            self._step_pumping = False

    def _check_writable(self, name: str, addr: int, acc) -> bool:
        """True when ``acc`` can be written, otherwise report why not."""
        if acc in (Acc.rw, Acc.wt):
            return True
        logging.warning("%s @ %s is %s: cannot write a new value", name, hex(addr), acc)
        return False

    @staticmethod
    def _step_bits(cur: int, delta: int, width: int) -> int:
        """``cur`` + ``delta`` in the bits of a ``width`` bit value (wraps)."""
        return (cur + delta) & ((1 << width) - 1)

    async def _step_reg_async(
        self, key: str, reg: Reg, idx: int | None, delta: int
    ) -> None:
        """Step a register (see ``_step_selected``): the lane of a lane
        row, every lane of a vector header row, or the whole scalar
        value.  The value is stepped from the cache *at run time*, so
        queued steps (``_step_pump``) form an incrementing series."""
        vt = reg.value_type

        def as_written(bits: int) -> int:
            # the stepped bits of a sint value are written back as a signed
            # value (write_sint), the bits of every other kind as an uint
            return cast_uint_to_sint(bits, vt.width) if vt.kind is ValueKind.sint else bits

        if vt.is_vec:
            lanes = [idx] if idx is not None else list(range(vt.vec_len))
            pairs = [
                (
                    i,
                    as_written(self._step_bits(reg.read_idx_uint_cached(i), delta, vt.width)),
                )
                for i in lanes
            ]
            # every stepped lane sets the bits of the register directly
            await self._write_vec_row_async(
                key, reg, pairs, "STEP", [True] * len(pairs)
            )
            return
        bits = self._step_bits(reg.read_uint_cached(), delta, vt.width)
        await self._write_row_async(key, reg, as_written(bits), "STEP", raw=True)

    async def _step_mem_async(
        self, key: str, mem: ExternalMemVec, idx: int | None, delta: int
    ) -> None:
        """Step an external mem row (see ``_step_selected``): the lane of
        an ExternalMemVec view, or every lane on its header row.  The
        lane values are stepped at run time (see ``_step_pump``)."""
        vt = mem.value_type
        lanes = [idx] if idx is not None else list(range(mem.vec_len()))
        pairs = []
        for i in lanes:
            bits = self._step_bits(mem.read_idx_uint_cached(i), delta, vt.width)
            value = cast_uint_to_sint(bits, vt.width) if vt.kind is ValueKind.sint else bits
            pairs.append((key if idx is not None else self._mem_lane_key(i), i, value))
        await self._write_mem_lanes_async(mem, pairs)

    async def _toggle_bool_async(self, key: str, obj) -> None:
        """Invert and write the bool(s) of a row, when it is a bool /
        flag type (a single bool, every bit of an individual flag — a
        vector flag toggles all of its vector indexes — or a bool list
        / vector).  Run by the step pump (see ``_step_pump``); the value
        is read from the cache at run time."""
        # an individual flag bit (a sub-row of a RegFlags register), a
        # vector flag toggles all of its bits
        if isinstance(obj, RFlag):
            await self._flag_write_async(key, obj, _flag_toggled(obj))
            return
        # a flag-kind register (single bool / bool list / bool vector);
        # the writable access was checked when the step was queued
        vt = obj.value_type
        if vt.is_vec:
            # a bool vector: invert every lane and write them
            pairs = [
                (i, int(not b)) for i, b in enumerate(obj.read_list_bool_cached())
            ]
            await self._write_vec_row_async(key, obj, pairs)
            return
        if isinstance(obj, RegFlags):
            # a flag bitfield (a list of bool flags): invert every flag bit
            mask = 0
            for f in obj.flags:
                # a vector flag covers vec_len bits, not just its first
                mask |= ((1 << (f.vec_len or 1)) - 1) << f.bit
            cur = obj.read_uint_cached()
            new = (cur & ~mask) | ((~cur) & mask)
            await self._write_row_async(key, obj, new, "WRITE")
        else:
            # a single bool: invert it
            await self._write_row_async(key, obj, int(not obj.read_bool_cached()), "WRITE")

    # ------------------------------------------------------------------
    # panel focus (tab / shift+tab: tree <-> register map table)
    # ------------------------------------------------------------------

    #: focus chain limited to the two panels (tree / register map)
    _PANELS_SELECTOR = "#modules, #registers"

    def action_focus_next_panel(self) -> None:
        """'tab' key: move the focus to the next panel — the focus
        chain is limited to the two panels (tree / register map), so
        the value input / log are never entered via tab."""
        self.screen.focus_next(self._PANELS_SELECTOR)

    def action_focus_previous_panel(self) -> None:
        """'shift+tab' key: like 'tab' (only two panels: previous).

        With two panels the previous of one is the other, so this is
        the same target as 'tab'.
        """
        self.screen.focus_previous(self._PANELS_SELECTOR)

    # ------------------------------------------------------------------
    # device I/O: skmap async (non-cached) regio reads / writes
    # ------------------------------------------------------------------
    # never *_cached here: the async regio read/write talks to the real
    # device (live TCP server or cache file) and refreshes the skmap
    # cache, so the table then shows the true device state

    async def _regio(self, coro):
        """Run a regio device I/O coroutine, serialized on a lock."""
        async with self._regio_lock:
            return await coro

    def _run_regio(self, coro, name: str) -> None:
        """Run device I/O in a worker on the app's event loop.

        Coroutines run with ``thread=False`` (default): the I/O happens
        on the *same* event loop as the (asyncio-based) regio
        connection, which asyncio sockets require.
        """
        self.run_worker(coro, name=name, group="regio-io")

    @staticmethod
    def _async_read_coro(reg: Reg):
        """Non-cached async read coroutine for ``reg`` (kind/vec aware)."""
        vt = reg.value_type
        if vt.is_vec:
            if vt.kind == ValueKind.sint:
                return reg.read_list_sint()
            if vt.kind == ValueKind.char:
                return reg.read_str()
            return reg.read_list_uint()
        if vt.kind == ValueKind.sint:
            return reg.read_sint()
        if vt.kind == ValueKind.char:
            return reg.read_char()
        return reg.read_uint()

    async def _read_row_async(
        self, key: str, obj: RowObj, *, log_asserts: bool = False
    ) -> None:
        """Read one table row's asset from the device and refresh the cell.

        The non-cached read also updates the skmap cache.  A flag row
        (a RegFlags, or one of its RFlag bits) reads the whole RegFlags
        and refreshes every flag row under it.  With ``log_asserts``
        (the 'r' read) a triggered assert of the read asset(s) is also
        appended to the assert log.
        """
        # the RegFlags for a flag row (the reg itself, or its parent), else None
        flag_reg = (
            obj.reg_flags
            if isinstance(obj, RFlag)
            else (obj if isinstance(obj, RegFlags) else None)
        )
        mem_idx = (
            self._row_mem_idx.get(key) if isinstance(obj, ExternalMemVec) else None
        )
        if mem_idx is not None:
            coro = obj.read_idx_bytes(mem_idx)
        elif flag_reg is not None:
            coro = flag_reg.read_uint()
        elif isinstance(obj, ExternalMem):
            n = min(8, obj.size)
            coro = obj.read(0, n)
        else:
            coro = self._async_read_coro(obj)
        try:
            await self._regio(coro)
        except Exception as err:  # noqa: BLE001
            logging.warning(
                "read of %s failed: %s", getattr(obj, "name", "?"), err
            )
            return
        self._refresh_rows_from_cache(key, obj)
        if log_asserts:
            self._log_read_asserts(obj)

    def _refresh_rows_from_cache(self, key: str, obj: RowObj) -> None:
        """Refresh the shown table cells of a row's asset from the skmap
        cache — no device I/O.

        A write already updates the skmap cache, so after a write the
        shown value is refreshed straight from it (there is no read-back
        from the device).  A flag row (a RegFlags, or one of its RFlag
        bits) refreshes every flag under the RegFlags, a lane row just
        that lane.
        """
        flag_reg = (
            obj.reg_flags
            if isinstance(obj, RFlag)
            else (obj if isinstance(obj, RegFlags) else None)
        )
        if flag_reg is not None:
            self._update_flags_reg_rows(flag_reg)
        elif self._row_objs.get(key) is not obj:
            return  # the row was replaced meanwhile (module switched)
        elif isinstance(obj, ExternalMemVec):
            idx = self._row_mem_idx.get(key)
            if idx is not None:
                self._update_row_value(key, self._mem_lane_value_text(obj, idx))
        elif isinstance(obj, ExternalMem):
            data = obj.read_cached(0, min(8, obj.size))
            self._update_row_value(
                key, Text(f"(Mem {data.hex(' ')})", style="dim")
            )
        else:
            self._update_reg_rows(obj)

    def _log_read_asserts(self, obj: RowObj) -> None:
        """After a read, append any triggered assert of the read asset to
        the assert log (a new time-stamped block).

        The assert is evaluated from the (just read) cached value: a
        plain Reg, or — for a RegFlags / one of its RFlag bits — the
        whole RegFlags, whose triggered flags are the logged asserts.
        """
        if isinstance(obj, RFlag):
            reg = obj.reg_flags
        elif isinstance(obj, Reg):
            reg = obj
        else:
            return
        log_f: list[Union[Reg, RFlag]] = []
        worst = reg.ass_check_cached(self.asserts_level, log_f)
        if log_f:
            self._append_assert_log(worst, log_f)

    def _log_module_asserts(self, module: Module) -> None:
        """After a read of a module, append any triggered assert of its
        registers / flags to the assert log (a new time-stamped block)."""
        log_f: list[Union[Reg, RFlag]] = []
        worst = module.check_assert_cached(self.asserts_level, log_f)
        if log_f:
            self._append_assert_log(worst, log_f)

    # ------------------------------------------------------------------
    # mouse-resizable panes
    # ------------------------------------------------------------------

    def _hit_divider(self, sx: int, sy: int) -> str | None:
        """Return which pane divider the screen position is on.

        ``"v"`` = vertical divider between tree and table, ``"h"`` =
        horizontal divider between workspace and log, ``"col"`` = the
        boundary between the Value and the Description column of the
        register map, ``None`` otherwise.
        """
        # the register map column boundary first: the table spans the
        # workspace, so where the dividers touch the column wins
        if self._hit_value_col_boundary(sx, sy):
            return "col"
        ws = self.workspace.region
        tree = self.tree_view.region
        inp = self.value_input.region
        edge = self._RESIZE_EDGE
        # horizontal divider (workspace | input+log) first: full-width band
        # at the bottom edge of the workspace (the input bar sits below it,
        # so it cannot be the anchor anymore)
        if ws.x <= sx < ws.right and ws.bottom - edge <= sy <= ws.bottom + 1:
            return "h"
        # vertical divider (tree | registers): narrow band, workspace rows only
        if (
            ws.y <= sy < inp.y
            and tree.right - edge <= sx <= tree.right + edge
        ):
            return "v"
        return None

    def _hit_value_col_boundary(self, sx: int, sy: int) -> bool:
        """True when the screen position is on the Value | Description
        boundary of the register map (within ``_RESIZE_EDGE`` cells of it,
        like the pane dividers)."""
        table = self.table
        if not table.columns or not table.is_on_screen:
            return False        # not mounted yet / on the regio tab
        if not table.region.contains(sx, sy):
            return False        # the pointer is not over the table
        return abs(sx - table.value_col_boundary_screen_x()) <= self._RESIZE_EDGE

    def on_mouse_down(self, event: events.MouseDown) -> None:
        hit = self._hit_divider(event.screen_x, event.screen_y)
        if hit is None:
            # not a divider: a click on a logged assert moves the log cursor
            # there. The event is not stopped, the log still gets it, that is
            # what focuses it, which the log cursor needs
            if self._log_nav and not self._click_in_log(event):
                # a click on another panel leaves the log cursor: the highlighted
                # row of the assert log goes away with it (log_cursor_exit). The
                # click is not stopped either, the panel clicked takes the focus
                self.log_cursor_exit()
                return
            self.log_cursor_click(event)
            return
        if hit == "col":
            # double-click on the column boundary: the value column back to
            # its default width. The click chain is tracked here, and not
            # through Textual's Click event, which a DataTable does not
            # bubble up to the app.
            pos = (int(event.screen_x), int(event.screen_y))
            last = self._col_click
            if (
                last is not None
                and last[0] == pos
                and event.time - last[1] < self._DBL_CLICK_TIME
            ):
                self.table.reset_value_col_width()
                self._release_row_heights()
                self._col_click = None
                event.stop()
                return
            self._col_click = (pos, event.time)
        if hit == "col":
            # the drag is measured against the table as it was grabbed
            self._col_drag_scroll = self.table.scroll_x
        self._drag = hit
        event.stop()

    def on_mouse_move(self, event: events.MouseMove) -> None:
        if self._drag is None:
            return
        event.stop()
        if self._drag == "col":
            # the boundary follows the pointer, the description takes the
            # rest of the table
            self.table.set_value_col_width(
                self.table.value_col_width_for_pointer(
                    event.screen_x, self._col_drag_scroll
                )
            )
            # the width of the value column decides how many lines a value
            # needs: resizing is what may shrink the rows again
            self._release_row_heights()
        elif self._drag == "v":
            ws = self.workspace.region
            if ws.width > 0:
                pct = (event.screen_x - ws.x) / ws.width * 100
                self.tree_view.styles.width = f"{min(max(pct, 10), 90):.1f}%"
        else:
            # the workspace lives inside a TabPane: its height percentage
            # resolves against the pane's content area, so the drag math
            # uses that too (not the screen height)
            cont = self.workspace.parent.content_region
            if cont.height > 0:
                pct = (event.screen_y - cont.y) / cont.height * 100
                self.workspace.styles.height = f"{min(max(pct, 20), 85):.1f}%"

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if self._drag is not None:
            self._drag = None
            event.stop()

    # ------------------------------------------------------------------
    # actions / key bindings
    # ------------------------------------------------------------------

    def action_check_asserts(self) -> None:
        self.run_worker(self._check_asserts(), name="check_asserts", exclusive=False)

    # ------------------------------------------------------------------
    # the 'l' log cursor (see AssertLog)
    # ------------------------------------------------------------------

    def _log_entries(self) -> list[tuple[int, int]]:
        """Every logged assert as a (block, row) index, oldest first."""
        return [
            (index, row)
            for index, block in enumerate(self._log_blocks)
            for row in range(len(block.assets))
        ]

    def _log_render(self, scroll: bool) -> None:
        """Redraw the assert log from its blocks.

        The block tables are kept, so this only re-renders them (no asset
        is read again).  While the log cursor is inside the log its row is
        drawn reversed, and with *scroll* the log is scrolled so that row
        is visible.

        This is the (more expensive) cursor path: appending a block only
        writes that block (see _append_assert_log), so a log that grows on
        every update tick stays cheap as long as nobody moves the cursor.
        """
        log = self.log_view
        entries = self._log_entries()
        if not entries:
            self._log_nav_idx = -1
        elif self._log_nav_idx >= len(entries):
            self._log_nav_idx = len(entries) - 1
        cursor = entries[self._log_nav_idx] if self._log_nav_idx >= 0 else None
        log.clear()
        auto_scroll = log.auto_scroll
        log.auto_scroll = False  # else every write jumps to the newest line
        target = None
        for index, block in enumerate(self._log_blocks):
            for row, _asset in enumerate(block.assets):
                block.table.rows[row].style = (
                    "reverse" if cursor == (index, row) else ""
                )
            before_header = len(log.lines)
            log.write(block.header)
            header_lines = len(log.lines) - before_header
            # a box=None table renders as its header line plus one line
            # per row, so the cursor row's line is easy to point at
            table_start = len(log.lines)
            log.write(block.table)
            block.first_row_line = (
                table_start + 1
                if header_lines
                and len(log.lines) - table_start == 1 + len(block.assets)
                else -1
            )
            if cursor is not None and cursor[0] == index:
                target = table_start + 1 + cursor[1]
        log.auto_scroll = auto_scroll
        self._update_log_title()
        if scroll and target is not None:
            log.scroll_to_region(Region(0, target, 1, 1), animate=False)

    def action_log_cursor(self) -> None:
        """'l' key: move the cursor into the assert log.

        While the cursor is inside the log, up / down move it over the
        logged asserts (the log scrolls with it, the selected assert is
        named in the log's border title), enter highlights the selected
        assert in the register map and 'l' / escape / tab move the cursor
        back out of the log (see AssertLog). A click on a logged assert
        moves the cursor there too (see log_cursor_click).
        """
        if self._log_nav:
            self.log_cursor_exit()
            return
        if not self.log_view.display:
            # the '3' key hid the log pane: 'l' shows it again (there is
            # nothing to move the cursor into otherwise)
            self._show_pane("toggle_log")
        entries = self._log_entries()
        if not entries:
            self.notify("assert log is empty", severity="warning")
            return
        self._log_nav = True
        # start at the most recent assert
        self._log_nav_idx = len(entries) - 1
        self._log_nav_return = self.focused
        self.log_view.focus()
        self._log_render(scroll=True)

    def log_cursor_exit(self) -> None:
        """Leave the log: the cursor goes back to the panel it came from and the
        highlighted row of the log is drawn away again (`_log_render` without a
        log cursor).  Keys `l` / escape / tab do this, so does a click on another
        panel (see `on_mouse_down`)."""
        if not self._log_nav:
            return
        widget = self._log_nav_return
        self._log_nav = False
        self._log_nav_idx = -1
        self._log_nav_return = None
        self._log_render(scroll=False)
        if widget is not None and widget.is_mounted and widget.can_focus:
            widget.focus()
        else:
            self.table.focus()

    def log_cursor_move(self, delta: int) -> None:
        """Move the log cursor over the logged asserts (log focused)."""
        entries = self._log_entries()
        if not entries:
            return
        if self._log_nav_idx < 0:
            self._log_nav_idx = 0 if delta > 0 else len(entries) - 1
        else:
            self._log_nav_idx = max(
                0, min(self._log_nav_idx + delta, len(entries) - 1)
            )
        self._log_render(scroll=True)

    def log_cursor_select(self) -> None:
        """Enter inside the log: put the register map cursor on the
        selected assert (switching the shown module when needed)."""
        entries = self._log_entries()
        if not entries or self._log_nav_idx < 0:
            return
        index, row = entries[self._log_nav_idx]
        self._show_asset(self._log_blocks[index].assets[row])

    def _click_in_log(self, event: events.MouseDown) -> bool:
        """Is the click inside the assert log (its content, the border is not
        part of it)?  False when the log is not shown (the regio tab)."""
        log = self.log_view
        return (log.is_mounted and log.is_on_screen
                and log.content_region.contains(int(event.screen_x), int(event.screen_y)))

    def log_cursor_click(self, event: events.MouseDown) -> bool:
        """A click inside the assert log puts the log cursor on the logged assert
        drawn at the line of the click, the same as moving it there with ``l`` and
        ``up`` / ``down``: from now on the log cursor is inside the log, the
        selected assert is named in the border title of the log and ``enter``
        shows it in the register map.

        Returns False (nothing moves) when the click is not inside the log or not
        on a logged assert: the log is hidden (regio tab), the line is a block
        header or empty space, or the rows of that block have no line to point at
        (see `_LogBlock.first_row_line`).  A click outside the log leaves the log
        cursor, that is done by `on_mouse_down`.
        """
        log = self.log_view
        if not self._click_in_log(event):
            return False
        content = log.content_region
        # what RichLog draws at that line: how far the log is scrolled plus the
        # line inside the view (RichLog keeps every line the height it was
        # written with, so a resize does not move the rows)
        line = int(log.scroll_offset.y) + int(event.screen_y) - content.y
        self._log_ensure_row_lines()
        idx = self._log_entry_at_line(line)
        if idx is None or idx >= len(self._log_entries()):
            return False
        if not self._log_nav:
            # the cursor came in from outside: remember where it came from
            self._log_nav_return = self.focused
        self._log_nav = True
        self._log_nav_idx = idx
        log.focus()
        self._log_render(scroll=True)
        return True

    def _log_ensure_row_lines(self) -> None:
        """Have the lines of the logged asserts been recorded?

        A :class:`~textual.widgets.RichLog` write before its size is known is
        deferred (see `RichLog.write`), so the block the first assert check
        appends is not drawn yet at that moment and has no line to point at.
        Redrawing the log draws it for real and records the lines, which is what a
        click in the log does first (`log_cursor_click`).
        """
        if any(block.first_row_line < 0 for block in self._log_blocks):
            self._log_render(scroll=False)

    def _log_entry_at_line(self, line: int) -> Optional[int]:
        """Index into `_log_entries()` of the assert drawn at content line
        `line` of the log, None when that line is not an assert row."""
        entry = 0
        for block in self._log_blocks:
            n = len(block.assets)
            if block.first_row_line >= 0:
                if block.first_row_line <= line < block.first_row_line + n:
                    return entry + (line - block.first_row_line)
            entry += n
        return None

    def _show_asset(self, obj: RowObj) -> bool:
        """Show an asset's row in the register map and put the table cursor
        on it, switching the shown module / mem when needed.

        Returns False when the asset has no row to show.
        """
        if not self.table.display:
            # the '2' key hid the register map: showing a row in it means
            # showing the pane too
            self._show_pane("toggle_reg_map")
        if isinstance(obj, ExternalMem):
            node = self._node_for(obj)
            if self._row_mem is not obj:
                self._show_mem(obj)
            if node is not None:
                self.tree_view.select_node(node)
            return bool(self._row_keys)
        reg = obj.reg_flags if isinstance(obj, RFlag) else obj
        module = reg.module
        if module is None:
            return False
        if self._row_module is not module:
            self._show_module(module)
        node = self._node_for(module)
        if node is not None:
            # highlight before select_node: the (async) NodeSelected then
            # sees the module it already shows and only restores the table
            # cursor (see _restore_cursor_key) instead of rebuilding it
            self.tree_view.set_highlighted(node)
            self.tree_view.select_node(node)
        key = next((k for k, o in self._row_objs.items() if o is obj), None)
        if key is None and isinstance(obj, RFlag):
            # a flag field is no row of its own: put the cursor on the
            # RegFlags register that holds it
            key = next(
                (k for k, o in self._row_objs.items() if o is obj.reg_flags),
                None,
            )
        if key is None:
            self.notify(f"{obj.name}: no row to highlight", severity="warning")
            return False
        # select_node()'s (async) NodeSelected must not reset the cursor
        self._restore_cursor_key = key
        self.table.move_cursor(row=self._row_keys.index(key), column=0)
        return True

    # ------------------------------------------------------------------
    # the regio tab's 'm' (reg map) key
    # ------------------------------------------------------------------

    def _install_regio_addr_hook(self) -> None:
        """Let the regio form's address field use 'm' (reg map) too.

        An Input consumes every printable key, so the app's 'm' binding
        never fires while the field is focused; skmap_ui swaps its own
        subclass in (the vanilla regio_ui view keeps the plain Input,
        where 'm' is typed normally).  Idempotent.
        """
        view = self._regio_view
        if view is None:
            return
        addr_input = view.addr_input
        if type(addr_input) is Input:
            addr_input.__class__ = RegioAddrInput

    def _asset_at(self, addr: int) -> RowObj | None:
        """The register / external mem containing the regio address
        ``addr``, searched over the whole module tree."""

        def walk(module: Module) -> RowObj | None:
            for reg in list(module.arr_reg_k) + list(module.arr_reg_var):
                if reg.addr is None:
                    continue
                if reg.addr <= addr < reg.addr + reg.size:
                    return reg
            for mem in module.arr_external_mem:
                if mem.base_addr <= addr < mem.base_addr + mem.size:
                    return mem
            for kid in module.kids_cached():
                if kid is None:
                    continue
                found = walk(kid)
                if found is not None:
                    return found
            return None

        return walk(self.top_module)

    def action_locate_regmap(self) -> None:
        """'m' (reg map) key, regio tab only: show the skmap tab with the
        register that contains the address under the regio cursor.

        With the regio operations log focused that is the address of the
        row under its cursor, with the form's address field focused the
        address typed in it (see RegioAddrInput).  The vanilla regio_ui
        has no such key.
        """
        view = self._regio_view
        if view is None or self._active_tab != "tab-regio":
            return
        addr = view.current_op_address()
        if addr is None:
            self.notify("reg map: no address", severity="warning")
            return
        obj = self._asset_at(addr)
        if obj is None:
            self.notify(f"no register at {hex(addr)}", severity="warning")
            return
        # _activate_tab moves the focus into the skmap pane first, or
        # TabbedContent (whose active tab follows the focus) would switch
        # straight back to the regio tab
        self._activate_tab("tab-registers")
        self._show_asset(obj)
        self.notify(f"{hex(addr)} -> {obj.name}")

    # ------------------------------------------------------------------
    # the previous-position stack ('[' back / ']' forward)
    # ------------------------------------------------------------------

    #: maximum number of remembered positions; a push beyond it drops the
    #: oldest entry instead of growing the stack further
    _HIST_MAX = 128

    def _hist_asset_addr(self, obj: RowObj) -> Optional[int]:
        """The address a history entry is kept for a written / read asset:
        the register's start address (a flag row pushes the address of the
        ``RegFlags`` register it is a bit of), an external mem its base
        address.  None for an asset without an address (a ``na`` register)."""
        if isinstance(obj, RFlag):
            return obj.reg_flags.addr
        if isinstance(obj, Reg):
            return obj.addr
        if isinstance(obj, ExternalMem):
            return obj.base_addr
        return None

    def _hist_push_asset(self, obj: RowObj) -> None:
        """Push the position of a written / individually read asset onto
        the previous-position stack (the '[' / ']' keys).

        Browser-history semantics: the push always happens *at the end*
        of where the user currently stands in the stack — going back with
        '[' and then writing / reading something drops the forward tail
        and appends the new address (the stack can not branch).  Only the
        address is stored, so a stack whose entries all point into
        designs that were re-enumerated still navigates (the address is
        resolved again by `_asset_at` when it is shown).  A stack over
        ``_HIST_MAX`` entries loses its oldest address.
        """
        addr = self._hist_asset_addr(obj)
        if addr is None:
            return  # the asset has no address to return to
        # a new entry after going back discards the forward entries
        del self._hist_addr[self._hist_pos + 1 :]
        self._hist_addr.append(int(addr))
        if len(self._hist_addr) > self._HIST_MAX:
            del self._hist_addr[0]
        self._hist_pos = len(self._hist_addr) - 1

    def action_hist_back(self) -> None:
        """'[' key: show the previous position of the stack."""
        if self._hist_pos <= 0:
            return  # nothing behind the current position
        self._hist_pos -= 1
        self._hist_show_current()

    def action_hist_fwd(self) -> None:
        """']' key: show the next position of the stack (a step in the
        direction the user came from with '[')."""
        if self._hist_pos < 0 or self._hist_pos >= len(self._hist_addr) - 1:
            return  # nothing in front of the current position
        self._hist_pos += 1
        self._hist_show_current()

    def _hist_show_current(self) -> None:
        """Show the register map at the stack position the user walked to
        with '[' / ']'.

        Only the address was stored, so the asset is looked up over the
        whole module tree (``_asset_at``, the same walk the regio tab's
        'm' key uses) and shown with ``_show_asset``, which switches the
        shown module / external mem and puts the table cursor on the row.
        The entry is *not* pushed again — navigating the stack must not
        change it.
        """
        addr = self._hist_addr[self._hist_pos]
        obj = self._asset_at(addr)
        if obj is None:
            self.notify(
                f"history {self._hist_pos + 1}/{len(self._hist_addr)}: "
                f"no register at {hex(addr)}",
                severity="warning",
            )
            return
        # like the regio tab's 'm' key: move the focus into the skmap tab
        # first (TabbedContent follows the focus), then show the row
        self._activate_tab("tab-registers")
        self._show_asset(obj)
        self.notify(f"{hex(addr)} -> {obj.name}")

    def action_clear_log(self) -> None:
        # 'c' clears the log of the *shown* tab: on the regio tab that
        # is the regio operations log (the focused regio view normally
        # consumes 'c' through its own binding — this also covers the
        # focus sitting outside the view, e.g. on the tab strip), on
        # the skmap tab the assert log
        if self._active_tab == "tab-regio" and self._regio_view is not None:
            self._regio_view.action_clear_log()
            return
        self._log_lines.clear()
        self._log_blocks.clear()
        if self._log_nav:
            # the logged asserts the cursor walks over are gone as well
            self.log_cursor_exit()
        self._log_nav_idx = -1
        self.log_view.clear()
        self._update_log_title()

    # ------------------------------------------------------------------
    # value editing (enter on a table row -> input line -> write/clear)
    # ------------------------------------------------------------------

    async def action_edit_selected_value(self) -> None:
        # enter in the regio tab submits its form; it must not also
        # start editing the register-map row
        if self.tabs.active != "tab-registers":
            return
        await self._edit_cursor_row()

    async def on_reg_map_table_edit_requested(
        self, event: RegMapTable.EditRequested
    ) -> None:
        await self._edit_cursor_row()

    async def _edit_cursor_row(self) -> None:
        """Enter on a table row: edit (rw/wt) or clear (rc) its value."""
        if self.table.row_count == 0:
            return
        row = self.table.cursor_row
        if row < 0 or row >= len(self._row_keys):
            return
        key = self._row_keys[row]
        obj = self._row_objs[key]
        # a previous edit that was never closed (tabbed or clicked away, see
        # on_descendant_blur) must not leak into this one
        await self._reset_value_inputs()
        if isinstance(obj, ExternalMemVec):
            # an ExternalMemVec view row: one lane, or the header row
            await self._edit_mem_row(key, obj, self._row_mem_idx.get(key))
            return
        if isinstance(obj, RFlag):
            # a flag row (a sub-row of a RegFlags register)
            self._edit_flag_row(key, obj)
            return
        if not isinstance(obj, Reg):
            return  # a plain external mem row is not editable
        lane_idx = self._row_reg_idx.get(key)
        if lane_idx is not None:
            # a lane row of an expanded vector register
            if obj.acc in (Acc.rw, Acc.wt):
                self._edit_lane = (key, lane_idx)
                self.value_input.placeholder = (
                    f"{obj.name}[{lane_idx}]: "
                    f"{obj.value_type.width}-bit value "
                    "(0x-hex or decimal"
                    + (", sint may be negative)" if obj.value_type.kind
                    is ValueKind.sint else ")")
                )
                # prefill with the current lane value, editable in place
                self.value_input.value = self._value_str(obj, lane_idx)
                self.value_input.focus()
            elif obj.acc == Acc.rc:
                self._hist_push_asset(obj)
                self._write_vec_row(key, obj, [(lane_idx, 0)], "CLEAR")
            # k (hardwired), na (no access), ro: nothing to edit
            return
        if obj.acc in (Acc.rw, Acc.wt):
            await self._open_value_input(row, obj)
        elif obj.acc == Acc.rc:
            self._hist_push_asset(obj)
            self._clear_row(row, obj)
        # k (hardwired), na (no access), ro: nothing to edit

    def _edit_flag_row(self, key: str, flag: RFlag) -> None:
        """Enter on a flag row: edit the flag of its parent register.

        A flag is a bit of a ``RegFlags`` register — or, when it has a
        ``vec_len``, a list of bits — and the input line is prefilled with
        its current value the way the row shows it: ``True`` / ``False``
        for a single bit, ``0b00000`` (one bit per vector index) for a
        vector flag.  The write always writes the **whole** parent
        register: skmap's ``RFlag.write_bool`` / ``write_list_bool``
        read-modify-write its cached value, so the other flags of the
        register keep theirs.

        An ``rc`` register is never written bit by bit (skmap only ever
        writes an all-zero value to it), so enter on one of its flag rows
        clears the whole register, like enter on the register's own row.
        """
        reg = flag.reg_flags
        if reg.acc == Acc.rc:
            # an rc register is only ever written all-zero, so a single rc
            # flag is never cleared on its own
            self.notify(
                f"{reg.name} is rc: enter clears the whole register "
                f"(every flag of it)",
                timeout=4,
            )
            self._hist_push_asset(reg)
            self._clear_row(self._row_keys.index(key), reg)
            return
        if not self._check_writable(f"{reg.name}.{flag.name}", reg.addr, reg.acc):
            return
        if flag.vec_len is None:
            where, forms = f"bit {flag.bit}", "0 / 1 or true / false"
        else:
            where = f"bits {flag.bit}..{flag.bit + flag.vec_len - 1}"
            forms = "0b-binary, decimal or 0x-hex"
        self.value_input.placeholder = (
            f"{reg.name}.{flag.name} ({where}): {forms}"
        )
        # prefill with the current flag value, in the form the row shows
        self.value_input.value = _flag_str(flag)
        self.value_input.focus()

    def _submit_flag_edit(self, key: str, flag: RFlag, inp: Input) -> None:
        """Submit the value input of a flag row (see _edit_flag_row)."""
        value = _parse_flag(flag, inp.value)
        if value is None:
            self.notify(
                # older version of python have an issue with putting new lines withing the f string's { }
                f"{flag.name}: {inp.value!r} is not a flag value ({'0 / 1 / true / false' if flag.vec_len is None else '0b-binary, decimal or 0x-hex'})",
                severity="warning",
            )
            return  # the focus and the input stay, the value can be fixed
        self.table.focus()
        inp.value = ""
        self._hist_push_asset(flag)
        self._run_regio(
            self._flag_write_async(key, flag, value),
            name=f"write {flag.name}",
        )

    async def _edit_mem_row(
        self, key: str, mem: ExternalMemVec, idx: int | None
    ) -> None:
        """Enter on an ExternalMemVec view row: ``idx`` None = the
        header row (edit / clear every lane), else one lane row."""
        if mem.acc in (Acc.rw, Acc.wt):
            if idx is None:
                self._edit_lane = (key, None)
                await self._open_vector_inputs(mem)
            else:
                self._edit_lane = (key, idx)
                self.value_input.placeholder = (
                    f"{mem.name}[{idx}]: "
                    f"{mem.value_type.width}-bit value "
                    "(0x-hex or decimal"
                    + (", sint may be negative)" if mem.value_type.kind
                    is ValueKind.sint else ")")
                )
                # prefill with the current lane value, editable in place
                self.value_input.value = self._value_str(mem, idx)
                self.value_input.focus()
        elif mem.acc == Acc.rc:
            self._hist_push_asset(mem)
            self._clear_mem_lanes(key, mem, idx)
        # k (hardwired) / na (no access) / ro: nothing to edit

    def _value_str(
        self, reg: Union[Reg, ExternalMemVec], idx: int | None = None
    ) -> str:
        """Current value of ``reg`` / mem (or lane ``idx``) for the
        input line.

        Hex for ``bits`` kinds (and for ``uint`` / ``sint`` while the
        ``x`` bits display is on), the binary form (``0b...``, ``True`` /
        ``False`` for a single bit) for a ``flag`` kind, decimal
        otherwise — the same form the table shows and the same number
        bases the input accepts.

        A reg with a recipe value conversion (``v_convert_wr`` / ``v_convert_rd``) is prefilled (and edited) with
        the value of the module user, the number the table shows, not
        with the raw value of the register.
        """
        kind = reg.value_type.kind
        if kind is ValueKind.bits or (
            kind in (ValueKind.uint, ValueKind.sint) and self._value_bits
        ):
            raw = (
                reg.read_idx_uint_cached(idx)
                if idx is not None
                else reg.read_uint_cached()
            )
            return _bits_str(raw, reg.value_type.width, kind)
        if (
            idx is None
            and isinstance(reg, Reg)
            and kind is ValueKind.flag
            and not reg.value_type.is_vec
        ):
            # the value column of a flag register is binary (a single bit
            # is shown as True / False), the input line uses that form too
            if reg.value_type.is_bool:
                return "True" if reg.read_bool_cached() else "False"
            return f"0b{reg.read_uint_cached():0{reg.value_type.width}b}"
        if isinstance(reg, Reg) and reg.has_v_convert:
            # the value of the module user, same as the value column
            return str(
                reg.read_converted_idx_cached(idx) if idx is not None
                else reg.read_converted_cached()
            )
        value = (
            _mem_lane_value(reg, idx)
            if idx is not None and isinstance(reg, ExternalMemVec)
            else (
                reg.read_idx_value_cached(idx)
                if idx is not None
                else reg.read_value_cached()
            )
        )
        if isinstance(value, str):
            return value
        return str(value)

    async def _reset_value_inputs(self) -> None:
        """Put the value input row back to its single input, writing nothing.

        A vector edit removes the single input and mounts one input per vector
        index.  An edit that is neither submitted (``enter``) nor cancelled
        (``escape``) -- tabbed or clicked away -- would otherwise leave those
        lane inputs up and the single input removed, and the next edit would
        break: a scalar one would fill an input that is not mounted (nothing
        to edit), a vector one would mount lane input ids that already exist
        (a textual ``DuplicateIds`` error).
        """
        for lane in self.value_inputs.query("ValueInput.lane"):
            await lane.remove()
        if self.value_input.parent is None:
            await self.value_inputs.mount(self.value_input)

    async def _end_value_edit(self, *, focus_table: bool = True) -> None:
        """Close the value edit without writing anything (``escape``, or the
        focus leaving the input row, see :meth:`_abandon_value_edit`)."""
        if self._step_prompt:
            # esc (or a tab away) on the 's' step increment prompt: the
            # increment stays, the input line goes back to its value role
            self._step_prompt = False
            self.value_input.placeholder = self._VALUE_PLACEHOLDER
        await self._reset_value_inputs()
        self._edit_lane = None
        self.value_input.value = ""
        if focus_table:
            self.table.focus()

    async def _abandon_value_edit(self) -> None:
        """Close a value edit the user tabbed or clicked away from.

        Runs deferred (``call_next``): the new focus has to be settled to tell
        a ``tab`` to the next lane input from a ``tab`` out of the input row.
        The focus is left where the user put it, only the edit state is
        cleaned up.
        """
        focused = self.focused
        if isinstance(focused, ValueInput) and focused.parent is self.value_inputs:
            return  # the focus stayed inside the value input row
        if (not self.value_inputs.query("ValueInput.lane")
                and self._edit_lane is None and not self._step_prompt
                and not self.value_input.value):
            return  # a submit already closed everything
        await self._end_value_edit(focus_table=False)

    def on_descendant_blur(self, event: events.DescendantBlur) -> None:
        """A value edit that lost the focus without a submit or a cancel is
        abandoned (``tab`` moves it on, a click moves it anywhere)."""
        if not isinstance(event.widget, ValueInput):
            return
        self.call_next(self._abandon_value_edit)

    async def _open_value_input(self, row: int, reg: Reg) -> None:
        vt = reg.value_type
        if vt.vec_len:
            await self._open_vector_inputs(reg)
            return
        self.value_input.placeholder = (
            f"{reg.name}: {vt.width}-bit value "
            "(0x-hex or decimal"
            + (", sint may be negative)"
               if vt.kind is ValueKind.sint else ")")
            # say what a hex value means, it writes the bits of the register
            + (" (0x-hex = bits, no conversion)"
               if reg.has_v_convert else "")
        )
        # prefill with the current value so it can be edited in place
        self.value_input.value = self._value_str(reg)
        self.value_input.focus()

    async def _open_vector_inputs(self, reg: Union[Reg, ExternalMemVec]) -> None:
        """Open one input column per vector index, each prefilled with
        the current lane value (``read_idx_value_cached``)."""
        vt = reg.value_type
        container = self.value_inputs
        # hide the single input for the duration of the vector edit
        await self._reset_value_inputs()
        if self.value_input.parent is not None:
            await self.value_input.remove()
        for idx in range(vt.vec_len):
            lane = ValueInput(
                id=f"value-input-{idx}",
                classes="lane",
                placeholder=f"{reg.name}[{idx}]",
                value=self._value_str(reg, idx),
            )
            await container.mount(lane)
        container.query_one("ValueInput.lane").focus()

    async def _close_vector_inputs(self) -> None:
        """Remove the lane inputs and restore the single input."""
        await self._reset_value_inputs()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if not isinstance(event.input, ValueInput):
            return  # the regio tab's form inputs (handled by the view)
        if self._step_prompt:
            # the value input line doubled as the step increment prompt
            # (action_set_step_value): a number of at least one sets it,
            # anything else keeps the current increment
            self._step_prompt = False
            self.value_input.placeholder = self._VALUE_PLACEHOLDER
            self.value_input.value = ""
            try:
                step = int(event.value.strip(), 0)   # decimal or 0x-hex
            except ValueError:
                step = 0
            if step < 1:
                logging.warning(
                    "step increment %r rejected (need a decimal or 0x-hex "
                    "number >= 1): the step stays %d",
                    event.value, self._step_value,
                )
            else:
                self._step_value = step
                self.notify(f"step increment = {step}", timeout=3)
            if self.table.row_count:
                self.table.focus()
            return
        if self.table.row_count == 0:
            return
        row = self.table.cursor_row
        if row < 0 or row >= len(self._row_keys):
            return
        lanes = self.value_inputs.query("ValueInput.lane")
        edit_lane = self._edit_lane
        self._edit_lane = None
        if edit_lane is not None:
            # a lane edit: one lane of an ExternalMemVec view, one lane
            # of an expanded vector register, or (index None) the header
            # row of a vec mem view (every lane)
            key, idx = edit_lane
            obj = self._row_objs.get(key)
            if not isinstance(obj, (Reg, ExternalMemVec)):
                return
            if idx is None:
                if not lanes:
                    return
                values = [self._parse_lane(obj, str(l.value)) for l in lanes]
                if any(v is None for v in values):
                    # keep focus + values so the user can fix them
                    self._edit_lane = edit_lane
                    return
                await self._close_vector_inputs()
                self.table.focus()
                pairs = [
                    (self._mem_lane_key(i), i, v) for i, v in enumerate(values)
                ]
                self._hist_push_asset(obj)
                self._run_regio(
                    self._write_mem_lanes_async(obj, pairs),
                    name=f"write {obj.name}",
                )
            else:
                value = self._parse_lane(obj, event.input.value)
                if value is None:
                    # keep focus + value so the user can fix the input
                    self._edit_lane = edit_lane
                    return
                self.table.focus()
                event.input.value = ""
                if isinstance(obj, ExternalMemVec):
                    self._hist_push_asset(obj)
                    self._run_regio(
                        self._write_mem_lanes_async(obj, [(key, idx, value)]),
                        name=f"write {obj.name}[{idx}]",
                    )
                else:
                    self._hist_push_asset(obj)
                    self._write_vec_row(
                        key, obj, [(idx, value)], "WRITE",
                        raws=[_is_raw_write(obj, event.input.value)],
                    )
            return
        obj = self._row_objs[self._row_keys[row]]
        if isinstance(obj, RFlag):
            # a flag row edit (enter on a flag, see _edit_flag_row)
            self._submit_flag_edit(self._row_keys[row], obj, event.input)
            return
        if not isinstance(obj, Reg) or obj.acc not in (Acc.rw, Acc.wt):
            return
        if lanes:
            await self._submit_vector_edit(obj, lanes)
        else:
            self._submit_scalar_edit(row, obj, event.input)

    def _submit_scalar_edit(self, row: int, reg: Reg, inp: Input) -> None:
        value = self._parse_value(reg, inp.value)
        if value is None:
            # keep focus + value so the user can fix the input
            return
        raw = _is_raw_write(reg, inp.value)
        self.table.focus()
        inp.value = ""
        self._hist_push_asset(reg)
        self._write_row(row, reg, value, "WRITE", raw)

    async def _submit_vector_edit(self, reg: Reg, lanes) -> None:
        texts = [str(l.value) for l in lanes]
        values = [self._parse_lane(reg, t) for t in texts]
        if any(v is None for v in values):
            # keep focus + values so the user can fix them
            return
        raws = [_is_raw_write(reg, t) for t in texts]
        row = self.table.cursor_row
        await self._close_vector_inputs()
        self.table.focus()
        self._hist_push_asset(reg)
        self._write_vec_row(
            self._row_keys[row], reg, list(enumerate(values)), "WRITE", raws
        )

    async def on_value_input_canceled(self, event: ValueInput.Canceled) -> None:
        await self._end_value_edit()

    @staticmethod
    def _parse_lane(asset, text: str) -> int | float | None:
        """Parse a value for ``asset`` (Reg or ExternalMemVec): decimal
        or 0x-prefixed hex, a float for a recipe ``v_type = 'f'``.

        A hex value of a register with a value conversion is the value of the
        register (its bits), a decimal value the value of the user of the
        module, see _is_raw_write.

        A ``sint`` value may be negative as decimal (``-8``) or as a hex
        *bit pattern*: a hex value only has to fit the value width, and
        if the MSB of the width is set the value is negative (like a
        static cast from unsigned to signed, e.g. ``0xF8`` -> ``-8`` for
        a 12-bit sint).  Plain decimal outside the signed range is
        rejected.

        Returns ``None`` if the text does not fit the value kind / width
        or, for a Reg, does not pass its ``v_check`` — the same condition
        ``Reg.check_value_limit()`` would raise on, so the write is
        aborted before it reaches the device.  The bits of a register with
        a value conversion (a hex input, see _is_raw_write) are not checked
        against the ``v_check`` of the user value they stand for.
        """
        vt = asset.value_type
        t = text.strip()
        is_reg = isinstance(asset, Reg)
        # a hex input of a reg with a value conversion writes the bits of the
        # register, it stays in the domain of the register
        raw = is_reg and _is_raw_write(asset, t)
        if is_reg and asset.v_type.is_float and not _is_hex_literal(t):
            # the value of the module user is a float (recipe v_type 'f')
            try:
                return float(t)
            except ValueError:
                return None
        word = _bool_word(t) if vt.kind is ValueKind.flag else None
        if word is not None:
            # a one bit value can be entered like it is shown (True/False)
            v = word
        else:
            try:
                v = int(t, 0)
            except ValueError:
                return None
        if vt.kind is ValueKind.sint:
            if v < 0:
                if v < -(1 << (vt.width - 1)):
                    return None
            elif v >= (1 << (vt.width - 1)):
                # a hex value is a raw bit pattern of the value width:
                # it only needs to fit elem_w bits, and the elem_w MSB
                # is the sign bit (static cast: 0xF8 -> -8 for 12 bits)
                if not _is_hex_literal(t) or v >= (1 << vt.width):
                    return None
                v -= 1 << vt.width
        elif not 0 <= v < (1 << vt.width):
            return None
        if is_reg and not raw and asset.ass_check_value_limit(v) >= Ass.error:
            return None
        return v

    # tries to find a value that passes the v_check of a reg
    _RANDOM_CHECK_TRIES = 64

    @staticmethod
    def _random_limit_value(reg: Reg) -> int | float | None:
        """A random trigger value for ``reg``: within the value kind /
        width range and passing the ``v_check`` of the reg.

        The value is a value of the module user: a float for a recipe
        ``v_type = 'f'``, an int otherwise (with a value conversion the reg
        converts it when it is written).

        Returns ``None`` if no value passes the ``v_check``.
        """
        vt = reg.value_type
        if vt.kind is ValueKind.sint:
            lo, hi = -(1 << (vt.width - 1)), (1 << (vt.width - 1)) - 1
        else:
            lo, hi = 0, (1 << vt.width) - 1
        for _ in range(SkmapUiApp._RANDOM_CHECK_TRIES):
            v: int | float = random.randint(lo, hi)
            if reg.v_type.is_float:
                v = float(v) + random.random()
            if reg.ass_check_value_limit(v) >= Ass.error:
                continue
            if reg.has_v_convert:
                # the converted value has to fit the register too
                try:
                    reg.check_value_fits_reg(reg.to_raw(v))
                except ValueError:
                    continue
            return v
        return None

    @staticmethod
    def _parse_value(reg: Reg, text: str) -> int | float | None:
        """Parse the input text for a scalar ``reg``.

        Accepts decimal or 0x-prefixed hex (and a float for a recipe
        ``v_type = 'f'``, see ``_parse_lane``).
        """
        return SkmapUiApp._parse_lane(reg, text)

    def _write_vec_row(
        self,
        key: str,
        reg: Reg,
        pairs: list[tuple[int, int]],
        op: str = "WRITE",
        raws: Optional[list[bool]] = None,
    ) -> None:
        """Write (idx, value) lanes of a vector register to the device,
        async (see ``_write_vec_row_async``).  ``raws`` marks the lanes
        that set the bits of the register directly (see _is_raw_write)."""
        self._run_regio(
            self._write_vec_row_async(key, reg, pairs, op, raws),
            name=f"{op.lower()} {reg.name}",
        )

    def _clear_row(self, row: int, reg: Reg) -> None:
        value = (
            [0] * reg.value_type.vec_len if reg.value_type.vec_len else 0
        )
        self._write_row(row, reg, value, "CLEAR")

    def _write_row(self, row: int, reg: Reg, value, op: str, raw: bool = False) -> None:
        """Write ``value`` (or zero for ``CLEAR``) to the device, async.

        Uses skmap's non-cached ``write_*`` so the write reaches the
        regio (firmware / cache file); the row is then refreshed with a
        non-cached read so the table shows the real device state.

        ``raw`` writes the bits of the register directly, without the
        ``v_convert_wr`` / ``v_convert_rd`` of the recipe (see _is_raw_write).
        """
        key = self._row_keys[row]
        self._run_regio(
            self._write_row_async(key, reg, value, op, raw),
            name=f"write {reg.name}",
        )

    async def _wait_refresh_idle(self) -> None:
        """Hold until no periodic refresh is in flight (see
        ``_refresh_idle``): a register write must not land in the
        middle of a refresh, or the refresh would read (or clear) the
        value while it is being written."""
        while not self._refresh_idle.is_set():
            await self._refresh_idle.wait()

    async def _write_row_async(
        self, key: str, reg: Reg, value, op: str, raw: bool = False
    ) -> None:
        # hold the write until an in-flight refresh has finished
        await self._wait_refresh_idle()
        # abort values that do not pass the v_check of the reg before the
        # write (Reg.check_value_limit() would raise). A raw write is not
        # checked here: its value is the bits of the register, the reg
        # checks the user value those bits stand for.
        values = value if isinstance(value, list) else [value]
        if not raw and any(reg.ass_check_value_limit(v) >= Ass.error for v in values):
            logging.warning(
                "%s to %s @ %s aborted: value does not pass the check '%s'",
                op, reg.name, hex(reg.addr),
                reg.v_check if reg.v_check is not None else '<no check>',
            )
            return
        try:
            if op == "CLEAR":
                await self._regio(reg.write_zero())
            elif reg.has_v_convert and not raw:
                # the UI writes the value of the module user, the reg converts
                # it with the recipe v_convert_wr
                await self._regio(reg.write_converted(value))
            elif isinstance(value, list):
                if reg.value_type.kind is ValueKind.sint:
                    await self._regio(reg.write_list_sint(value))
                else:
                    await self._regio(reg.write_list_uint(value))
            elif reg.value_type.kind is ValueKind.sint:
                await self._regio(reg.write_sint(value))
            else:
                await self._regio(reg.write_uint(value))
        except Exception as err:  # noqa: BLE001
            logging.warning(
                "%s to %s @ %s failed: %s", op, reg.name, hex(reg.addr), err
            )
            return
        # the write updated the skmap cache: refresh the shown value from
        # it (no read-back from the device)
        self._refresh_rows_from_cache(key, reg)

    async def _write_vec_row_async(
        self,
        key: str,
        reg: Reg,
        pairs: list[tuple[int, int]],
        op: str = "WRITE",
        raws: Optional[list[bool]] = None,
    ) -> None:
        """Write the given (idx, value) lanes one at a time:
        ``write_idx_uint`` / ``write_idx_sint`` for a raw lane (the bits of
        the register, what the generated ``*_write_*_raw`` functions call),
        ``write_idx_converted`` for a lane of a reg with a value conversion,
        else the ``write_idx_*`` of the value kind. The shown cells are
        then refreshed from the skmap cache (no read-back)."""
        if raws is None:
            raws = [False] * len(pairs)
        assert len(raws) == len(pairs), \
            f'{reg.name}: {len(pairs)} lanes, {len(raws)} raw flags' 
        # hold the write until an in-flight refresh has finished
        await self._wait_refresh_idle()
        # abort values that do not pass the v_check of the reg before the
        # write (see _write_row_async, a raw lane is not checked here)
        if any(
            reg.ass_check_value_limit(v) >= Ass.error
            for (idx, v), raw in zip(pairs, raws)
            if not raw
        ):
            logging.warning(
                "%s to %s @ %s aborted: value does not pass the check '%s'",
                op, reg.name, hex(reg.addr),
                reg.v_check if reg.v_check is not None else '<no check>',
            )
            return

        def writer(idx: int, raw: bool):
            if raw or not reg.has_v_convert:
                # the bits of the register, without the value conversion
                return (
                    reg.write_idx_sint
                    if reg.value_type.kind is ValueKind.sint
                    else reg.write_idx_uint
                )
            return reg.write_converted_idx

        try:
            async with self._regio_lock:
                for (idx, value), raw in zip(pairs, raws):
                    await writer(idx, raw)(idx, value)
        except Exception as err:  # noqa: BLE001
            logging.warning(
                "%s to %s @ %s failed: %s", op, reg.name, hex(reg.addr), err
            )
            return
        # the write updated the skmap cache: refresh the shown value (and
        # every lane row) from it (no read-back from the device)
        self._refresh_rows_from_cache(key, reg)

    async def _write_mem_lanes_async(
        self, mem: ExternalMemVec, pairs: list[tuple[str, int, int]]
    ) -> None:
        """Write (row key, lane, value) pairs to an ExternalMemVec with
        ``write_idx_uint`` / ``write_idx_sint`` (chosen by the value
        kind), then refresh the shown lanes from the skmap cache."""
        # hold the write until an in-flight refresh has finished
        await self._wait_refresh_idle()
        writer = (
            mem.write_idx_sint
            if mem.value_type.kind is ValueKind.sint
            else mem.write_idx_uint
        )
        try:
            async with self._regio_lock:
                for _key, idx, value in pairs:
                    await writer(idx, value)
        except Exception as err:  # noqa: BLE001
            logging.warning(
                "write to %s @ %s idx %s failed: %s",
                mem.name,
                hex(mem.base_addr),
                [i for _k, i, _v in pairs],
                err,
            )
            return
        # refresh the shown lanes from the cache (the write updated it;
        # there is no read-back from the device)
        for key, idx, _value in pairs:
            if self._row_objs.get(key) is not mem:
                continue  # the view was switched meanwhile
            self._update_row_value(key, self._mem_lane_value_text(mem, idx))

    def _clear_mem_lanes(
        self, key: str, mem: ExternalMemVec, idx: int | None
    ) -> None:
        """Enter on an rc ExternalMemVec view row: write zero to the
        lane (or to every lane on the header row)."""
        if idx is None:
            pairs = [
                (self._mem_lane_key(i), i) for i in range(mem.vec_len())
            ]
        else:
            pairs = [(key, idx)]
        self._run_regio(
            self._clear_mem_lanes_async(mem, pairs), name=f"clear {mem.name}"
        )

    async def _clear_mem_lanes_async(
        self, mem: ExternalMemVec, pairs: list[tuple[str, int]]
    ) -> None:
        """Write zero to the lanes, then refresh them from the skmap cache."""
        # hold the write until an in-flight refresh has finished
        await self._wait_refresh_idle()
        writer = (
            mem.write_idx_sint
            if mem.value_type.kind is ValueKind.sint
            else mem.write_idx_uint
        )
        try:
            async with self._regio_lock:
                for _key, idx in pairs:
                    await writer(idx, 0)
        except Exception as err:  # noqa: BLE001
            logging.warning(
                "clear of %s @ %s failed: %s", mem.name, hex(mem.base_addr), err
            )
            return
        # refresh the shown lanes from the cache (the write updated it;
        # there is no read-back from the device)
        for key, idx in pairs:
            if self._row_objs.get(key) is not mem:
                continue
            self._update_row_value(key, self._mem_lane_value_text(mem, idx))

    def action_trigger_selected(self) -> None:
        if self.table.row_count == 0 or self.table.cursor_row < 0:
            return
        row = self.table.cursor_row
        if row >= len(self._row_keys):
            return
        obj = self._row_objs[self._row_keys[row]]
        if isinstance(obj, RFlag):
            self._trigger_flag(row, obj)
        elif isinstance(obj, ExternalMem):
            self._trigger_mem(row, obj)
        else:
            lane_idx = self._row_reg_idx.get(self._row_keys[row])
            if lane_idx is not None:
                self._trigger_reg_lane(row, obj, lane_idx)
            else:
                self._trigger_reg(row, obj)

    def _trigger_reg(self, row: int, reg: Reg) -> None:
        """Trigger a register row (device I/O, see module docstring)."""
        key = self._row_keys[row]
        if reg.acc in (Acc.rw, Acc.wt):
            if isinstance(reg, RegVec):
                value = [
                    self._random_limit_value(reg)
                    for _ in range(reg.value_type.vec_len)
                ]
            else:
                value = self._random_limit_value(reg)
            values = value if isinstance(value, list) else [value]
            if any(v is None for v in values):
                logging.warning(
                    "trigger of %s @ %s skipped: no value fits the check / width of the register",
                    reg.name, hex(reg.addr),
                )
                return
            self._write_row(row, reg, value, "WRITE")
        elif reg.acc in (Acc.k, Acc.na):
            return  # k (hardwired) / na (no access): nothing to do
        else:
            # ro / rc: read from the device (updates the cache too)
            self._run_regio(
                self._read_row_async(key, reg), name=f"read {reg.name}"
            )

    def _trigger_reg_lane(self, row: int, reg: Reg, idx: int) -> None:
        """Trigger a lane row of an expanded vector register: writable
        lanes are *written* (a random value within the reg's min / max
        limits, just that lane); ro / rc lanes *read* the register
        (the header row and every lane row are updated)."""
        key = self._row_keys[row]
        if reg.acc in (Acc.rw, Acc.wt):
            value = self._random_limit_value(reg)
            if value is None:
                logging.warning(
                    "trigger of %s[%d] @ %s skipped: no value fits the check / width of the register",
                    reg.name, idx, hex(reg.addr),
                )
                return
            self._write_vec_row(key, reg, [(idx, value)])
        elif reg.acc in (Acc.k, Acc.na):
            return  # k (hardwired) / na (no access): nothing to do
        else:
            self._run_regio(
                self._read_row_async(key, reg), name=f"read {reg.name}"
            )

    def _trigger_flag(self, row: int, flag: RFlag) -> None:
        """Trigger a flag row (device I/O, see module docstring)."""
        key = self._row_keys[row]
        reg = flag.reg_flags
        if reg.acc in (Acc.rw, Acc.wt):
            value = random.random() < 0.5
            self._run_regio(
                self._flag_write_async(key, flag, value),
                name=f"write {reg.name}.{flag.name}",
            )
        elif reg.acc in (Acc.k, Acc.na):
            return  # k (hardwired) / na (no access): nothing to do
        else:
            self._run_regio(
                self._read_row_async(key, flag),
                name=f"read {reg.name}.{flag.name}",
            )

    async def _flag_write_async(
        self, key: str, flag: RFlag, value: Union[bool, list[bool]]
    ) -> None:
        """Write a flag: one bool for a single flag bit, one bool per
        vector index for a vector flag.

        skmap read-modify-writes the cached value of the parent ``RegFlags``
        register and writes **the whole register** to the device, so the
        other flags of the register keep their value.  Run by the step pump
        (the '+' / '-' toggle) and by the enter edit (see
        ``_submit_flag_edit``); the value is read from the cache at run
        time."""
        reg = flag.reg_flags
        # hold the write until an in-flight refresh has finished
        await self._wait_refresh_idle()
        try:
            if isinstance(value, list):
                await self._regio(flag.write_list_bool(value))
            else:
                await self._regio(flag.write_bool(value))
        except Exception as err:  # noqa: BLE001
            logging.warning(
                "write to %s.%s @ %s failed: %s",
                reg.name, flag.name, hex(reg.addr), err,
            )
            return
        # the write updated the skmap cache: refresh the whole RegFlags
        # (its header row and every flag under it) from it (no read-back)
        self._refresh_rows_from_cache(key, flag)

    def _trigger_mem(self, row: int, mem: ExternalMem) -> None:
        """Trigger an external mem row: read it from the device (a lane
        row of an ExternalMemVec view reads just that lane)."""
        if not isinstance(mem, ExternalMemCached):
            logging.warning(
                "%s @ %s not cached yet (run read_cache_tree first)",
                mem.name, hex(mem.base_addr),
            )
            return
        if mem.acc in (Acc.k, Acc.na):
            return  # k (hardwired) / na (no access): nothing to do
        key = self._row_keys[row]
        self._run_regio(self._read_row_async(key, mem), name=f"read {mem.name}")


def auto_int(s: str) -> int:
    """argparse type: integer from a decimal or 0x-prefixed string."""
    return int(s, 0)


def _import_module_spec(spec : str) -> None:
    """Import a generated skmap module so it registers with the factory.

    Executing the module registers its ``skmap.Module`` subclasses
    (``skmap.register_Module``), so ``make_module`` can instantiate the
    head IDs found in the regio / cache file.

    ``spec`` is a python module name (``pkg.recipe_test_bench_module``)
    or the path of a generated ``.py`` file, which is loaded from the
    file (same ``-I`` behavior as ``skmap_plot_regs``).
    """
    path = Path(spec)
    if spec.endswith(".py") or path.is_file():
        if not path.is_file():
            raise SystemExit(f"-I: skmap module file not found: {spec}")
        path = path.resolve()
        spec_obj = importlib.util.spec_from_file_location(path.stem, path)
        if spec_obj is None or spec_obj.loader is None:
            raise ImportError(f"cannot import module file: {path}")
        module = importlib.util.module_from_spec(spec_obj)
        sys.modules[path.stem] = module   # keep a later import consistent
        spec_obj.loader.exec_module(module)
    else:
        importlib.import_module(spec)


async def _smoke(app: "SkmapUiApp") -> None:
    """Headless smoke test: start, wait for the assert check, report, exit."""
    async with app.run_test() as pilot:
        for _ in range(500):
            if app.asserts_checked:
                break
            await pilot.pause()
    if not app.asserts_checked:
        raise SystemExit("smoke FAILED: assert check did not complete")
    print(
        f"smoke OK: {app.top_module.name()} "
        f"worst={app.last_worst_ass.name} asserts={len(app.last_asserts)}"
    )
    for line in app._log_lines:
        print(f"  {line}")


def main() -> None:
    """Console-script entry point: run the TUI on a skmap module.

    By default a live regio TCP connection is used (``-i/--host`` /
    ``-p/--port``).  With ``--load-cache-file`` the module is built from a
    skelregi cache file (see ``regio``); with ``--demo`` the built-in
    demo module is used (no device needed).

    Module build and TUI run in a *single* asyncio loop (``run_async()``):
    the regio TCP client is asyncio-based, so the connection created
    while building the module must stay alive inside the TUI event loop.
    """
    parser = argparse.ArgumentParser(
        prog="skmap-ui",
        description="SKMap User Interface — browse a skmap module register map",
    )
    parser.add_argument(
        "-a", "--addr",
        type=auto_int,
        default=0,
        help="Module regio address (defaults to 0)",
    )
    parser.add_argument(
        "-I", "--import",
        dest="imports",
        action="append",
        default=[],
        metavar="MODULE|FILE.py",
        help="Import a python module or a generated skmap module .py file "
             "first (registers the module classes; repeatable, needed for "
             "--load-cache-file and -i/--host)",
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Headless smoke test: start, wait for the assert check, "
             "print the result and exit",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Run in demo mode"
    )
    parser.add_argument(
        "--asserts-level",
        default="warn",
        choices=[ass.name for ass in asserts_levels],
        help="Assert level (default: warn); asserts at or above this "
             "level are logged. Cycle at runtime with the 'L' key, or "
             "step it in the settings palette ('/').",
    )
    parser.add_argument(
        "--refresh",
        type=float,
        default=0.0,
        help="Periodically read the registers the settings select (the "
             "shown module, the registers that carry an assert) and "
             "re-check the asserts every N seconds (0 = off, default: 0). "
             "Cycle at runtime with the 'u' (update) key; the '/' key "
             "opens the settings palette (rate, what the update reads, and "
             "its 'clear rc' box); the 'R' (read all) key does a one-shot "
             "read of all modules."
    )

    regio.cli_utils.add_parser_args(parser)

    args = parser.parse_args()

    for module_spec in args.imports:
        _import_module_spec(module_spec)

    if args.demo:
        print("mode: built-in demo module")
    elif args.load_cache_file is not None:
        print(f"mode: regio cache file {args.load_cache_file}")
    else:
        print(f"mode: live regio TCP server {args.host}:{args.port}")

    logging.basicConfig(level=logging.WARNING)
    asyncio.run(_main_async(args))


async def _main_async(args) -> None:
    """Build the module and run the TUI in one asyncio loop."""
    if args.demo:
        from skmap_ui.demo import make_demo_module
        top_module = make_demo_module()
    else:
        top_module = await skmap.cli_utils.make_module_from_args(args)
    app = SkmapUiApp(
        top_module,
        asserts_level=Ass[args.asserts_level],
        refresh=args.refresh or None,
    )
    if args.smoke:
        await _smoke(app)
    else:
        await app.run_async()
