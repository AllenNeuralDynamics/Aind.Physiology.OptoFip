"""One acquisition session: Start -> running -> Stop -> finalize.

No Qt here, so it can be tested on its own; the GUI runs start()/stop() in a worker
thread and listens to the callbacks.

Start
  1. validate the form, check the ROI file and Bonsai
  2. create <data_root>/<subject>_<YYYY-MM-DD_hh-mm-ss>/ and write session_info.json
  3. copy the rig's instrument.json into it
  4. open the Teensy (log -> behavior/TeensySerial.csv)
  5. launch Bonsai with RootPath / FipCameraSerial / RoiFile
  6. wait start_wait_s, then send the mode command and read the parameter dump
  7. refuse to run if the firmware version differs from config.yaml
Auto stop (FW >= 1.3.0)
  when the Teensy prints "Protocol completed", auto_stop_at is set to now + auto_stop_delay_s;
  the GUI calls stop("protocol_complete") once it is due, so behavior video and FIP end too
Stop
  1. send "s" and wait for "Experiment Manually Stopped" (the sketch only reads it between trials)
  2. close the Teensy, stop Bonsai (OSC /stop, then terminate)
Finalize (after the GUI asked for the post-session weight)
  write acquisition.json (or acquisition_error.txt if validation fails)
"""

from __future__ import annotations

import json
import threading
import time
import traceback
from dataclasses import asdict
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

from .bonsai_controller import BonsaiController
from .config import AppConfig, ModeSettings, mode_by_name
from .metadata import SessionRecord, build_acquisition, write_acquisition
from .rig import ActiveRig
from .session_paths import create_session_folder, validate_subject_id
from .teensy_controller import TeensyLink
from .teensy_parser import expected_duration_s


class State(str, Enum):
    IDLE = "idle"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"  # waiting for finalize()


class SessionError(Exception):
    pass


