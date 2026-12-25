"""USB-serial link to the Teensy.

- send(): writes a command and logs it (direction "tx")
- a background thread reads every line, logs it (direction "rx") to TeensySerial.csv
  with host timestamps, and hands it to an optional callback (for the GUI)
- after a mode command, the parameter dump is collected until block_end_key (del4)
  so it can be parsed into acquisition metadata
"""

from __future__ import annotations

import csv
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

import serial

from .teensy_parser import is_block_complete, parse_teensy_block

CSV_HEADER = ["host_time", "host_monotonic_s", "direction", "line"]


class TeensyError(Exception):
    pass


class TeensyLink:
    def __init__(
        self,
        port: str,
        baud: int = 115200,
        csv_path: str | Path | None = None,
        timezone: str = "America/Los_Angeles",
        line_ending: str = "",
        block_end_key: str = "del4",
        on_line: Optional[Callable[[str, str], None]] = None,
    ):
        self.port = port
        self.baud = baud
        self.csv_path = Path(csv_path) if csv_path else None
        self.tz = ZoneInfo(timezone)
        self.line_ending = line_ending
        self.block_end_key = block_end_key
        self.on_line = on_line  # called as on_line(direction, text) from the reader thread

        self._ser: Optional[serial.Serial] = None
        self._csv_file = None
        self._csv = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

        self._block_lines: list[str] = []
        self._block_done = threading.Event()
        self._collecting = False

        self._wait_text: Optional[str] = None
        self._wait_event = threading.Event()

    # ---------------------------------------------------------------- lifecycle
    def open(self) -> None:
        try:
            # serial_for_url also accepts "loop://" for testing without hardware
            self._ser = serial.serial_for_url(self.port, baudrate=self.baud, timeout=0.1)
        except serial.SerialException as e:
            raise TeensyError(f"Cannot open {self.port}: {e}") from e
        if self.csv_path:
            self.csv_path.parent.mkdir(parents=True, exist_ok=True)
            self._csv_file = open(self.csv_path, "w", newline="", encoding="utf-8")
            self._csv = csv.writer(self._csv_file)
            self._csv.writerow(CSV_HEADER)
            self._csv_file.flush()
        self._stop.clear()
        self._thread = threading.Thread(target=self._reader, name="teensy-reader", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2.0)
        if self._ser:
            self._ser.close()
        with self._lock:
            if self._csv_file:
                self._csv_file.close()
                self._csv_file = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, *exc):
        self.close()

    # ---------------------------------------------------------------- commands
    def send(self, command: str, expect_params: bool = False) -> None:
        if not self._ser:
            raise TeensyError("Serial port is not open")
        if expect_params:
            self._block_lines = []
            self._block_done.clear()
            self._collecting = True
        self._ser.write((command + self.line_ending).encode("ascii"))
        self._ser.flush()
        self._log("tx", command)

    def send_and_wait_for(self, command: str, text: str, timeout: float) -> bool:
        """Send a command and wait until a line containing `text` arrives (e.g. the stop
        acknowledgment). Returns False on timeout instead of raising."""
        self._wait_text = text
        self._wait_event.clear()
        self.send(command)
        ok = self._wait_event.wait(timeout)
        self._wait_text = None
        return ok

    def wait_for_params(self, timeout: float = 5.0) -> dict:
        """Block until the parameter dump after a mode command is complete; return the parsed block."""
        if not self._block_done.wait(timeout):
            self._collecting = False
            raise TeensyError(
                f"Teensy did not finish its parameter dump within {timeout} s "
                f"(got {len(self._block_lines)} lines)"
            )
        return parse_teensy_block(self._block_lines)

    # ---------------------------------------------------------------- internals
    def _log(self, direction: str, text: str) -> None:
        now = datetime.now(self.tz)
        with self._lock:
            if self._csv:
                self._csv.writerow([now.isoformat(), f"{time.monotonic():.6f}", direction, text])
                self._csv_file.flush()  # keep data if the app crashes
        if self.on_line:
            self.on_line(direction, text)

    def _reader(self) -> None:
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = self._ser.read(self._ser.in_waiting or 1)
            except serial.SerialException as e:
                self._log("error", f"serial read failed: {e}")
                break
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                text = raw.decode("utf-8", errors="replace").rstrip("\r")
                self._log("rx", text)
                if self._wait_text and self._wait_text in text:
                    self._wait_event.set()
                if self._collecting:
                    self._block_lines.append(text)
                    params = parse_teensy_block(self._block_lines)["params"]
                    if is_block_complete(params, self.block_end_key):
                        self._collecting = False
                        self._block_done.set()
