"""In-process attenuator: speaks the HTTP protocol, quirks of the real unit included."""

import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeDevice:
    def __init__(self, model: str = "RC8DAT-8G-95", channels: int = 8, max: float = 95.0) -> None:
        self.model = model
        self.max = max
        self.values = [max] * channels
        self.commands: list[str] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._make_handler())
        threading.Thread(target=self._server.serve_forever, args=(0.01,), daemon=True).start()

    @property
    def host(self) -> str:
        return f"127.0.0.1:{self._server.server_port}"

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def answer(self, command: str) -> str:
        self.commands.append(command)
        if command == ":MN?":
            return f"MN={self.model}"
        if command == ":SN?":
            return "SN=12345678901"
        if command == ":FIRMWARE?":
            return "A1"
        many = re.fullmatch(r":CHAN:([\d:]+):SETATT:(.+)", command)
        if many and len(self.values) > 1:
            return self._set([int(n) for n in many[1].split(":")], float(many[2]))
        one = re.fullmatch(r":SETATT=(.+)", command)
        if one:
            return self._set([1], float(one[1]))
        if command.endswith("ATT?"):
            # anything ending in ATT? is read as "all channels", even :MAXATT?
            return " ".join(f"{value:.2f}" for value in self.values)
        return f"-99 Unrecognized Command. MN:{self.model}"

    def _set(self, channels: list[int], value: float) -> str:
        if value < 0:
            return "0"
        for channel in channels:
            if 1 <= channel <= len(self.values):  # other channels: silently skipped
                self.values[channel - 1] = min(value, self.max)
        return "2" if value > self.max else "1"

    def _make_handler(self) -> type[BaseHTTPRequestHandler]:
        device = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                body = (device.answer(self.path[1:]) + "\r\n").encode("ascii")
                self.send_response(200)
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                pass

        return Handler
