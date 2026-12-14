"""HTTP client for Mini-Circuits programmable attenuators (SCPI text over GET)."""

import http.client

from .errors import AttenuatorError, AttenuatorUnreachable
from .models import AttenuatorModel

SET_DONE = 1  # status of a set command; 0 = refused, 2 = clamped to the maximum
SET_CLAMPED = 2


class Attenuator:
    """One attenuator on the network. Channels are numbered from 1."""

    def __init__(self, host: str, timeout: float = 1.0) -> None:
        self.host = host
        self._timeout = timeout  # [s]

    def query(self, command: str) -> str:
        """Send one command and return the reply text."""
        try:
            connection = http.client.HTTPConnection(self.host, timeout=self._timeout)
            try:
                connection.request("GET", "/" + command)
                reply = connection.getresponse().read().decode("ascii", "replace")
            finally:
                connection.close()
        except (OSError, http.client.HTTPException) as error:
            raise AttenuatorUnreachable(f"no answer from {self.host}: {error}") from error
        reply = reply.strip()
        if reply.startswith("-99"):
            raise AttenuatorError(f"{self.host} does not know the command {command}")
        return reply

    def read_model(self) -> str:
        return self._read_field(":MN?", "MN=")

    def read_serial(self) -> str:
        return self._read_field(":SN?", "SN=")

    def read_firmware(self) -> str:
        return self.query(":FIRMWARE?")

    def read_attenuations(self) -> list[float]:
        """Attenuation of every channel [dB]; index 0 is channel 1."""
        reply = self.query(":ATT?")
        try:
            values = [float(word) for word in reply.split()]
        except ValueError:
            values = []
        if not values:
            raise AttenuatorError(f"unexpected reply to :ATT? from {self.host}: {reply!r}")
        return values

    def send_attenuation(self, channels: list[int], value: float, single_channel: bool) -> int:
        """Send a raw set command and return the device status, nothing checked.

        Single-channel models take `:SETATT=`, multi-channel ones `:CHAN:…:SETATT:`.
        """
        if single_channel:
            command = f":SETATT={value:g}"
        else:
            numbers = ":".join(str(channel) for channel in channels)
            command = f":CHAN:{numbers}:SETATT:{value:g}"
        reply = self.query(command)
        try:
            return int(reply)
        except ValueError:
            raise AttenuatorError(
                f"unexpected reply to {command} from {self.host}: {reply!r}"
            ) from None

    def set_attenuation(
        self, model: AttenuatorModel, channels: list[int], value: float
    ) -> list[float]:
        """Set `channels` to `value` [dB] and return all channels read back.

        The read-back is the proof: the device answers "done" even to a channel
        it does not have.
        """
        model.check_channels(channels)
        model.check_value(value)
        status = self.send_attenuation(channels, value, model.channels == 1)
        values = self.read_attenuations()
        if status != SET_DONE or any(
            abs(values[channel - 1] - value) > 0.005 for channel in channels
        ):
            raise AttenuatorError(f"{self.host} did not apply {value:g} dB (status {status})")
        return values

    def _read_field(self, command: str, prefix: str) -> str:
        reply = self.query(command)
        if not reply.startswith(prefix):
            raise AttenuatorError(f"unexpected reply to {command} from {self.host}: {reply!r}")
        return reply.removeprefix(prefix)
