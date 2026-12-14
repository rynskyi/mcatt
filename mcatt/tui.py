"""Interactive panel: one row per channel, every change is applied at once."""

import curses
import locale
from collections.abc import Callable

from .device import Attenuator
from .errors import AttenuatorError, AttenuatorUnreachable
from .models import AttenuatorModel

POLL_PERIOD = 1000  # [ms] how often the panel re-reads the device
COARSE_STEP = 1.0  # [dB] the [ ] keys
JUMP_STEP = 10.0  # [dB] the { } keys

_KEYS_ENTER = (curses.KEY_ENTER, 10, 13)
_KEYS_BACKSPACE = (curses.KEY_BACKSPACE, 127, 8)
_KEY_ESCAPE = 27
_BAR_LEFT = 17  # column where the bars start

# key → (direction, size [dB]); size None means the model's own step
_NUDGES: dict[int, tuple[int, float | None]] = {
    curses.KEY_LEFT: (-1, None),
    ord("h"): (-1, None),
    curses.KEY_RIGHT: (+1, None),
    ord("l"): (+1, None),
    ord("["): (-1, COARSE_STEP),
    ord("]"): (+1, COARSE_STEP),
    ord("{"): (-1, JUMP_STEP),
    ord("}"): (+1, JUMP_STEP),
}


def run_tui(attenuator: Attenuator, model: AttenuatorModel, title: str) -> None:
    locale.setlocale(locale.LC_ALL, "")  # lets curses draw the bar characters
    curses.wrapper(_run_loop, AttenuatorPanel(attenuator, model), title)


class AttenuatorPanel:
    """What the panel shows and what each key does; drawing lives outside."""

    def __init__(self, attenuator: Attenuator, model: AttenuatorModel) -> None:
        self.model = model
        self.values = [model.max] * model.channels  # [dB], replaced by the first poll
        self.cursor = 1  # highlighted channel
        self.marked: set[int] = set()  # channels that change together
        self.entry: str | None = None  # value being typed; None when not typing
        self.message = ""  # why the last key press was refused
        self.link_error = ""  # why the device does not answer; empty while online
        self._attenuator = attenuator

    @property
    def online(self) -> bool:
        return not self.link_error

    def poll(self) -> None:
        """Re-read the device, so changes made elsewhere and lost links show up."""
        self._talk(self._attenuator.read_attenuations)

    def handle_key(self, key: int) -> bool:
        """Apply one key press; False means quit."""
        self.message = ""
        if self.entry is not None:
            self._handle_entry_key(key)
        elif key == ord("q"):
            return False
        elif key in (curses.KEY_UP, ord("k")):
            self.cursor = max(self.cursor - 1, 1)
        elif key in (curses.KEY_DOWN, ord("j")):
            self.cursor = min(self.cursor + 1, self.model.channels)
        elif key in _NUDGES:
            sign, size = _NUDGES[key]
            self._nudge_targets(sign * (size or self.model.step))
        elif key == ord(" "):
            self.marked ^= {self.cursor}
        elif key == ord("a"):
            everyone = set(range(1, self.model.channels + 1))
            self.marked = set() if self.marked == everyone else everyone
        elif key == ord("m"):
            self._write(list(range(1, self.model.channels + 1)), self.model.max)
        elif _is_number_key(key):
            self.entry = chr(key)
        return True

    def targets(self) -> list[int]:
        """Channels the next change applies to: the marked ones, else the cursor."""
        return sorted(self.marked) or [self.cursor]

    def _handle_entry_key(self, key: int) -> None:
        assert self.entry is not None
        if key in _KEYS_ENTER:
            self._write_entry(self.entry)
            self.entry = None
        elif key == _KEY_ESCAPE:
            self.entry = None
        elif key in _KEYS_BACKSPACE:
            self.entry = self.entry[:-1] or None
        elif _is_number_key(key):
            self.entry += chr(key)

    def _write_entry(self, text: str) -> None:
        try:
            value = float(text)
        except ValueError:
            self.message = f"{text} is not a number"
            return
        self._write(self.targets(), value)

    def _nudge_targets(self, delta: float) -> None:
        """Move every target by `delta` [dB], each stopping at its own limit."""
        wanted: dict[float, list[int]] = {}
        for channel in self.targets():
            moved = min(max(self.values[channel - 1] + delta, 0.0), self.model.max)
            wanted.setdefault(self.model.snap_down(moved), []).append(channel)
        for value, channels in wanted.items():
            self._write(channels, value)

    def _write(self, channels: list[int], value: float) -> None:
        self._talk(lambda: self._attenuator.set_attenuation(self.model, channels, value))

    def _talk(self, exchange: Callable[[], list[float]]) -> None:
        """Run one device exchange that returns all channels; note how it went."""
        try:
            self.values = exchange()
            self.link_error = ""
        except AttenuatorUnreachable as error:
            self.link_error = str(error)
        except AttenuatorError as error:
            self.message = str(error)


def _is_number_key(key: int) -> bool:
    return 0 <= key < 256 and chr(key) in "0123456789."


