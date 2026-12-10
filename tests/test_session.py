import json
import sys

import pytest

from aind_data_schema.core.acquisition import Acquisition
from aind_physiology_optofip.config import load_config
from aind_physiology_optofip.metadata import SessionRecord
from aind_physiology_optofip.rig import load_rig
from aind_physiology_optofip.session import SessionError, SessionRunner, State
from fakes import FakeTeensy, free_udp_port, make_fake_bonsai

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="fake Bonsai uses a shebang")


def _setup(tmp_path, firmware="1.3.0", complete_after=None):
    osc = free_udp_port()
    teensy = FakeTeensy(firmware=firmware, complete_after=complete_after)
    cfg = load_config()
    cfg.data_root = tmp_path / "data"
    cfg.bonsai.executable = make_fake_bonsai(tmp_path, osc)
    cfg.bonsai.start_wait_s = 0.8
    roi = tmp_path / "ROIs_G.csv"
    roi.write_text("0,10,10\n")
    rig = load_rig(cfg, "green")
    # tests never use real hardware: drop any teensy_usb_serial set in config.yaml
    rig.settings = rig.settings.model_copy(
        update={"teensy_port": teensy.url, "teensy_usb_serial": None, "osc_port": osc, "roi_file": roi}
    )
    return cfg, rig, teensy


def _record(**kw):
    base = dict(
        subject_id="123456",
        experimenter="Kenta Hagihara",
        rig_name="green",
        mode_name="p: OptoStim 20 Hz",
        pulse_width_us=15000,
        trials=20,
        stim_duration_s=2.0,
        laser_power_mw=5.0,
        weight_prior_g=25.1,
        roi_to_fiber={"ROI0": "Fiber 2", "ROI1": "Fiber 0", "ROI2": None, "ROI3": None},
        roi_measurement={"ROI0": "calcium", "ROI1": "dopamine"},
        notes="test session",
    )
    base.update(kw)
    return SessionRecord(**base)


def test_full_session(tmp_path):
    cfg, rig, teensy = _setup(tmp_path)
    status = []
    run = SessionRunner(cfg, rig, on_status=status.append)
    run.start(_record())
    assert run.state == State.RUNNING
    assert teensy.received[0] == "p15000,20,2"
    assert run.expected_end is not None
    run.stop()
    assert run.state == State.STOPPED
    path = run.finalize(weight_post_g=24.8, extra_notes="all good")
    assert path.name == "acquisition.json", (tmp_path / "x").exists() or path.read_text()

    d = run.session_dir
    assert d.name.startswith("123456_")
    for f in ["instrument.json", "session_info.json", "behavior/TeensySerial.csv", "fib/Signal_.csv"]:
        assert (d / f).exists(), f
    log = (d / "behavior" / "bonsai_log.txt").read_text()
    assert f"-p:RootPath={d}" in log and "-p:FipCameraSerial=23235878" in log and "stopped by OSC" in log

    acq = Acquisition.model_validate_json(path.read_text())
    assert acq.subject_id == "123456" and acq.instrument_id == rig.instrument.instrument_id
    assert acq.subject_details.mouse_platform_name == "mouse_tube_foraging"
    assert float(acq.subject_details.animal_weight_post) == 24.8
    stream = acq.data_streams[0]
    # AIND FIP layout: one PatchCordConfig per connected patch cord, channels Fiber_<roi>_<color>
    assert {(c.source_device, c.target_device) for c in stream.connections} == {
        ("Patch Cord 0", "Fiber 2"),
        ("Patch Cord 1", "Fiber 0"),
    }
    patches = {c.device_name: c for c in stream.configurations if type(c).__name__ == "PatchCordConfig"}
    assert list(patches) == ["Patch Cord 0", "Patch Cord 1"]
    ch = {c.channel_name: c for c in patches["Patch Cord 0"].channels}
    assert list(ch) == ["Fiber_0_Green", "Fiber_0_Isosbestic"]
    assert ch["Fiber_0_Green"].intended_measurement == "calcium"
    assert ch["Fiber_0_Isosbestic"].intended_measurement == "control"
    assert ch["Fiber_0_Green"].emission_wavelength == 525  # green collection filter
    assert ch["Fiber_0_Green"].light_sources[0].device_name == "470nm LED"
    assert ch["Fiber_0_Isosbestic"].light_sources[0].device_name == "415nm LED"
    assert [c.channel_name for c in patches["Patch Cord 1"].channels] == ["Fiber_1_Green", "Fiber_1_Isosbestic"]
    assert patches["Patch Cord 1"].channels[0].intended_measurement == "dopamine"
    assert "Patch Cord 0" in stream.active_devices and "Patch Cord 2" not in stream.active_devices
    epoch = acq.stimulus_epochs[0]
    assert epoch.code.version == "1.3.0"
    assert epoch.code.parameters.number_pulse_trains == [20]
    assert [float(d) for d in epoch.code.parameters.pulse_train_duration] == [2.0]
    assert float(epoch.code.parameters.pulse_train_interval) == 28.0
    assert float(epoch.configurations[0].power) == 5.0
    assert "Patch Cord 1" in epoch.active_devices  # 638 nm laser fiber -> Patch Cord 1 (instrument)
    assert "through Patch Cord 1 to Fiber 0" in epoch.notes
    assert "all good" in acq.notes
    assert "terminated" not in acq.notes  # fake Bonsai exited by itself after /stop


