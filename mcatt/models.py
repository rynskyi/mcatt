"""Model database: the limits a device cannot report itself."""

import math
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .errors import AttenuatorError

_MODELS_FILE = Path(__file__).with_name("models.toml")


@dataclass(frozen=True)
class AttenuatorModel:
    name: str
    channels: int
    max: float  # [dB]
    step: float  # [dB]

    def check_channels(self, channels: list[int]) -> None:
        """Raise unless every channel number exists on this model."""
        missing = [channel for channel in channels if not 1 <= channel <= self.channels]
        if missing:
            raise AttenuatorError(
                f"{self.name} has channels 1–{self.channels}, not {_join(missing)}"
            )

    def check_value(self, value: float) -> None:
        """Raise unless `value` is inside the range and on the step grid."""
        if not 0 <= value <= self.max:
            raise AttenuatorError(f"{value:g} dB is outside 0–{self.max:g} dB of {self.name}")
        below = self.snap_down(value)
        if abs(value - below) > 1e-6:
            raise AttenuatorError(
                f"{value:g} dB is off the {self.step:g} dB grid of {self.name}; "
                f"nearest are {below:.2f} and {below + self.step:.2f}"
            )

    def snap_down(self, value: float) -> float:
        """The grid point at or just below `value`."""
        return math.floor(value / self.step + 1e-9) * self.step


def find_model(name: str) -> AttenuatorModel | None:
    """Look `name` up in models.toml; None when the model is not listed."""
    with _MODELS_FILE.open("rb") as file:
        entries = tomllib.load(file)
    if name not in entries:
        return None
    return AttenuatorModel(name=name, **entries[name])


def _join(channels: list[int]) -> str:
    return ",".join(str(channel) for channel in channels)
