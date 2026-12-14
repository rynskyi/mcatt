"""Command line: bare `mcatt` opens the panel, subcommands serve scripts."""

import argparse
import os
import sys

from .device import SET_CLAMPED, Attenuator
from .errors import AttenuatorError
from .models import AttenuatorModel, find_model
from .tui import run_tui

_CHANNELS_HELP = "3, 1-4, 1,3,5 or all"


def main(argv: list[str] | None = None) -> int:
    args = _make_parser().parse_args(argv)
    try:
        _check_limit_flags(args)
        attenuator = Attenuator(_find_host(args))
        _COMMANDS[args.command](attenuator, args)
    except AttenuatorError as error:
        print(f"mcatt: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


def _make_parser() -> argparse.ArgumentParser:
    # SUPPRESS keeps a flag given before the command from being reset by the
    # command's own copy of it.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "-H",
        "--host",
        default=argparse.SUPPRESS,
        help="device address; MCATT_HOST is used when omitted",
    )
    common.add_argument(
        "--max",
        type=float,
        default=argparse.SUPPRESS,
        metavar="DB",
        help="maximum attenuation, for a model missing from models.toml",
    )
    common.add_argument(
        "--step",
        type=float,
        default=argparse.SUPPRESS,
        metavar="DB",
        help="attenuation step, goes together with --max",
    )

    parser = argparse.ArgumentParser(
        prog="mcatt",
        parents=[common],
        description="Control a Mini-Circuits programmable attenuator. "
        "Without a command, opens the interactive panel.",
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("info", parents=[common], help="identity and limits")
    get = commands.add_parser("get", parents=[common], help="print attenuation")
    get.add_argument("channels", nargs="?", default="all", help=_CHANNELS_HELP)
    set_ = commands.add_parser("set", parents=[common], help="set attenuation")
    set_.add_argument("channels", help=_CHANNELS_HELP)
    set_.add_argument("value", type=float, help="attenuation in dB")
    commands.add_parser("probe", parents=[common], help="draft a models.toml entry for this device")
    return parser


def _run_panel(attenuator: Attenuator, args: argparse.Namespace) -> None:
    model = _resolve_model(attenuator, args)
    serial = attenuator.read_serial()
    run_tui(attenuator, model, f"mcatt · {model.name} · SN {serial} · {attenuator.host}")


def _run_info(attenuator: Attenuator, args: argparse.Namespace) -> None:
    name = attenuator.read_model()
    known = find_model(name)
    rows = {
        "model": name,
        "serial": attenuator.read_serial(),
        "firmware": attenuator.read_firmware(),
        "host": attenuator.host,
        "channels": str(len(attenuator.read_attenuations())),
        "max": f"{known.max:g} dB" if known else "unknown, not in models.toml",
        "step": f"{known.step:g} dB" if known else "unknown, not in models.toml",
    }
    for label, text in rows.items():
        print(f"{label:<9} {text}")


def _run_get(attenuator: Attenuator, args: argparse.Namespace) -> None:
    values = attenuator.read_attenuations()
    _print_channels(_parse_channels(args.channels, len(values)), values)


def _run_set(attenuator: Attenuator, args: argparse.Namespace) -> None:
    model = _resolve_model(attenuator, args)
    channels = _parse_channels(args.channels, model.channels)
    values = attenuator.set_attenuation(model, channels, args.value)
    _print_channels(channels, values)


def _run_probe(attenuator: Attenuator, args: argparse.Namespace) -> None:
    """Draft a models.toml entry.

    The maximum is found by asking channel 1 for too much: the device clamps
    to its maximum and says so. The channel is put back afterwards.
    """
    name = attenuator.read_model()
    before = attenuator.read_attenuations()
    single_channel = len(before) == 1
    try:
        status = attenuator.send_attenuation([1], 9999, single_channel)
        clamped = attenuator.read_attenuations()[0]
    finally:
        attenuator.send_attenuation([1], before[0], single_channel)

    maximum = f"{clamped:.2f}" if status == SET_CLAMPED else "?"
    print(f'["{name}"]')
    print(f"channels = {len(before)}")
    print(f"max = {maximum}  # [dB]")
    print("step = ?  # [dB] from the datasheet")


_COMMANDS = {
    None: _run_panel,
    "info": _run_info,
    "get": _run_get,
    "set": _run_set,
    "probe": _run_probe,
}


def _find_host(args: argparse.Namespace) -> str:
    host = getattr(args, "host", None) or os.environ.get("MCATT_HOST")
    if not host:
        raise AttenuatorError("no device address: pass -H <ip> or set MCATT_HOST")
    return host


def _check_limit_flags(args: argparse.Namespace) -> None:
    if hasattr(args, "max") != hasattr(args, "step"):
        raise AttenuatorError("--max and --step go together")
    if hasattr(args, "max") and (args.max <= 0 or args.step <= 0):
        raise AttenuatorError("--max and --step must be positive")


def _resolve_model(attenuator: Attenuator, args: argparse.Namespace) -> AttenuatorModel:
    """Limits for writing: --max/--step when given, models.toml otherwise."""
    name = attenuator.read_model()
    channels = len(attenuator.read_attenuations())
    if hasattr(args, "max"):
        return AttenuatorModel(name, channels, args.max, args.step)
    model = find_model(name)
    if model is None:
        raise AttenuatorError(
            f"model {name} is not in models.toml. Run `mcatt probe` to draft its "
            "entry and open a pull request, or pass --max and --step to use it now."
        )
    if model.channels != channels:
        raise AttenuatorError(
            f"models.toml gives {name} {model.channels} channels, the device reports {channels}"
        )
    return model


def _parse_channels(spec: str, count: int) -> list[int]:
    """Turn `3`, `1-4`, `1,3,5` or `all` into channel numbers."""
    if spec == "all":
        return list(range(1, count + 1))
    channels: set[int] = set()
    try:
        for part in spec.split(","):
            first, _, last = part.partition("-")
            channels.update(range(int(first), int(last or first) + 1))
    except ValueError:
        raise AttenuatorError(f"cannot read channels {spec!r}: use {_CHANNELS_HELP}") from None
    if not channels or min(channels) < 1 or max(channels) > count:
        raise AttenuatorError(f"no such channels: {spec} (the device has 1–{count})")
    return sorted(channels)


def _print_channels(channels: list[int], values: list[float]) -> None:
    """One channel prints as a bare number, several as `channel  value` lines."""
    if len(channels) == 1:
        print(f"{values[channels[0] - 1]:.2f}")
        return
    for channel in channels:
        print(f"{channel}  {values[channel - 1]:.2f}")
