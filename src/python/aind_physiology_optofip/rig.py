"""Everything that changes when the GUI switches rig (green <-> red):
the instrument template, the Teensy COM port, and the Bonsai properties
(FIP camera serial number and ROI file)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from serial.tools import list_ports

from .config import AppConfig, RigSettings
from .instrument_loader import InstrumentTemplate, load_latest_instrument

PJRC_VID = 0x16C0  # USB vendor ID of Teensy boards


class RigError(Exception):
    pass


def list_teensy_ports() -> list[tuple[str, str]]:
    """[(COM port, USB serial number)] for every Teensy currently plugged in."""
    return [(p.device, p.serial_number or "") for p in list_ports.comports() if p.vid == PJRC_VID]


def resolve_teensy_port(rig: RigSettings) -> str:
    """COM port for the rig's Teensy. teensy_usb_serial (if set) wins over teensy_port,
    because Windows can renumber COM ports when the USB cable moves."""
    if rig.teensy_usb_serial:
        for device, serial in list_teensy_ports():
            if serial == str(rig.teensy_usb_serial):
                return device
        raise RigError(f"No Teensy with USB serial {rig.teensy_usb_serial} is connected")
    return rig.teensy_port


@dataclass
class ActiveRig:
    name: str
    settings: RigSettings
    instrument: InstrumentTemplate

    @property
    def fip_camera_serial(self) -> str:
        return self.instrument.serial_number(self.settings.detector)

    def teensy_port(self) -> str:
        return resolve_teensy_port(self.settings)

    def bonsai_properties(self, cfg: AppConfig, session_dir: Path) -> dict[str, str]:
        return {
            cfg.bonsai.root_path_property: str(session_dir),
            cfg.bonsai.camera_serial_property: self.fip_camera_serial,
            cfg.bonsai.roi_file_property: str(self.settings.roi_file),
        }

    def check_roi_file(self) -> None:
        """Bonsai's CsvReader fails at start if the ROI file is missing."""
        if not Path(self.settings.roi_file).is_file():
            raise RigError(f"ROI file for rig '{self.name}' not found: {self.settings.roi_file}")


def load_rig(cfg: AppConfig, name: str) -> ActiveRig:
    if name not in cfg.rigs:
        raise RigError(f"Unknown rig '{name}'; config.yaml has {list(cfg.rigs)}")
    settings = cfg.rigs[name]
    instrument = load_latest_instrument(settings.instrument_pattern, cfg.base_dir)
    missing = instrument.missing_devices(settings.device_names(cfg.patch_cords))
    if missing:
        raise RigError(f"{instrument.path.name} has no device named {missing} (rig '{name}')")
    instrument.mouse_platform_name()  # raises if the platform is missing
    return ActiveRig(name=name, settings=settings, instrument=instrument)
