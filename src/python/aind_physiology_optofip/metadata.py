"""Build the AIND v2 Acquisition for one OptoFip session.

Everything comes from three places:
  - the GUI form (subject, experimenter, weights, ROI <-> fiber map, laser power, notes)
  - the rig (instrument template + config.yaml device names)
  - the Teensy's parameter dump (what was actually run, and the firmware version)
"""

from __future__ import annotations

import subprocess
import warnings
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any, Optional

from aind_data_schema.base import GenericModel
from aind_data_schema.components.configs import (
    Channel,
    DetectorConfig,
    LaserConfig,
    LightEmittingDiodeConfig,
    PatchCordConfig,
    TriggerType,
)
from aind_data_schema.components.connections import Connection
from aind_data_schema.components.identifiers import Code
from aind_data_schema.core.acquisition import Acquisition, AcquisitionSubjectDetails, DataStream, StimulusEpoch
from aind_data_schema_models.modalities import Modality
from aind_data_schema_models.stimulus_modality import StimulusModality
from aind_data_schema_models.units import MassUnit, PowerUnit, TimeUnit

from .config import AppConfig, ModeSettings
from .rig import ActiveRig
from .teensy_parser import build_opto_stimulation, photometry_exposure_us

REPO_URL = "https://github.com/AllenNeuralDynamics/Aind.Physiology.OptoFip"


@dataclass
class SessionRecord:
    """Everything known about a session; saved as session_info.json and turned into acquisition.json."""

    subject_id: str
    experimenter: str
    rig_name: str
    mode_name: str
    teensy_command: str = ""
    pulse_width_us: Optional[int] = None
    trials: Optional[int] = None
    stim_duration_s: Optional[float] = None
    laser_power_mw: Optional[float] = None
    weight_prior_g: Optional[float] = None
    weight_post_g: Optional[float] = None
    roi_to_fiber: dict[str, Optional[str]] = field(default_factory=dict)  # "ROI0" -> "Fiber 2" / None
    notes: str = ""
    session_dir: str = ""
    session_start: Optional[datetime] = None  # folder created / Bonsai launched
    stim_start: Optional[datetime] = None  # Teensy mode command sent
    session_end: Optional[datetime] = None
    stopped_by: str = ""  # "user", "teensy", "error"
    firmware_version: Optional[str] = None
    teensy_params: dict[str, Any] = field(default_factory=dict)
    teensy_received: Optional[str] = None
    warnings: list[str] = field(default_factory=list)


def _component(rig: ActiveRig, name: str) -> dict:
    for c in rig.instrument.raw.get("components", []):
        if c.get("name") == name:
            return c
    raise KeyError(name)


def _behavior_camera_names(rig: ActiveRig) -> list[str]:
    return [c["name"] for c in rig.instrument.raw.get("components", []) if c.get("object_type") == "Camera assembly"]


def _gui_code_version() -> tuple[Optional[str], Optional[str]]:
    """(package version, git commit) of this GUI, if available."""
    try:
        from importlib.metadata import version

        pkg_version = version("aind-physiology-optofip")
    except Exception:
        pkg_version = None
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=Path(__file__).parent, capture_output=True, text=True, timeout=5
        ).stdout.strip() or None
    except Exception:
        commit = None
    return pkg_version, commit


