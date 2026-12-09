from types import SimpleNamespace

import pytest

from aind_physiology_optofip import rig as rig_mod
from aind_physiology_optofip.config import load_config
from aind_physiology_optofip.rig import RigError, load_rig


def test_rig_switch_changes_camera_serial_and_port(tmp_path):
    cfg = load_config()
    green, red = load_rig(cfg, "green"), load_rig(cfg, "red")
    for r in (green, red):  # no hardware in tests: use the COM numbers, not the USB serial lookup
        r.settings = r.settings.model_copy(update={"teensy_usb_serial": None})
    assert green.fip_camera_serial == "23235878"  # Green CMOS in the green instrument.json
    assert red.fip_camera_serial == "23280531"  # Red CMOS in the red instrument.json
    assert green.teensy_port() != red.teensy_port()
    props = red.bonsai_properties(cfg, tmp_path)
    assert props["RootPath"] == str(tmp_path)
    assert props["FipCameraSerial"] == "23280531"
    assert props["RoiFile"].endswith("ROIs_R.csv")
    assert green.bonsai_properties(cfg, tmp_path)["RoiFile"].endswith("ROIs_G.csv")


def test_missing_roi_file_is_reported(tmp_path):
    cfg = load_config()
    green = load_rig(cfg, "green")
    green.settings = green.settings.model_copy(update={"roi_file": tmp_path / "nope.csv"})
    with pytest.raises(RigError):
        green.check_roi_file()
    (tmp_path / "ok.csv").write_text("0,1,2\n")
    green.settings = green.settings.model_copy(update={"roi_file": tmp_path / "ok.csv"})
    green.check_roi_file()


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
