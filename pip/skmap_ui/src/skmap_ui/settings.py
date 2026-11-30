"""Settings palette of skmap_ui (the ``/`` key of the skmap tab).

The palette holds what the single keys also change but cannot express:
the periodic update (the ``u`` key cycles a fixed list of rates, the
palette takes any rate in seconds), the assert log level (``L`` cycles
it, the palette steps it with ``+`` / ``-``) and the ``+`` / ``-`` step
increment (``s`` prompts for it in the value input line).

It is a modal screen: while it is open the keys of the register map do
not fire, and ``escape`` closes it.  Every widget applies *as it
changes*, so the palette can stay open while the update it just enabled
ticks; a number input applies on ``enter`` too (which closes the
palette) and while it is typed in, as long as what it holds is valid.

Every value lives on the app: the screen only reads / writes these
members of :class:`skmap_ui.app.SkmapUiApp` (see its "settings"
section):

``update_enabled`` / ``set_update_enabled``
    the 'updating' box: a periodic update runs
``update_rate`` / ``set_update_rate``
    the 'rate' box: the period of that update in seconds (a float)
``update_reg_map`` / ``set_update_reg_map``
    the 'reg map' box: the update reads the registers the register map
    currently shows
``update_asserts`` / ``set_update_asserts``
    the 'asserts' box: the update reads every register of the tree that
    carries an assert
``_update_clears_rc`` / ``set_update_clears_rc``
    the 'RC' box: the update clears the rc registers it read
``asserts_level`` / ``step_asserts_level``
    the assert log level (the lowest severity the log shows)
``_step_value`` / ``set_step_increment``
    the increment the ``+`` / ``-`` keys add to / take from a value
"""

from typing import TYPE_CHECKING, cast

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Checkbox, Input, Label, Static

if TYPE_CHECKING:
    from skmap_ui.app import SkmapUiApp


