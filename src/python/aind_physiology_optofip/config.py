"""Load and validate config.yaml."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator


class BonsaiSettings(BaseModel):
    executable: Path
    workflow: Path
    start_wait_s: float = 5.0
    stop_wait_s: float = 2.0


class TeensySettings(BaseModel):
    stop_command: str = "s"
    stop_wait_s: float = 2.0
    block_end_key: str = "del4"
    code_url: str
    code_name: str
    code_version: str = "unversioned"


class RigSettings(BaseModel):
    instrument_pattern: str  # glob relative to the repo root, e.g. templates/*OptoGreen*_instrument.json
    osc_port: int
    teensy_port: str
    teensy_baud: int = 115200
    detector: str
    signal_led: str
    iso_led: str
    opto_laser: str
    opto_laser_fiber: str
    laser_power_measured_at: str

    def device_names(self, patch_cord: str) -> list[str]:
        """Devices this rig's acquisition refers to; all must exist in instrument.json."""
        return [
            self.detector,
            self.signal_led,
            self.iso_led,
            self.opto_laser,
            self.opto_laser_fiber,
            patch_cord,
            "Teensy",
        ]


class AppConfig(BaseModel):
    data_root: Path
    timezone: str = "America/Los_Angeles"
    bonsai: BonsaiSettings
    teensy: TeensySettings
    rigs: dict[str, RigSettings]
    patch_cord: str
    rois: list[str]
    implant_fibers: list[str]
    modes: dict[str, str] = Field(min_length=1)
    experimenters: list[str] = []
    acquisition_type: str
    weight_unit: str = "gram"
    base_dir: Path = Path(".")  # set by load_config

    @field_validator("rigs")
    @classmethod
    def _at_least_one_rig(cls, v):
        if not v:
            raise ValueError("config.yaml must define at least one rig")
        return v


REPO_ROOT = Path(__file__).resolve().parents[3]  # src/python/aind_physiology_optofip -> repo root
DEFAULT_CONFIG = REPO_ROOT / "config.yaml"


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
