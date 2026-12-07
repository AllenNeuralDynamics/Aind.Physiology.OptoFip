from types import SimpleNamespace

import pytest

from aind_physiology_optofip import rig as rig_mod
from aind_physiology_optofip.config import load_config
from aind_physiology_optofip.rig import RigError, load_rig


def test_rig_switch_changes_camera_serial_and_port(tmp_path):
    cfg = load_config()
    green, red = load_rig(cfg, "green"), load_rig(cfg, "red")
    assert green.fip_camera_serial == "23235878"  # Green CMOS in the green instrument.json
    assert red.fip_camera_serial == "23280531"  # Red CMOS in the red instrument.json
    assert green.teensy_port() != red.teensy_port()
    props = red.bonsai_properties(cfg, tmp_path)
    assert props == {"RootPath": str(tmp_path), "FipCameraSerial": "23280531"}


def test_teensy_found_by_usb_serial(monkeypatch):
    cfg = load_config()
    fake = [SimpleNamespace(device="COM9", serial_number="1234560", vid=0x16C0)]
    monkeypatch.setattr(rig_mod.list_ports, "comports", lambda: fake)
    settings = cfg.rigs["green"].model_copy(update={"teensy_usb_serial": "1234560"})
    assert rig_mod.resolve_teensy_port(settings) == "COM9"
    settings = cfg.rigs["green"].model_copy(update={"teensy_usb_serial": "999"})
    with pytest.raises(RigError):
        rig_mod.resolve_teensy_port(settings)


def test_unknown_rig():
    with pytest.raises(RigError):
        load_rig(load_config(), "blue")
