"""Load and validate config.yaml."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator


class BonsaiSettings(BaseModel):
    executable: Path
    workflow: Path
    root_path_property: str = "RootPath"  # externalized property = session folder
    camera_serial_property: str = "FipCameraSerial"  # FIP CMOS serial, from instrument.json
    roi_file_property: str = "RoiFile"  # ROI CSV that Bonsai reads at start and rewrites on edit
    start_wait_s: float = 5.0
    stop_wait_s: float = 2.0


class TeensySettings(BaseModel):
    stop_command: str = "s"
    stop_ack: str = "Experiment Manually Stopped"
    stop_timeout_s: float = 200.0
    line_ending: str = ""
    firmware_version: str  # must match FW_VERSION in the sketch flashed on the Teensy
    block_end_key: str = "del4"
    complete_text: str = "Protocol completed"  # printed by FW >= 1.3.0 when a finite mode ends on its own
    auto_stop_delay_s: Optional[float] = 30.0  # stop the whole session this long after that line; null = off
    code_url: str
    code_name: str
    code_version: str = "unversioned"


class ModeSettings(BaseModel):
    """One entry of the GUI mode dropdown = one Teensy command letter."""

    name: str                       # shown in the dropdown
    command: str                    # Teensy command letter, e.g. "p"
    opto: bool = True               # False: photometry only, no stimulus epoch
    pulse_width: Literal["none", "optional", "required"] = "none"
    default_pulse_width_us: Optional[int] = None
    min_pulse_width_us: int = 1
    max_pulse_width_us: int = 15150
    trials: Optional[bool] = None   # trial number input in the GUI; default: same as `opto`
    default_trials: int = 40        # OptoTrialN default in the sketch ("m": 25)
    max_trials: int = 1000
    stim_duration: Optional[bool] = None  # pulse-train duration input; default: opto and not a duration sweep
    min_duration_s: float = 0.05    # at least one pulse at the mode's lowest frequency
    max_duration_s: float = 29.0    # must stay below TrialLength (30 s) in the sketch
    pulse_frequency_hz: Optional[float] = None
    trains_rule: Literal["as_reported", "each_condition", "cycle"] = "as_reported"
    extra_parameters: dict = {}

    @property
    def accepts_trials(self) -> bool:
        return self.opto if self.trials is None else self.trials

    @property
    def accepts_duration(self) -> bool:
        if self.stim_duration is not None:
            return self.stim_duration
        return self.opto and self.trains_rule != "cycle"  # "u"/"w" sweep their own durations

    def build_command(
        self,
        pulse_width_us: Optional[int] = None,
        trials: Optional[int] = None,
        duration_s: Optional[float] = None,
    ) -> str:
        """Teensy command (FW >= 1.2.0):
        "p", "p15000", "p15000,20", "p0,20" or "p15000,20,2" / "p0,0,2" (0 = sketch default).

        Raises ValueError for values the sketch cannot handle safely.
        """
        pw = 0
        if pulse_width_us == 0:
            pulse_width_us = None  # 0 = sketch default, same as leaving the field empty
        if pulse_width_us is not None and self.pulse_width != "none":
            if not self.min_pulse_width_us <= int(pulse_width_us) <= self.max_pulse_width_us:
                raise ValueError(
                    f"{self.name}: pulse width {pulse_width_us} us is outside "
                    f"{self.min_pulse_width_us}-{self.max_pulse_width_us} us"
                )
            pw = int(pulse_width_us)
        elif self.pulse_width == "required":
            raise ValueError(f"{self.name}: pulse width is required")

        n = 0
        if trials is not None and self.accepts_trials:
            if not 1 <= int(trials) <= self.max_trials:
                raise ValueError(f"{self.name}: trial number {trials} is outside 1-{self.max_trials}")
            n = int(trials)

        if duration_s == 0:
            duration_s = None
        if duration_s is not None and self.accepts_duration:
            if not self.min_duration_s <= float(duration_s) <= self.max_duration_s:
                raise ValueError(
                    f"{self.name}: stim duration {duration_s} s is outside "
                    f"{self.min_duration_s:g}-{self.max_duration_s:g} s"
                )
            return f"{self.command}{pw},{n},{float(duration_s):g}"
        if n:
            return f"{self.command}{pw},{n}"
        return f"{self.command}{pw}" if pw else self.command


class RigSettings(BaseModel):
    instrument_pattern: str  # glob relative to the repo root, e.g. templates/*OptoGreen*_instrument.json
    osc_port: int
    teensy_port: str
    teensy_usb_serial: Optional[str] = None  # if set, find the COM port by the Teensy's USB serial number
    teensy_baud: int = 115200
    detector: str
    signal_color: str = "Green"  # channel names Fiber_<i>_<signal_color> / Fiber_<i>_Isosbestic
    collection_filter: Optional[str] = None  # instrument filter whose center wavelength = emission wavelength
    default_measurement: Optional[str] = None  # pre-selected intended measurement of the signal channel
    roi_file: Path  # per-rig ROI CSV (the two cameras see the fibers at different positions)
    signal_led: str
    iso_led: str
    opto_laser: str
    opto_laser_fiber: str
    laser_power_measured_at: str

    def device_names(self, patch_cords: list[str]) -> list[str]:
        """Devices this rig's acquisition refers to; all must exist in instrument.json."""
        return [
            self.detector,
            self.signal_led,
            self.iso_led,
            self.opto_laser,
            self.opto_laser_fiber,
            *patch_cords,
            "Teensy",
        ]


class AppConfig(BaseModel):
    data_root: Path
    timezone: str = "America/Los_Angeles"
    bonsai: BonsaiSettings
    teensy: TeensySettings
    rigs: dict[str, RigSettings]
    patch_cords: list[str]  # patch_cords[i] is imaged as rois[i] (AIND FIP: "Patch Cord i")
    rois: list[str]
    implant_fibers: list[str]
    measurements: list[str] = []  # choices for a ROI's intended measurement (the GUI also accepts free text)
    modes: list[ModeSettings] = Field(min_length=1)
    experimenters: list[str] = []
    acquisition_type: str
    weight_unit: str = "gram"
    base_dir: Path = Path(".")  # set by load_config

    @model_validator(mode="after")
    def _one_patch_cord_per_roi(self):
        if len(self.patch_cords) != len(self.rois):
            raise ValueError(f"patch_cords ({len(self.patch_cords)}) must have one entry per ROI ({len(self.rois)})")
        return self

    def patch_cord_for(self, roi: str) -> str:
        return self.patch_cords[self.rois.index(roi)]

    @field_validator("rigs")
    @classmethod
    def _at_least_one_rig(cls, v):
        if not v:
            raise ValueError("config.yaml must define at least one rig")
        return v


REPO_ROOT = Path(__file__).resolve().parents[3]  # src/python/aind_physiology_optofip -> repo root
DEFAULT_CONFIG = REPO_ROOT / "config.yaml"


def mode_by_name(cfg: "AppConfig", name: str) -> ModeSettings:
    for m in cfg.modes:
        if m.name == name:
            return m
    raise KeyError(name)


def load_config(path: str | Path = DEFAULT_CONFIG) -> AppConfig:
    path = Path(path).resolve()
    cfg = AppConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    cfg.base_dir = path.parent
    # Resolve relative paths against the config file's folder (the repo root)
    for attr in ("executable", "workflow"):
        p = getattr(cfg.bonsai, attr)
        if not p.is_absolute():
            setattr(cfg.bonsai, attr, cfg.base_dir / p)
    if not cfg.data_root.is_absolute():
        cfg.data_root = cfg.base_dir / cfg.data_root
    return cfg