def _photometry_stream(cfg: AppConfig, rig: ActiveRig, rec: SessionRecord) -> DataStream:
    s = rig.settings
    exposure = photometry_exposure_us(rec.teensy_params)
    detector = DetectorConfig(
        device_name=s.detector,
        trigger_type=TriggerType.EXTERNAL,  # the Teensy triggers every frame
        exposure_time=Decimal(str(exposure)) if exposure is not None else None,
        exposure_time_unit=TimeUnit.US,
    )
    connected = {roi: fib for roi, fib in rec.roi_to_fiber.items() if fib}
    channels: list[Channel] = []
    connections: list[Connection] = []
    for roi, fiber in connected.items():
        connections.append(
            Connection(source_device=cfg.patch_cord, source_port=roi, target_device=fiber, send_and_receive=True)
        )
        channels.append(
            Channel(
                channel_name=f"{roi}_{fiber}_signal",
                detector=detector,
                light_sources=[LightEmittingDiodeConfig(device_name=s.signal_led)],
            )
        )
        channels.append(
            Channel(
                channel_name=f"{roi}_{fiber}_isosbestic",
                detector=detector,
                light_sources=[LightEmittingDiodeConfig(device_name=s.iso_led)],
            )
        )
    unused = [roi for roi in cfg.rois if roi not in connected]

    pkg_version, commit = _gui_code_version()
    code = [
        Code(
            url=REPO_URL,
            name="Teensy " + cfg.teensy.code_name,
            version=rec.firmware_version or "unknown",
            parameters=GenericModel.model_validate({"command": rec.teensy_command, **rec.teensy_params}),
        ),
        Code(url=REPO_URL, name="OptoFip GUI", version=pkg_version or "unknown", commit_hash=commit),
    ]
    notes = f"Bonsai workflow {cfg.bonsai.workflow.name}; ROI file {s.roi_file}"
    if unused:
        notes += f"; ROIs without a fiber: {', '.join(unused)}"
    return DataStream(
        stream_start_time=rec.session_start,
        stream_end_time=rec.session_end,
        modalities=[Modality.FIB, Modality.BEHAVIOR_VIDEOS],
        active_devices=[s.detector, s.signal_led, s.iso_led, cfg.patch_cord, "Teensy", *connected.values()]
        + _behavior_camera_names(rig),
        configurations=[
            LightEmittingDiodeConfig(device_name=s.signal_led),
            LightEmittingDiodeConfig(device_name=s.iso_led),
            detector,
            *([PatchCordConfig(device_name=cfg.patch_cord, channels=channels)] if channels else []),
        ],
        connections=connections,
        code=code,
        notes=notes,
    )


def _stimulus_epoch(cfg: AppConfig, rig: ActiveRig, mode: ModeSettings, rec: SessionRecord) -> StimulusEpoch:
    s = rig.settings
    laser = _component(rig, s.opto_laser)
    opto = build_opto_stimulation(mode, rec.teensy_params)
    return StimulusEpoch(
        stimulus_start_time=rec.stim_start or rec.session_start,
        stimulus_end_time=rec.session_end,
        stimulus_name=mode.name,
        stimulus_modalities=[StimulusModality.OPTOGENETICS],
        active_devices=[s.opto_laser, s.opto_laser_fiber, cfg.patch_cord, "Teensy"],
        configurations=[
            LaserConfig(
                device_name=s.opto_laser,
                wavelength=laser["wavelength"],
                power=Decimal(str(rec.laser_power_mw)) if rec.laser_power_mw is not None else None,
                power_unit=PowerUnit.MW,
                power_measured_at=s.laser_power_measured_at,
            )
        ],
        code=Code(
            url=REPO_URL,
            name="Teensy " + cfg.teensy.code_name,
            version=rec.firmware_version or "unknown",
            parameters=opto,
        ),
        notes=f"Stopped by {rec.stopped_by or 'unknown'}",
    )


def build_acquisition(cfg: AppConfig, rig: ActiveRig, mode: ModeSettings, rec: SessionRecord) -> Acquisition:
    notes = rec.notes.strip()
    if rec.warnings:
        notes = (notes + "\n" if notes else "") + "GUI warnings: " + "; ".join(rec.warnings)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return Acquisition(
            subject_id=rec.subject_id,
            acquisition_start_time=rec.session_start,
            acquisition_end_time=rec.session_end,
            experimenters=[rec.experimenter] if rec.experimenter else [],
            instrument_id=rig.instrument.instrument_id,
            acquisition_type=cfg.acquisition_type if mode.opto else "FIP",
            notes=notes or None,
            data_streams=[_photometry_stream(cfg, rig, rec)],
            stimulus_epochs=[_stimulus_epoch(cfg, rig, mode, rec)] if mode.opto else [],
            subject_details=AcquisitionSubjectDetails(
                mouse_platform_name=rig.instrument.mouse_platform_name(),
                animal_weight_prior=Decimal(str(rec.weight_prior_g)) if rec.weight_prior_g is not None else None,
                animal_weight_post=Decimal(str(rec.weight_post_g)) if rec.weight_post_g is not None else None,
                weight_unit=MassUnit.G,
            ),
        )


def write_acquisition(acq: Acquisition, session_dir: Path) -> Path:
    acq.write_standard_file(output_directory=Path(session_dir))
    return Path(session_dir) / "acquisition.json"