class SessionRunner:
    def __init__(
        self,
        cfg: AppConfig,
        rig: ActiveRig,
        on_status: Callable[[str], None] = lambda s: None,
        on_teensy_line: Callable[[str, str], None] = lambda d, t: None,
    ):
        self.cfg = cfg
        self.rig = rig
        self.on_status = on_status
        self.on_teensy_line = on_teensy_line
        self.tz = ZoneInfo(cfg.timezone)
        self.state = State.IDLE
        self.record: Optional[SessionRecord] = None
        self.mode: Optional[ModeSettings] = None
        self.teensy: Optional[TeensyLink] = None
        self.bonsai: Optional[BonsaiController] = None
        self.session_dir: Optional[Path] = None
        self.expected_end: Optional[datetime] = None
        self.auto_stop_at: Optional[datetime] = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    def _now(self) -> datetime:
        # Fixed UTC offset (e.g. -08:00) rather than a ZoneInfo: aind-data-schema's
        # write_standard_file recurses into ZoneInfo objects and never returns.
        now = datetime.now(self.tz)
        return now.replace(tzinfo=timezone(now.utcoffset()))

    def _status(self, msg: str) -> None:
        self.on_status(msg)

    def _save_info(self) -> None:
        if self.session_dir and self.record:
            info = asdict(self.record)
            (self.session_dir / "session_info.json").write_text(
                json.dumps(info, indent=2, default=str), encoding="utf-8"
            )

    def _on_teensy_line(self, direction: str, text: str) -> None:
        t = self.cfg.teensy
        if (
            direction == "rx"
            and t.complete_text
            and t.complete_text in text
            and self.record is not None
            and self.record.protocol_completed is None
        ):
            now = self._now()
            self.record.protocol_completed = now
            if t.auto_stop_delay_s is not None and t.auto_stop_delay_s >= 0:
                self.auto_stop_at = datetime.fromtimestamp(now.timestamp() + t.auto_stop_delay_s, now.tzinfo)
                self._status(f"Protocol completed. Stopping everything in {t.auto_stop_delay_s:g} s")
            else:
                self._status("Protocol completed. Press Stop to end the session")
        self.on_teensy_line(direction, text)

    @property
    def auto_stop_due(self) -> bool:
        return (
            self.state == State.RUNNING
            and self.auto_stop_at is not None
            and self._now() >= self.auto_stop_at
        )

    @property
    def bonsai_alive(self) -> bool:
        return bool(self.bonsai and self.bonsai.running)

    # ------------------------------------------------------------------ start
    def validate(self, rec: SessionRecord) -> ModeSettings:
        validate_subject_id(rec.subject_id)
        mode = mode_by_name(self.cfg, rec.mode_name)
        rec.teensy_command = mode.build_command(rec.pulse_width_us, rec.trials, rec.stim_duration_s)  # raises on bad values
        if not rec.experimenter.strip():
            raise SessionError("Experimenter is empty")
        if mode.opto and rec.laser_power_mw is None:
            raise SessionError("Laser power (mW) is required for opto modes")
        if rec.weight_prior_g is None:
            raise SessionError("Weight before the session is required")
        if not any(rec.roi_to_fiber.values()):
            raise SessionError("Assign at least one fiber to a ROI")
        fibers = [f for f in rec.roi_to_fiber.values() if f]
        if len(fibers) != len(set(fibers)):
            raise SessionError("The same fiber is assigned to more than one ROI")
        self.rig.check_roi_file()
        if not self.cfg.bonsai.executable.exists():
            raise SessionError(f"Bonsai not found: {self.cfg.bonsai.executable}")
        return mode

    def start(self, rec: SessionRecord) -> None:
        with self._lock:
            if self.state != State.IDLE:
                raise SessionError(f"Cannot start while {self.state.value}")
            self.state = State.STARTING
        try:
            self.mode = self.validate(rec)
            self.record = rec
            rec.rig_name = self.rig.name
            rec.session_start = self._now()
            self.session_dir = create_session_folder(self.cfg.data_root, rec.subject_id, rec.session_start)
            rec.session_dir = str(self.session_dir)
            self._save_info()
            self.rig.instrument.copy_to(self.session_dir)
            self._status(f"Session folder {self.session_dir}")

            t = self.cfg.teensy
            self.teensy = TeensyLink(
                self.rig.teensy_port(),
                self.rig.settings.teensy_baud,
                csv_path=self.session_dir / "behavior" / "TeensySerial.csv",
                timezone=self.cfg.timezone,
                line_ending=t.line_ending,
                block_end_key=t.block_end_key,
                on_line=self._on_teensy_line,
            )
            self.teensy.open()

            self.bonsai = BonsaiController(
                self.cfg.bonsai.executable,
                self.cfg.bonsai.workflow,
                osc_port=self.rig.settings.osc_port,
                log_path=self.session_dir / "behavior" / "bonsai_log.txt",
            )
            self._status("Starting Bonsai")
            self.bonsai.start(self.rig.bonsai_properties(self.cfg, self.session_dir))
            deadline = time.monotonic() + self.cfg.bonsai.start_wait_s
            while time.monotonic() < deadline:
                if not self.bonsai.running:
                    raise SessionError("Bonsai exited during start-up (see behavior/bonsai_log.txt)")
                time.sleep(0.1)

            self._status(f"Sending '{rec.teensy_command}' to the Teensy")
            rec.stim_start = self._now()
            self.teensy.send(rec.teensy_command, expect_params=True)
            block = self.teensy.wait_for_params(timeout=5.0)
            rec.teensy_params = block["params"]
            rec.teensy_received = block["received"]
            rec.firmware_version = block["firmware_version"]
            if rec.firmware_version != t.firmware_version:
                raise SessionError(
                    f"Teensy firmware is {rec.firmware_version or 'unknown (pre-1.1.0)'}, "
                    f"config.yaml expects {t.firmware_version}. Flash the sketch in src/teensy."
                )
            self._save_info()
            duration = expected_duration_s(rec.teensy_params, self.mode) if self.mode.opto else None
            if duration:
                self.expected_end = datetime.fromtimestamp(rec.stim_start.timestamp() + duration, self.tz)
            self.state = State.RUNNING
            self._status("Running")
        except Exception as e:
            self._status(f"Start failed: {e}")
            if self.record:
                self.record.warnings.append(f"start failed: {e}")
            self._abort()
            raise

    # ------------------------------------------------------------------ stop
    def stop(self, stopped_by: str = "user") -> None:
        with self._lock:
            if self.state != State.RUNNING:
                raise SessionError(f"Cannot stop while {self.state.value}")
            self.state = State.STOPPING
        rec = self.record
        rec.stopped_by = stopped_by
        t = self.cfg.teensy
        self._status(
            "Stopping the Teensy…" if rec.protocol_completed else "Waiting for the Teensy to finish the current trial…"
        )
        acked = self.teensy.send_and_wait_for(t.stop_command, t.stop_ack, timeout=t.stop_timeout_s)
        if not acked:
            rec.warnings.append(f"Teensy did not confirm the stop within {t.stop_timeout_s} s")
        rec.session_end = self._now()
        self._shutdown_devices()
        self.state = State.STOPPED
        self._save_info()
        self._status("Stopped. Enter the weight after the session to save the metadata.")

    def finalize(self, weight_post_g: Optional[float], extra_notes: str = "") -> Path:
        """Write acquisition.json. Returns its path (or the error file's)."""
        if self.state != State.STOPPED:
            raise SessionError(f"Cannot finalize while {self.state.value}")
        rec = self.record
        rec.weight_post_g = weight_post_g
        if extra_notes.strip():
            rec.notes = (rec.notes + "\n" if rec.notes else "") + extra_notes.strip()
        self._save_info()
        try:
            acq = build_acquisition(self.cfg, self.rig, self.mode, rec)
            path = write_acquisition(acq, self.session_dir)
            self._status(f"Saved {path.name}")
        except Exception:
            path = self.session_dir / "acquisition_error.txt"
            path.write_text(traceback.format_exc(), encoding="utf-8")
            self._status("Metadata validation failed: see acquisition_error.txt (session_info.json is complete)")
        self.state = State.IDLE
        return path

    # ------------------------------------------------------------------ cleanup
    def _shutdown_devices(self) -> None:
        if self.teensy:
            try:
                self.teensy.close()
            finally:
                self.teensy = None
        if self.bonsai:
            self._status("Stopping Bonsai (closing video and CSV files)…")
            try:
                code = self.bonsai.stop(wait_s=self.cfg.bonsai.stop_wait_s)
                if self.record and self.bonsai.graceful is False:
                    self.record.warnings.append(
                        f"Bonsai did not exit within {self.cfg.bonsai.stop_wait_s} s after /stop and was "
                        "terminated; the last frames/rows of the files may be missing"
                    )
                elif self.record and code not in (0, None):
                    self.record.warnings.append(f"Bonsai exited with code {code} (see behavior/bonsai_log.txt)")
            finally:
                self.bonsai = None

    def _abort(self) -> None:
        """Used when start fails: stop the Teensy if it started, close everything."""
        try:
            if self.teensy and self.record and self.record.stim_start:
                self.teensy.send(self.cfg.teensy.stop_command)
        except Exception:
            pass
        self._shutdown_devices()
        if self.record and self.session_dir:
            self.record.session_end = self._now()
            self.record.stopped_by = "error"
            self._save_info()
        self.state = State.IDLE

    def emergency_shutdown(self) -> None:
        """Window closed while running: stop without waiting for the trial to end."""
        if self.state in (State.RUNNING, State.STARTING, State.STOPPING):
            if self.record:
                self.record.warnings.append("GUI closed during the session")
            self._abort()