def test_wrong_firmware_aborts(tmp_path):
    cfg, rig, teensy = _setup(tmp_path, firmware="1.0.0")
    run = SessionRunner(cfg, rig)
    with pytest.raises(SessionError, match="firmware"):
        run.start(_record())
    assert run.state == State.IDLE
    info = json.loads((run.session_dir / "session_info.json").read_text())
    assert info["stopped_by"] == "error"
    assert any(c.startswith("s") for c in teensy.received)  # stimulation was stopped


@pytest.mark.parametrize(
    "bad",
    [
        dict(subject_id="12_34"),
        dict(laser_power_mw=None),
        dict(weight_prior_g=None),
        dict(roi_to_fiber={"ROI0": None}),
        dict(roi_to_fiber={"ROI0": "Fiber 1", "ROI1": "Fiber 1"}),
        dict(pulse_width_us=20000),
        dict(stim_duration_s=30.0),
    ],
)
def test_validation_rejects_bad_forms(tmp_path, bad):
    cfg, rig, _ = _setup(tmp_path)
    run = SessionRunner(cfg, rig)
    with pytest.raises((SessionError, ValueError)):
        run.start(_record(**bad))
    assert run.state == State.IDLE
    assert not (cfg.data_root).exists()  # nothing created for an invalid form


def test_auto_stop_after_protocol_completed(tmp_path):
    import time

    cfg, rig, teensy = _setup(tmp_path, complete_after=0.3)
    cfg.teensy.auto_stop_delay_s = 0.5
    status = []
    run = SessionRunner(cfg, rig, on_status=status.append)
    run.start(_record())
    assert not run.auto_stop_due
    deadline = time.monotonic() + 5
    while not run.auto_stop_due and time.monotonic() < deadline:
        time.sleep(0.05)
    assert run.auto_stop_due
    rec = run.record
    assert rec.protocol_completed is not None
    assert (run.auto_stop_at - rec.protocol_completed).total_seconds() == pytest.approx(0.5, abs=0.01)
    assert any("Protocol completed" in m for m in status)
    run.stop("protocol_complete")
    path = run.finalize(25.0)
    assert path.name == "acquisition.json"
    acq = json.loads(path.read_text())
    epoch = acq["stimulus_epochs"][0]
    assert epoch["notes"].startswith("Stopped by protocol_complete")
    assert epoch["stimulus_end_time"] < acq["acquisition_end_time"]


def test_auto_stop_disabled(tmp_path):
    import time

    cfg, rig, teensy = _setup(tmp_path, complete_after=0.2)
    cfg.teensy.auto_stop_delay_s = None
    run = SessionRunner(cfg, rig)
    run.start(_record())
    time.sleep(0.8)
    assert run.record.protocol_completed is not None
    assert run.auto_stop_at is None and not run.auto_stop_due
    run.stop()