class SettingsScreen(ModalScreen[None]):
    """The '/' settings palette: update scope / rate, assert level, step."""

    CSS = """
    SettingsScreen {
        align: center middle;
    }

    /* the palette: one column of groups (update / assert log / step), a
       fixed width so the fields of every group line up */
    #settings {
        width: 64;
        max-width: 100%;
        height: auto;
        padding: 1 2;
        border: round $primary;
        background: $surface;
    }

    /* a group: a bold title over its rows */
    #settings .group {
        width: 100%;
        height: auto;
        margin-top: 1;
        text-style: bold;
        color: $primary;
    }

    #settings Label.group:first-child {
        margin-top: 0;
    }

    /* a row of a group: fields flow left, one line tall */
    #settings .row {
        width: 100%;
        height: auto;
        padding-left: 1;
    }

    #settings .row > * {
        height: auto;
    }

    #settings Checkbox {
        /* compact: a plain [X] box with its name beside it, so the whole
           update selection fits one line (an input is 3 lines tall, so a
           box per line would make the palette need a whole page) */
        width: auto;
        margin-right: 2;
    }

    /* the name of a field, in its own column */
    #settings .field {
        width: 13;
        color: $text 70%;
    }

    #settings .num {
        width: 12;
    }

    #settings-level {
        width: auto;
    }

    #settings .hint {
        width: auto;
        margin-left: 2;
        color: $text 50%;
    }

    #settings-foot {
        width: 100%;
        margin-top: 1;
        align-horizontal: center;
        color: $text 60%;
    }
    """

    BINDINGS = [
        Binding("escape", "close", "Close"),
        Binding("enter", "close", "Close", show=False),
        Binding("+", "level_up", "Level +"),
        Binding("-", "level_down", "Level -"),
    ]

    def __init__(self) -> None:
        super().__init__()
        #: the app whose settings are edited (see the module docstring)
        self.skmap: "SkmapUiApp" = cast("SkmapUiApp", self.app)
        #: the values this screen filled or applied itself.  Setting a
        #: checkbox / input value posts its Changed message, which arrives
        #: *after* on_mount — applying that again would e.g. restart the
        #: update at the rate of the box while the 'u' keys have it at
        #: another one, so a Changed holding one of these values is the
        #: screen's own doing and is ignored
        self._own: dict[str, object] = {}

    # ------------------------------------------------------------------
    # compose
    # ------------------------------------------------------------------

    def compose(self) -> ComposeResult:
        """The palette, grouped by what it configures: **update** (the
        periodic read), **assert log** (its level) and **step** (the
        ``+`` / ``-`` increment).  Every group is a plain form: the name
        of a field in its column, the widget that holds it next to it."""
        with Vertical(id="settings"):
            yield Label("update", classes="group")
            with Horizontal(classes="row"):
                yield Checkbox("updating", id="set-update", compact=True)
                yield Checkbox("reg map", id="set-reg-map", compact=True)
                yield Checkbox("asserts", id="set-asserts", compact=True)
                yield Checkbox("clear rc", id="set-rc", compact=True)
            with Horizontal(classes="row"):
                yield Label("rate (s)", classes="field")
                yield Input(id="set-rate", placeholder="1.0", classes="num")
            yield Label("assert log", classes="group")
            with Horizontal(classes="row"):
                yield Label("level", classes="field")
                yield Static("", id="settings-level")
                yield Static("+ / -", classes="hint")
            yield Label("step", classes="group")
            with Horizontal(classes="row"):
                yield Label("increment", classes="field")
                yield Input(id="set-step", placeholder="1", classes="num")
            yield Static("enter / esc: close", id="settings-foot")

    def on_mount(self) -> None:
        """Fill the widgets with the values the app holds."""
        skmap = self.skmap
        for widget_id, value in (
            ("set-update", skmap.update_enabled),
            ("set-reg-map", skmap.update_reg_map),
            ("set-asserts", skmap.update_asserts),
            ("set-rc", skmap._update_clears_rc),
        ):
            checkbox = self.query_one(f"#{widget_id}", Checkbox)
            self._own[widget_id] = value
            checkbox.value = value
        for widget_id, text in (
            ("set-rate", f"{skmap.update_rate:g}"),
            ("set-step", f"{skmap._step_value}"),
        ):
            widget = self.query_one(f"#{widget_id}", Input)
            self._own[widget_id] = text
            widget.value = text
        self._update_level()
        # a checkbox (not an input) starts: +/- (the assert level) are free
        self.query_one("#set-update", Checkbox).focus()

    # ------------------------------------------------------------------
    # widgets -> app
    # ------------------------------------------------------------------

    #: checkbox id -> the app method that takes its value
    _CHECKBOX_SETTERS = {
        "set-update": "set_update_enabled",
        "set-reg-map": "set_update_reg_map",
        "set-asserts": "set_update_asserts",
        "set-rc": "set_update_clears_rc",
    }

    def on_checkbox_changed(self, event: Checkbox.Changed) -> None:
        """A checkbox applies as it is toggled (the palette stays open)."""
        widget_id = event.checkbox.id
        if self._own.get(widget_id) == event.value:
            return  # the value this screen filled itself, not a toggle
        setter = self._CHECKBOX_SETTERS.get(widget_id)
        if setter is None:
            return
        self._own[widget_id] = event.value
        getattr(self.skmap, setter)(event.value)

    def on_input_changed(self, event: Input.Changed) -> None:
        """A number input applies while it is typed in, as long as what it
        holds is a valid value (a half typed '1.' keeps the last one)."""
        self._apply_input(event.input)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        """enter on a number input: apply it and close the palette."""
        if self._apply_input(event.input):
            self.dismiss(None)

    def _apply_input(self, widget: Input) -> bool:
        """Write a number input to the app; False (and a warning) when the
        text is not a value that option takes."""
        text = widget.value.strip()
        if self._own.get(widget.id) == text:
            return True  # nothing typed since it was filled / applied
        try:
            if widget.id == "set-rate":
                rate = float(text)
                if rate <= 0:
                    raise ValueError("the update rate has to be > 0 seconds")
                self.skmap.set_update_rate(rate)
            elif widget.id == "set-step":
                step = int(text, 0)
                if step < 1:
                    raise ValueError("the step increment has to be >= 1")
                self.skmap.set_step_increment(step)
            else:
                return True
        except ValueError as err:
            widget.valid = False
            self.notify(str(err), severity="warning", timeout=3)
            return False
        self._own[widget.id] = text
        widget.valid = True
        return True

    # ------------------------------------------------------------------
    # assert log level (+ / -)
    # ------------------------------------------------------------------

    def _update_level(self) -> None:
        """Show the level the app holds (the border title of the log shows
        the same text)."""
        self.query_one("#settings-level", Static).update(
            str(self.skmap.asserts_level.name)
        )

    def action_level_up(self) -> None:
        """'+' key: one level up (less of the log shown)."""
        self.skmap.step_asserts_level(+1)
        self._update_level()

    def action_level_down(self) -> None:
        """'-' key: one level down (more of the log shown)."""
        self.skmap.step_asserts_level(-1)
        self._update_level()

    def action_close(self) -> None:
        """'escape' key: close the palette (the values stay applied)."""
        self.dismiss(None)
