import contextlib
import io
import os
import tomllib
import unittest
from unittest import mock

from fake_device import FakeDevice

from mcatt.cli import main


class CliTest(unittest.TestCase):
    def setUp(self) -> None:
        self.device = FakeDevice()
        self.addCleanup(self.device.close)

    def run_mcatt(self, *args: str, device: FakeDevice | None = None) -> tuple[int, str, str]:
        """Run the CLI against the fake; return (exit code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        host = (device or self.device).host
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["-H", host, *args])
        return code, out.getvalue(), err.getvalue()

    def test_get_prints_every_channel(self) -> None:
        self.device.values[2] = 30.25
        code, out, _ = self.run_mcatt("get")
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[2], "3  30.25")
        self.assertEqual(len(out.splitlines()), 8)

    def test_get_one_channel_prints_bare_number(self) -> None:
        self.device.values[2] = 30.25
        self.assertEqual(self.run_mcatt("get", "3")[1], "30.25\n")

    def test_set_range_in_one_command(self) -> None:
        code, out, _ = self.run_mcatt("set", "1-3,8", "12.5")
        self.assertEqual(code, 0)
        self.assertEqual(self.device.values, [12.5, 12.5, 12.5, 95, 95, 95, 95, 12.5])
        self.assertEqual(out.splitlines(), ["1  12.50", "2  12.50", "3  12.50", "8  12.50"])
        self.assertIn(":CHAN:1:2:3:8:SETATT:12.5", self.device.commands)

    def test_set_all(self) -> None:
        self.assertEqual(self.run_mcatt("set", "all", "0")[0], 0)
        self.assertEqual(self.device.values, [0.0] * 8)

    def test_set_refuses_value_off_the_grid(self) -> None:
        code, _, err = self.run_mcatt("set", "1", "30.1")
        self.assertEqual(code, 1)
        self.assertIn("nearest are 30.00 and 30.25", err)
        self.assertEqual(self.device.values[0], 95.0)

    def test_set_refuses_value_out_of_range(self) -> None:
        for value in ("95.25", "-1"):
            code, _, err = self.run_mcatt("set", "1", value)
            self.assertEqual(code, 1)
            self.assertIn("outside 0–95 dB", err)
        self.assertEqual(self.device.values[0], 95.0)

    def test_set_refuses_missing_channel(self) -> None:
        for channels in ("9", "0", "7-9", "x"):
            self.assertEqual(self.run_mcatt("set", channels, "30")[0], 1)
        self.assertEqual(self.device.values, [95.0] * 8)

    def test_unknown_model_reads_but_does_not_write(self) -> None:
        device = FakeDevice(model="RC4DAT-0G-00", channels=4, max=60.0)
        self.addCleanup(device.close)
        self.assertEqual(self.run_mcatt("get", "1", device=device)[1], "60.00\n")
        code, _, err = self.run_mcatt("set", "1", "30", device=device)
        self.assertEqual(code, 1)
        self.assertIn("mcatt probe", err)
        self.assertEqual(device.values[0], 60.0)

    def test_unknown_model_writes_with_explicit_limits(self) -> None:
        device = FakeDevice(model="RC4DAT-0G-00", channels=4, max=60.0)
        self.addCleanup(device.close)
        code, _, _ = self.run_mcatt(
            "set", "4", "30.5", "--max", "60", "--step", "0.5", device=device
        )
        self.assertEqual(code, 0)
        self.assertEqual(device.values[3], 30.5)
        self.assertEqual(self.run_mcatt("set", "4", "30", "--max", "60", device=device)[0], 1)

    def test_single_channel_model_uses_its_own_syntax(self) -> None:
        device = FakeDevice(model="RCDAT-0000-00", channels=1, max=90.0)
        self.addCleanup(device.close)
        code, out, _ = self.run_mcatt(
            "--max", "90", "--step", "0.25", "set", "1", "10.25", device=device
        )
        self.assertEqual((code, out), (0, "10.25\n"))
        self.assertIn(":SETATT=10.25", device.commands)

    def test_channel_count_must_match_the_database(self) -> None:
        device = FakeDevice(channels=4)
        self.addCleanup(device.close)
        code, _, err = self.run_mcatt("set", "1", "30", device=device)
        self.assertEqual(code, 1)
        self.assertIn("the device reports 4", err)

    def test_probe_drafts_an_entry_and_restores_the_channel(self) -> None:
        self.device.values[0] = 12.0
        code, out, _ = self.run_mcatt("probe")
        self.assertEqual(code, 0)
        entry = tomllib.loads(out.replace("step = ?", "step = 0.25"))
        self.assertEqual(entry, {"RC8DAT-8G-95": {"channels": 8, "max": 95.0, "step": 0.25}})
        self.assertEqual(self.device.values[0], 12.0)

    def test_info_lists_identity_and_limits(self) -> None:
        code, out, _ = self.run_mcatt("info")
        self.assertEqual(code, 0)
        self.assertIn("model     RC8DAT-8G-95", out)
        self.assertIn("step      0.25 dB", out)

    def test_host_comes_from_the_environment(self) -> None:
        out = io.StringIO()
        environment = mock.patch.dict(os.environ, {"MCATT_HOST": self.device.host})
        with environment, contextlib.redirect_stdout(out):
            self.assertEqual(main(["get", "1"]), 0)
        self.assertEqual(out.getvalue(), "95.00\n")

    def test_no_host_is_an_error(self) -> None:
        err = io.StringIO()
        with mock.patch.dict(os.environ, clear=True), contextlib.redirect_stderr(err):
            self.assertEqual(main(["get"]), 1)
        self.assertIn("MCATT_HOST", err.getvalue())

    def test_unreachable_device_is_an_error(self) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(main(["-H", "127.0.0.1:1", "get"]), 1)
        self.assertIn("no answer from 127.0.0.1:1", err.getvalue())


if __name__ == "__main__":
    unittest.main()
