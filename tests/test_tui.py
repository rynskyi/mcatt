import curses
import unittest

from fake_device import FakeDevice

from mcatt.device import Attenuator
from mcatt.models import AttenuatorModel
from mcatt.tui import AttenuatorPanel, _make_dial

ENTER = 10
ESCAPE = 27


class PanelTest(unittest.TestCase):
    def setUp(self) -> None:
        self.device = FakeDevice()
        self.addCleanup(self.device.close)
        model = AttenuatorModel("RC8DAT-8G-95", channels=8, max=95.0, step=0.25)
        self.panel = AttenuatorPanel(Attenuator(self.device.host), model)
        self.panel.poll()

    def press(self, *keys: int | str) -> None:
        for key in keys:
            self.panel.handle_key(ord(key) if isinstance(key, str) else key)

    def test_arrows_move_the_cursor_channel_by_one_step(self) -> None:
        self.press(curses.KEY_DOWN, curses.KEY_LEFT, curses.KEY_LEFT, curses.KEY_RIGHT)
        self.assertEqual(self.device.values[1], 94.75)
        self.assertEqual(self.panel.values[1], 94.75)

    def test_brackets_move_by_one_and_ten(self) -> None:
        self.press("{", "{", "[", "]", "]")
        self.assertEqual(self.device.values[0], 76.0)

    def test_nudge_stops_at_the_limits(self) -> None:
        self.press("}")
        self.assertEqual(self.device.values[0], 95.0)
        self.device.values[0] = 3.0
        self.panel.poll()
        self.press("{")
        self.assertEqual(self.device.values[0], 0.0)

    def test_nudge_brings_an_off_grid_value_back_onto_the_grid(self) -> None:
        self.device.values[0] = 30.1
        self.panel.poll()
        self.press(curses.KEY_RIGHT)
        self.assertEqual(self.device.values[0], 30.25)

    def test_marked_channels_move_together_each_from_its_own_value(self) -> None:
        self.device.values[2] = 50.0
        self.panel.poll()
        self.press(" ", curses.KEY_DOWN, curses.KEY_DOWN, " ", "[")
        self.assertEqual(self.device.values[:3], [94.0, 95.0, 49.0])

    def test_a_marks_all_then_none(self) -> None:
        self.press("a")
        self.assertEqual(self.panel.targets(), list(range(1, 9)))
        self.press("a")
        self.assertEqual(self.panel.targets(), [1])

    def test_typed_value_applies_on_enter(self) -> None:
        self.press("3", "0", ".", "5")
        self.assertEqual(self.device.values[0], 95.0)
        self.press(ENTER)
        self.assertEqual(self.device.values[0], 30.5)
        self.assertIsNone(self.panel.entry)

    def test_escape_drops_the_typed_value(self) -> None:
        self.press("3", "0", ESCAPE)
        self.assertIsNone(self.panel.entry)
        self.assertEqual(self.device.values[0], 95.0)

    def test_typed_value_off_the_grid_is_refused_with_a_message(self) -> None:
        self.press("1", "2", ".", "1", ENTER)
        self.assertEqual(self.device.values[0], 95.0)
        self.assertIn("off the 0.25 dB grid", self.panel.message)
        self.panel.poll()
        self.assertIn("off the 0.25 dB grid", self.panel.message)
        self.press(curses.KEY_DOWN)
        self.assertEqual(self.panel.message, "")

    def test_m_sets_every_channel_to_the_maximum(self) -> None:
        self.device.values[:] = [10.0] * 8
        self.press("m")
        self.assertEqual(self.device.values, [95.0] * 8)

    def test_q_quits_only_outside_typing(self) -> None:
        self.press("3")
        self.assertTrue(self.panel.handle_key(ord("q")))
        self.press(ESCAPE)
        self.assertFalse(self.panel.handle_key(ord("q")))

    def test_lost_device_shows_offline(self) -> None:
        self.assertTrue(self.panel.online)
        lost = AttenuatorPanel(Attenuator("127.0.0.1:1"), self.panel.model)
        lost.poll()
        self.assertFalse(lost.online)
        self.assertIn("no answer from 127.0.0.1:1", lost.link_error)


class DrawingTest(unittest.TestCase):
    model = AttenuatorModel("RC8DAT-8G-95", channels=8, max=95.0, step=0.25)

    def test_dial_shifts_one_cell_per_step(self) -> None:
        _, before = _make_dial(41.75, self.model, 21)
        _, after = _make_dial(42.0, self.model, 21)
        self.assertEqual(after[:-1], before[1:])
        self.assertEqual(after[8:13], "╵╵│╵╵")

    def test_dial_labels_whole_decibels_above_their_ticks(self) -> None:
        labels, ticks = _make_dial(41.75, self.model, 21)
        self.assertEqual(ticks.index("│"), labels.index("40"))
        self.assertEqual(labels.split(), ["40", "41", "42", "43", "44"])

    def test_dial_is_blank_past_the_ends_of_the_range(self) -> None:
        labels, ticks = _make_dial(0.0, self.model, 21)
        self.assertEqual((ticks[:10], ticks[10], labels[10]), (" " * 10, "│", "0"))
        _, ticks = _make_dial(95.0, self.model, 21)
        self.assertEqual((ticks[10], ticks[11:]), ("│", " " * 10))


if __name__ == "__main__":
    unittest.main()
