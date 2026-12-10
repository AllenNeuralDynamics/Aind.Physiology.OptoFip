import os
import sys
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QInputDialog, QMessageBox  # noqa: E402

from aind_physiology_optofip import gui  # noqa: E402
from aind_physiology_optofip.session import State  # noqa: E402
from test_session import _setup  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="fake Bonsai uses a shebang")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _wait(app, cond, timeout=10):
    t0 = time.monotonic()
    while not cond():
        app.processEvents()
        time.sleep(0.02)
        if time.monotonic() - t0 > timeout:
            raise TimeoutError
    app.processEvents()


def test_gui_session(app, tmp_path, monkeypatch):
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "qsettings"))
    cfg, rig, teensy = _setup(tmp_path)
    monkeypatch.setattr(gui, "load_rig", lambda c, name: rig)
    msgs = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: msgs.append(("info", a[2])))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: msgs.append(("critical", a[2])))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: msgs.append(("warning", a[2])))
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *a, **k: (24.8, True))
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("post note", True))

    w = gui.MainWindow(cfg)
    w.resize(1100, 720)
    w.show()
    # mode-dependent inputs
    w.mode.setCurrentText("c: Continuous photometry, no stim")
    assert not w.laser_power.isEnabled() and not w.trials.isEnabled() and not w.pulse_width.isEnabled()
    w.mode.setCurrentText("w: Train duration sweep, 40 Hz, 1 ms fixed")
    assert w.trials.isEnabled() and not w.pulse_width.isEnabled() and not w.stim_duration.isEnabled()
    w.mode.setCurrentText("m: OptoStim 20 Hz, 5 amplitudes")
    assert w.trials.value() == 25
    w.mode.setCurrentText("p: OptoStim 20 Hz")
    assert w.pulse_width.isEnabled() and w.pulse_width.maximum() == 15150

    w.subject.setText("123456")
    w.experimenter.setCurrentText("Kenta Hagihara")
    w.pulse_width.setValue(15000)
    w.trials.setValue(20)
    w.stim_duration.setValue(2.0)
    w.laser_power.setValue(5.0)
    w.weight_prior.setValue(25.1)
    w.roi_combos["ROI0"].setCurrentText("Fiber 2")
    w.roi_combos["ROI1"].setCurrentText("Fiber 0")
    assert w.measurement_combos["ROI0"].currentText() == "calcium"  # green rig default
    w.measurement_combos["ROI1"].setCurrentText("dopamine")
    w.notes.setPlainText("gui test")

    w.start_btn.click()
    _wait(app, lambda: w.runner and w.runner.state == State.RUNNING and w.stop_btn.isEnabled())
    assert not w.start_btn.isEnabled() and not w.subject.isEnabled()
    assert teensy.received[0] == "p15000,20,2"
    _wait(app, lambda: "del4: 50" in w.log.toPlainText())
    time.sleep(1.1)
    _wait(app, lambda: "Elapsed" in w.clock.text())
    w.grab().save(str(tmp_path / "gui_running.png"))
    os.environ.get("GUI_SHOT") and w.grab().save(os.environ["GUI_SHOT"])

    w.stop_btn.click()
    _wait(app, lambda: w.runner.state == State.IDLE and w.start_btn.isEnabled())
    assert msgs and msgs[-1][0] == "info", msgs
    acq = (w.runner.session_dir / "acquisition.json").read_text()
    assert '"animal_weight_post": "24.8"' in acq and "post note" in acq
    assert '"Fiber_1_Green"' in acq and '"dopamine"' in acq
    assert w.subject.isEnabled() and w.trials.value() == 20  # trial number kept for the next session
    w.close()


def test_gui_auto_stop(app, tmp_path, monkeypatch):
    """No Stop click: "Protocol completed" from the Teensy ends the whole session."""
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(tmp_path / "qsettings"))
    cfg, rig, teensy = _setup(tmp_path, complete_after=0.5)
    cfg.teensy.auto_stop_delay_s = 1.0
    monkeypatch.setattr(gui, "load_rig", lambda c, name: rig)
    msgs, questions = [], []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: questions.append(a[2]) or QMessageBox.Yes)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: msgs.append(("info", a[2])))
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: msgs.append(("critical", a[2])))
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: msgs.append(("warning", a[2])))
    monkeypatch.setattr(QInputDialog, "getDouble", lambda *a, **k: (24.8, True))
    monkeypatch.setattr(QInputDialog, "getMultiLineText", lambda *a, **k: ("", True))

    w = gui.MainWindow(cfg)
    w.show()
    w.mode.setCurrentText("p: OptoStim 20 Hz")
    w.subject.setText("123456")
    w.experimenter.setCurrentText("Kenta Hagihara")
    w.laser_power.setValue(5.0)
    w.weight_prior.setValue(25.1)
    w.roi_combos["ROI0"].setCurrentText("Fiber 2")
    w.start_btn.click()
    _wait(app, lambda: w.runner and w.runner.state == State.RUNNING)
    _wait(app, lambda: "stopping everything in" in w.clock.text())
    _wait(app, lambda: w.runner.state == State.IDLE and w.start_btn.isEnabled(), timeout=15)
    assert questions == []  # no confirmation dialog for the automatic stop
    assert msgs and msgs[-1][0] == "info", msgs
    assert w.runner.record.stopped_by == "protocol_complete"
    assert teensy.received[-1].startswith("s")
    w.close()
