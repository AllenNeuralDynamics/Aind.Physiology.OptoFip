"""Start and stop the Bonsai workflow as a child process.

start(): Bonsai.exe <workflow> --start --no-editor -p:Name=Value ...
stop():  send OSC /stop. The workflow then ends every top-level group with TakeUntil
         (closing CSV/video files) and Bonsai exits by itself. Only if it is still running
         after wait_s is the process terminated; `graceful` tells which happened.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Optional

from pythonosc.udp_client import SimpleUDPClient


class BonsaiError(Exception):
    pass


class BonsaiController:
    def __init__(
        self,
        executable: str | Path,
        workflow: str | Path,
        osc_port: Optional[int] = None,
        osc_host: str = "127.0.0.1",
        no_editor: bool = True,
        log_path: str | Path | None = None,
    ):
        self.executable = Path(executable)
        self.workflow = Path(workflow)
        self.osc_port = osc_port
        self.osc_host = osc_host
        self.no_editor = no_editor
        self.log_path = Path(log_path) if log_path else None
        self._proc: Optional[subprocess.Popen] = None
        self._log_file = None
        self.graceful: Optional[bool] = None  # result of the last stop()

    def build_command(self, properties: dict[str, object] | None = None) -> list[str]:
        cmd = [str(self.executable), str(self.workflow), "--start"]
        if self.no_editor:
            cmd.append("--no-editor")
        for name, value in (properties or {}).items():
            cmd.append(f"-p:{name}={value}")
        return cmd

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def start(self, properties: dict[str, object] | None = None) -> None:
        if self.running:
            raise BonsaiError("Bonsai is already running")
        if not self.executable.exists():
            raise BonsaiError(f"Bonsai not found: {self.executable} (run deploy.cmd)")
        if not self.workflow.exists():
            raise BonsaiError(f"Workflow not found: {self.workflow}")
        out = subprocess.DEVNULL
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_file = open(self.log_path, "w", encoding="utf-8")
            out = self._log_file
        self._proc = subprocess.Popen(
            self.build_command(properties),
            cwd=self.workflow.parent,
            stdout=out,
            stderr=subprocess.STDOUT,
        )

    def send_osc(self, address: str, value: object = 1) -> None:
        if self.osc_port is None:
            return
        SimpleUDPClient(self.osc_host, self.osc_port).send_message(address, value)

    def stop(self, wait_s: float = 2.0, kill_timeout_s: float = 5.0) -> Optional[int]:
        """Graceful stop if possible; returns the exit code (None if it was not running)."""
        if self._proc is None:
            return None
        self.graceful = not self.running  # already gone: nothing to stop
        if self.running:
            self.send_osc("/stop", 1)
            try:
                self._proc.wait(timeout=wait_s)  # workflow closes its files and exits
                self.graceful = True
            except subprocess.TimeoutExpired:
                self.graceful = False
                self._proc.terminate()
                try:
                    self._proc.wait(timeout=kill_timeout_s)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait()
        code = self._proc.returncode
        self._proc = None
        if self._log_file:
            self._log_file.close()
            self._log_file = None
        return code
