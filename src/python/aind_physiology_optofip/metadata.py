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
    roi_measurement: dict[str, Optional[str]] = field(default_factory=dict)  # "ROI0" -> "calcium" / None
    notes: str = ""
    session_dir: str = ""
    session_start: Optional[datetime] = None  # folder created / Bonsai launched
    stim_start: Optional[datetime] = None  # Teensy mode command sent
    session_end: Optional[datetime] = None
    protocol_completed: Optional[datetime] = None  # Teensy reported the end of the protocol
    stopped_by: str = ""  # "user", "protocol_complete", "error"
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


def _emission_wavelength(rig: ActiveRig) -> Optional[int]:
    """Center wavelength of the rig's collection filter (e.g. 525 nm green, 630 nm red)."""
    name = rig.settings.collection_filter
    if not name:
        return None
    try:
        wl = _component(rig, name).get("center_wavelength")
    except KeyError:
        return None
    return wl if isinstance(wl, int) else None


def _roi_index(cfg: AppConfig, roi: str) -> int:
    return cfg.rois.index(roi)


def _photometry_stream(cfg: AppConfig, rig: ActiveRig, rec: SessionRecord) -> DataStream:
    """AIND FIP layout: one PatchCordConfig per connected "Patch Cord i" with channels
    Fiber_i_<Color> and Fiber_i_Isosbestic; i is the ROI index (column in the fib data)."""
    s = rig.settings
    exposure = photometry_exposure_us(rec.teensy_params)
    detector = DetectorConfig(
        device_name=s.detector,
        trigger_type=TriggerType.EXTERNAL,  # the Teensy triggers every frame
        exposure_time=Decimal(str(exposure)) if exposure is not None else None,
        exposure_time_unit=TimeUnit.US,
    )
    emission = _emission_wavelength(rig)
    wl = dict(emission_wavelength=emission, emission_wavelength_unit="nanometer") if emission else {}

    connected = {roi: fib for roi, fib in rec.roi_to_fiber.items() if fib}
    patch_configs: list[PatchCordConfig] = []
    connections: list[Connection] = []
    for roi, fiber in sorted(connected.items(), key=lambda kv: _roi_index(cfg, kv[0])):
        i = _roi_index(cfg, roi)
        cord = cfg.patch_cord_for(roi)
        connections.append(Connection(source_device=cord, target_device=fiber, send_and_receive=True))
        patch_configs.append(
            PatchCordConfig(
                device_name=cord,
                channels=[
                    Channel(
                        channel_name=f"Fiber_{i}_{s.signal_color}",
                        intended_measurement=(rec.roi_measurement.get(roi) or None),
                        detector=detector,
                        light_sources=[LightEmittingDiodeConfig(device_name=s.signal_led)],
                        **wl,
                    ),
                    Channel(
                        channel_name=f"Fiber_{i}_Isosbestic",
                        intended_measurement="control",
                        detector=detector,
                        light_sources=[LightEmittingDiodeConfig(device_name=s.iso_led)],
                        **wl,
                    ),
                ],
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
    notes = f"Bonsai workflow {cfg.bonsai.workflow.name}; ROI file {s.roi_file}; Patch Cord i is ROI i"
    if unused:
        notes += f"; not connected: {', '.join(cfg.patch_cord_for(r) for r in unused)}"
    return DataStream(
        stream_start_time=rec.session_start,
        stream_end_time=rec.session_end,
        modalities=[Modality.FIB, Modality.BEHAVIOR_VIDEOS],
        active_devices=[
            s.detector,
            s.signal_led,
            s.iso_led,
            *[cfg.patch_cord_for(r) for r in sorted(connected, key=lambda r: _roi_index(cfg, r))],
            "Teensy",
            *connected.values(),
        ]
        + _behavior_camera_names(rig),
        configurations=[
            LightEmittingDiodeConfig(device_name=s.signal_led),
            LightEmittingDiodeConfig(device_name=s.iso_led),
            *patch_configs,
        ],
        connections=connections,
        code=code,
        notes=notes,
    )


def _laser_patch_cord(rig: ActiveRig) -> Optional[str]:
    """Patch cord the opto laser fiber feeds, from instrument.json connections."""
    for c in rig.instrument.raw.get("connections") or []:
        if c.get("source_device") == rig.settings.opto_laser_fiber:
            return c.get("target_device")
    return None


def _stimulus_epoch(cfg: AppConfig, rig: ActiveRig, mode: ModeSettings, rec: SessionRecord) -> StimulusEpoch:
    s = rig.settings
    laser = _component(rig, s.opto_laser)
    opto = build_opto_stimulation(mode, rec.teensy_params)
    cord = _laser_patch_cord(rig)
    target = None
    if cord in cfg.patch_cords:
        target = rec.roi_to_fiber.get(cfg.rois[cfg.patch_cords.index(cord)])
    notes = f"Stopped by {rec.stopped_by or 'unknown'}"
    if cord:
        notes += f"; laser delivered through {cord}" + (f" to {target}" if target else " (no mouse fiber connected)")
    return StimulusEpoch(
        stimulus_start_time=rec.stim_start or rec.session_start,
        stimulus_end_time=rec.protocol_completed or rec.session_end,
        stimulus_name=mode.name,
        stimulus_modalities=[StimulusModality.OPTOGENETICS],
        active_devices=[s.opto_laser, s.opto_laser_fiber, *([cord] if cord else []), "Teensy"],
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
        notes=notes,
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