def _run_loop(screen: curses.window, panel: AttenuatorPanel, title: str) -> None:
    curses.curs_set(0)
    curses.set_escdelay(25)
    curses.use_default_colors()
    curses.init_pair(1, curses.COLOR_GREEN, -1)
    curses.init_pair(2, curses.COLOR_RED, -1)
    screen.timeout(POLL_PERIOD)

    panel.poll()
    while True:
        _draw(screen, panel, title)
        key = screen.getch()
        if key == -1:
            panel.poll()
        elif not panel.handle_key(key):
            return


def _draw(screen: curses.window, panel: AttenuatorPanel, title: str) -> None:
    """Top to bottom: header, one bar per channel, dial of the cursor channel, footer."""
    screen.erase()
    _, width = screen.getmaxyx()
    bar_width = max(width - _BAR_LEFT - 2, 10)
    dial_row = 4 + len(panel.values)
    _draw_header(screen, panel, title, bar_width)
    _draw_channels(screen, panel, bar_width)
    _draw_dial(screen, panel, dial_row, bar_width)
    _draw_footer(screen, panel, dial_row + 3)
    screen.refresh()


def _draw_header(screen: curses.window, panel: AttenuatorPanel, title: str, bar_width: int) -> None:
    _, width = screen.getmaxyx()
    link = "● online" if panel.online else "○ offline"
    _put(screen, 0, 1, title, curses.A_BOLD)
    _put(screen, 0, width - len(link) - 1, link, curses.color_pair(1 if panel.online else 2))

    top = f"{panel.model.max:g}"
    _put(screen, 2, 3, "CH      dB", curses.A_DIM)
    _put(screen, 2, _BAR_LEFT, "0", curses.A_DIM)
    _put(screen, 2, _BAR_LEFT + bar_width - len(top), top, curses.A_DIM)


def _draw_channels(screen: curses.window, panel: AttenuatorPanel, bar_width: int) -> None:
    for channel, value in enumerate(panel.values, start=1):
        row = 2 + channel
        pointer = "▸" if channel == panel.cursor else " "
        mark = "*" if channel in panel.marked else " "
        style = curses.A_BOLD if channel == panel.cursor else curses.A_NORMAL
        filled = round(min(value / panel.model.max, 1.0) * bar_width)
        _put(screen, row, 1, f"{pointer}{mark}{channel:>2}  {value:6.2f}", style)
        _put(screen, row, _BAR_LEFT, "━" * filled, style)
        _put(screen, row, _BAR_LEFT + filled, "·" * (bar_width - filled), curses.A_DIM)


def _draw_dial(screen: curses.window, panel: AttenuatorPanel, row: int, bar_width: int) -> None:
    value = panel.values[panel.cursor - 1]
    labels, ticks = _make_dial(value, panel.model, bar_width)
    _put(screen, row, 1, f"channel {panel.cursor}", curses.A_DIM)
    _put(screen, row, _BAR_LEFT, labels, curses.A_DIM)
    _put(screen, row + 1, _BAR_LEFT, ticks)
    _put(screen, row + 2, _BAR_LEFT + bar_width // 2, "▲", curses.A_BOLD)


def _draw_footer(screen: curses.window, panel: AttenuatorPanel, row: int) -> None:
    if panel.entry is not None:
        channels = ",".join(str(channel) for channel in panel.targets())
        _put(screen, row, 1, f"channel {channels} → {panel.entry}▏dB", curses.A_BOLD)
    else:
        _put(screen, row, 1, panel.link_error or panel.message, curses.color_pair(2))
    _put(
        screen,
        row + 2,
        1,
        f"↑↓ channel   ←→ ±{panel.model.step:g}   [ ] ±{COARSE_STEP:g}   "
        f"{{ }} ±{JUMP_STEP:g}   digits + Enter exact value",
        curses.A_DIM,
    )
    _put(screen, row + 3, 1, "Space mark   a all   m all to max   q quit", curses.A_DIM)


def _make_dial(value: float, model: AttenuatorModel, width: int) -> tuple[str, str]:
    """Label line and tick line of a ruler with one cell per step, `value` in the middle.

    A single step is too small to move the bar, here it shifts the ruler by one
    cell. Cells past 0 or the maximum stay blank, so the ends of the range show.
    """
    ticks_apart = round(1 / model.step) if model.step < 1 else 5  # [cells] 1 dB when it fits
    labels_apart = max(ticks_apart, 4)  # [cells] room for a number
    middle = round(value / model.step)  # step number under the pointer
    last = round(model.max / model.step)

    labels = [" "] * width
    ticks = [" "] * width
    for cell in range(width):
        number = middle + cell - width // 2
        if not 0 <= number <= last:
            continue
        ticks[cell] = "│" if number % ticks_apart == 0 else "╵"
        text = f"{number * model.step:g}"
        if number % labels_apart == 0 and cell + len(text) <= width:
            labels[cell : cell + len(text)] = text
    return "".join(labels), "".join(ticks)


def _put(screen: curses.window, row: int, column: int, text: str, style: int = 0) -> None:
    """Write `text`, clipped to the window; a too-small terminal draws less."""
    height, width = screen.getmaxyx()
    if not (0 <= row < height and 0 <= column < width - 1):
        return
    try:
        screen.addstr(row, column, text[: width - 1 - column], style)
    except curses.error:
        pass
