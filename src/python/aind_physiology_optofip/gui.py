"""OptoFip acquisition GUI (PySide6). Start with `uv run optofip`."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Optional

from PySide6.QtCore import QObject, QRegularExpression, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .config import AppConfig, ModeSettings, load_config, mode_by_name
from .metadata import SessionRecord
from .rig import ActiveRig, load_rig
from .session import SessionRunner, State

NO_FIBER = "—"


class Bridge(QObject):
    """Carries events from worker threads to the GUI thread."""

    status = Signal(str)
    teensy_line = Signal(str, str)
    start_done = Signal(bool, str)
    stop_done = Signal(bool, str)


class MainWindow(QMainWindow):
    def __init__(self, cfg: AppConfig):
        super().__init__()
        self.cfg = cfg
        self.rig: Optional[ActiveRig] = None
        self.runner: Optional[SessionRunner] = None
        self.bridge = Bridge()
        self.settings = QSettings("AIND", "OptoFip")
        self._bonsai_warned = False
        self._busy = False
        self.setWindowTitle("OptoFip acquisition")

        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        left = QVBoxLayout()
        right = QVBoxLayout()
        root.addLayout(left, 3)
        root.addLayout(right, 2)

        # ---------------------------------------------------------------- rig
        rig_box = QGroupBox("Rig")
        rig_form = QFormLayout(rig_box)
        self.rig_combo = QComboBox()
        self.rig_combo.addItems(list(cfg.rigs))
        self.rig_info = QLabel()
        self.rig_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.rig_info.setWordWrap(True)
        rig_form.addRow("Rig", self.rig_combo)
        rig_form.addRow(self.rig_info)
        left.addWidget(rig_box)

        # ---------------------------------------------------------------- session form
        form_box = QGroupBox("Session")
        form = QFormLayout(form_box)
        self.subject = QLineEdit()
        self.subject.setPlaceholderText("e.g. 123456 (letters, digits, '-')")
        self.subject.setValidator(QRegularExpressionValidator(QRegularExpression(r"[A-Za-z0-9-]*")))
        self.experimenter = QComboBox()
        self.experimenter.setEditable(True)
        self.experimenter.addItems(cfg.experimenters)
        self.mode = QComboBox()
        self.mode.addItems([m.name for m in cfg.modes])
        self.pulse_width = QSpinBox()
        self.pulse_width.setSpecialValueText("sketch default")
        self.pulse_width.setSuffix(" µs")
        self.trials = QSpinBox()
        self.stim_duration = QDoubleSpinBox()
        self.stim_duration.setDecimals(2)
        self.stim_duration.setSingleStep(0.05)
        self.stim_duration.setSuffix(" s")
        self.stim_duration.setSpecialValueText("sketch default")
        self.laser_power = QDoubleSpinBox()
        self.laser_power.setRange(0, 1000)
        self.laser_power.setDecimals(2)
        self.laser_power.setSuffix(" mW")
        self.laser_power.setSpecialValueText("enter laser power")
        self.weight_prior = QDoubleSpinBox()
        self.weight_prior.setRange(0, 100)
        self.weight_prior.setDecimals(1)
        self.weight_prior.setSuffix(" g")
        self.weight_prior.setSpecialValueText("enter weight")
        form.addRow("Subject ID", self.subject)
        form.addRow("Experimenter", self.experimenter)
        form.addRow("Mode", self.mode)
        form.addRow("Pulse width", self.pulse_width)
        form.addRow("Trials (OptoTrialN)", self.trials)
        form.addRow("Stim duration", self.stim_duration)
        form.addRow("Laser power", self.laser_power)
        form.addRow("Weight before", self.weight_prior)
        left.addWidget(form_box)

        roi_box = QGroupBox("Fiber connection (ROI / patch cord → mouse fiber, measured signal)")
        roi_grid = QGridLayout(roi_box)
        roi_grid.addWidget(QLabel("<b>ROI</b>"), 0, 0)
        roi_grid.addWidget(QLabel("<b>Mouse fiber</b>"), 0, 1)
        roi_grid.addWidget(QLabel("<b>Measurement</b>"), 0, 2)
        self.roi_combos: dict[str, QComboBox] = {}
        self.measurement_combos: dict[str, QComboBox] = {}
        for i, roi in enumerate(cfg.rois):
            combo = QComboBox()
            combo.addItems([NO_FIBER, *cfg.implant_fibers])
            meas = QComboBox()
            meas.setEditable(True)
            meas.addItems(["", *cfg.measurements])
            meas.setToolTip("Intended measurement of the signal channel (isosbestic is always 'control')")
            roi_grid.addWidget(QLabel(f"{roi} ({cfg.patch_cords[i]})"), i + 1, 0)
            roi_grid.addWidget(combo, i + 1, 1)
            roi_grid.addWidget(meas, i + 1, 2)
            self.roi_combos[roi] = combo
            self.measurement_combos[roi] = meas
        left.addWidget(roi_box)

        notes_box = QGroupBox("Notes")
        nl = QVBoxLayout(notes_box)
        self.notes = QPlainTextEdit()
        self.notes.setFixedHeight(70)
        nl.addWidget(self.notes)
        left.addWidget(notes_box)
        left.addStretch(1)

        # ---------------------------------------------------------------- controls / status
        btns = QHBoxLayout()
        self.start_btn = QPushButton("Start")
        self.stop_btn = QPushButton("Stop")
        for b, color in ((self.start_btn, "#2e7d32"), (self.stop_btn, "#c62828")):
            b.setMinimumHeight(44)
            f = b.font()
            f.setPointSize(f.pointSize() + 3)
            f.setBold(True)
            b.setFont(f)
            b.setStyleSheet(f"QPushButton:enabled {{ background:{color}; color:white; }}")
        btns.addWidget(self.start_btn)
        btns.addWidget(self.stop_btn)
        right.addLayout(btns)

        self.status = QLabel("Idle")
        self.status.setWordWrap(True)
        self.clock = QLabel("")
        mono = QFont("Consolas")
        mono.setStyleHint(QFont.Monospace)
        self.clock.setFont(mono)
        right.addWidget(self.status)
        right.addWidget(self.clock)

        log_box = QGroupBox("Teensy serial")
        ll = QVBoxLayout(log_box)
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(1000)
        self.log.setFont(mono)
        ll.addWidget(self.log)
        right.addWidget(log_box, 1)

        # ---------------------------------------------------------------- wiring
        self.rig_combo.currentTextChanged.connect(self._on_rig_changed)
        self.mode.currentTextChanged.connect(self._on_mode_changed)
        self.start_btn.clicked.connect(self._on_start)
        self.stop_btn.clicked.connect(self._on_stop)
        self.bridge.status.connect(self._set_status)
        self.bridge.teensy_line.connect(self._append_log)
        self.bridge.start_done.connect(self._on_start_done)
        self.bridge.stop_done.connect(self._on_stop_done)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(1000)

        self._restore()
        self._on_rig_changed(self.rig_combo.currentText())
        self._on_mode_changed(self.mode.currentText())
        self._update_buttons()

    # ------------------------------------------------------------------ persistence
    def _restore(self) -> None:
        s = self.settings
        if s.value("rig") in self.cfg.rigs:
            self.rig_combo.setCurrentText(s.value("rig"))
        if s.value("experimenter"):
            self.experimenter.setCurrentText(s.value("experimenter"))
        if s.value("mode") in [m.name for m in self.cfg.modes]:
            self.mode.setCurrentText(s.value("mode"))
        for roi, combo in self.roi_combos.items():
            v = s.value(f"roi/{roi}")
            if v and combo.findText(v) >= 0:
                combo.setCurrentText(v)
        for roi, meas in self.measurement_combos.items():
            v = s.value(f"measurement/{roi}")
            if v is not None:
                meas.setCurrentText(v)

    def _save_settings(self) -> None:
        s = self.settings
        s.setValue("rig", self.rig_combo.currentText())
        s.setValue("experimenter", self.experimenter.currentText())
        s.setValue("mode", self.mode.currentText())
        for roi, combo in self.roi_combos.items():
            s.setValue(f"roi/{roi}", combo.currentText())
        for roi, meas in self.measurement_combos.items():
            s.setValue(f"measurement/{roi}", meas.currentText())

    # ------------------------------------------------------------------ rig / mode
    def _on_rig_changed(self, name: str) -> None:
        try:
            self.rig = load_rig(self.cfg, name)
            default = self.rig.settings.default_measurement or ""
            for meas in self.measurement_combos.values():
                if not meas.currentText():
                    meas.setCurrentText(default)
            roi = self.rig.settings.roi_file
            roi_ok = roi.is_file()
            try:
                port = self.rig.teensy_port()
            except Exception as e:
                port = f"not found ({e})"
            warn = "".join(f"<br><span style='color:#b26a00'>⚠ {w}</span>" for w in self.rig.instrument.warnings)
            self.rig_info.setText(
                f"Instrument <b>{self.rig.instrument.instrument_id}</b> ({self.rig.instrument.modification_date})<br>"
                f"FIP camera {self.rig.settings.detector}: {self.rig.fip_camera_serial} &nbsp; Teensy: {port}<br>"
                f"ROI file: {roi} "
                + ("✓" if roi_ok else "<span style='color:#c62828'>✗ not found</span>")
                + f"<br>Opto laser: {self.rig.settings.opto_laser}"
                + warn
            )
        except Exception as e:
            self.rig = None
            self.rig_info.setText(f"<span style='color:#c62828'>Cannot use rig '{name}': {e}</span>")
        self._update_buttons()

    def _current_mode(self) -> ModeSettings:
        return mode_by_name(self.cfg, self.mode.currentText())

    def _on_mode_changed(self, _name: str) -> None:
        """New mode selected: set ranges and defaults, then enable the inputs it uses."""
        m = self._current_mode()
        self.pulse_width.setRange(0, m.max_pulse_width_us)
        self.pulse_width.setToolTip(
            f"{m.min_pulse_width_us}–{m.max_pulse_width_us} µs; 'sketch default' uses the value in the sketch"
            if m.pulse_width != "none"
            else "This mode uses a fixed pulse width"
        )
        if m.default_pulse_width_us and self.pulse_width.value() == 0:
            self.pulse_width.setValue(m.default_pulse_width_us)
        self.trials.setRange(1, m.max_trials)
        self.trials.setValue(m.default_trials)
        self.trials.setToolTip("Number of trial loops; each loop runs all five frequencies" if m.command == "n" else "")
        self.stim_duration.setRange(0, m.max_duration_s)
        self.stim_duration.setToolTip(
            f"Pulse-train duration, {m.min_duration_s:g}–{m.max_duration_s:g} s; 'sketch default' uses the "
            "value in the sketch. Each trial stays 30 s long."
            if m.accepts_duration
            else "This mode sweeps its own train durations"
        )
        self._apply_enabled()

    def _apply_enabled(self) -> None:
        state = self.runner.state if self.runner else State.IDLE
        idle = state == State.IDLE and not self._busy
        m = self._current_mode()
        for w in (self.rig_combo, self.subject, self.experimenter, self.mode, self.weight_prior, self.notes,
                  *self.roi_combos.values(), *self.measurement_combos.values()):
            w.setEnabled(idle)
        self.pulse_width.setEnabled(idle and m.pulse_width != "none")
        self.trials.setEnabled(idle and m.accepts_trials)
        self.stim_duration.setEnabled(idle and m.accepts_duration)
        self.laser_power.setEnabled(idle and m.opto)
        self.start_btn.setEnabled(idle and self.rig is not None)
        self.stop_btn.setEnabled(state == State.RUNNING and not self._busy)

    # ------------------------------------------------------------------ start / stop
    def _record_from_form(self) -> SessionRecord:
        m = self._current_mode()
        return SessionRecord(
            subject_id=self.subject.text().strip(),
            experimenter=self.experimenter.currentText().strip(),
            rig_name=self.rig_combo.currentText(),
            mode_name=m.name,
            pulse_width_us=(self.pulse_width.value() or None) if m.pulse_width != "none" else None,
            trials=self.trials.value() if m.accepts_trials else None,
            stim_duration_s=(self.stim_duration.value() or None) if m.accepts_duration else None,
            laser_power_mw=(self.laser_power.value() or None) if m.opto else None,
            weight_prior_g=self.weight_prior.value() or None,
            roi_to_fiber={roi: (c.currentText() if c.currentText() != NO_FIBER else None) for roi, c in self.roi_combos.items()},
            roi_measurement={roi: (m.currentText().strip() or None) for roi, m in self.measurement_combos.items()},
            notes=self.notes.toPlainText(),
        )

    def _on_start(self) -> None:
        if not self.rig:
            return
        rec = self._record_from_form()
        self._save_settings()
        self.log.clear()
        self._bonsai_warned = False
        self.runner = SessionRunner(
            self.cfg,
            self.rig,
            on_status=self.bridge.status.emit,
            on_teensy_line=self.bridge.teensy_line.emit,
        )

        def work():
            try:
                self.runner.start(rec)
                self.bridge.start_done.emit(True, "")
            except Exception as e:
                self.bridge.start_done.emit(False, str(e))

        self._set_status("Starting…")
        self._update_buttons(force_busy=True)
        threading.Thread(target=work, daemon=True).start()

    def _on_start_done(self, ok: bool, err: str) -> None:
        self._update_buttons()
        if not ok:
            QMessageBox.critical(self, "Start failed", err)

    def _on_stop(self) -> None:
        if not self.runner or self.runner.state != State.RUNNING:
            return
        if QMessageBox.question(self, "Stop", "Stop the session?") != QMessageBox.Yes:
            return
        self._begin_stop("user")

    def _begin_stop(self, stopped_by: str) -> None:
        if self._busy or not self.runner or self.runner.state != State.RUNNING:
            return

        def work():
            try:
                self.runner.stop(stopped_by)
                self.bridge.stop_done.emit(True, "")
            except Exception as e:
                self.bridge.stop_done.emit(False, str(e))

        self._update_buttons(force_busy=True)
        threading.Thread(target=work, daemon=True).start()

    def _on_stop_done(self, ok: bool, err: str) -> None:
        if not ok:
            QMessageBox.critical(self, "Stop failed", err)
        if self.runner and self.runner.state == State.STOPPED:
            weight, got = QInputDialog.getDouble(
                self, "Weight after the session", "Weight after (g):", self.weight_prior.value(), 0, 100, 1
            )
            extra, _ = QInputDialog.getMultiLineText(self, "Notes", "Anything to add to the notes?", "")
            path = self.runner.finalize(weight if got else None, extra)
            if path.name == "acquisition.json":
                QMessageBox.information(self, "Saved", f"Session saved:\n{self.runner.session_dir}")
            else:
                QMessageBox.warning(self, "Metadata problem", f"acquisition.json could not be written.\nSee {path}")
        self._update_buttons()

    # ------------------------------------------------------------------ status
    def _set_status(self, msg: str) -> None:
        self.status.setText(msg)

    def _append_log(self, direction: str, text: str) -> None:
        self.log.appendPlainText(("> " if direction == "tx" else "") + text)

    def _tick(self) -> None:
        r = self.runner
        if not r or not r.record or r.state not in (State.RUNNING, State.STOPPING):
            self.clock.setText("")
            return
        start = r.record.stim_start or r.record.session_start
        now = datetime.now(start.tzinfo)
        el = int((now - start).total_seconds())
        txt = f"Elapsed  {el // 3600:d}:{el % 3600 // 60:02d}:{el % 60:02d}"
        if r.auto_stop_at:
            rem = max(0, int((r.auto_stop_at - now).total_seconds()))
            txt += f"\nProtocol completed — stopping everything in {rem} s"
        elif r.expected_end:
            rem = int((r.expected_end - now).total_seconds())
            end = r.expected_end.strftime("%H:%M:%S")
            txt += f"\nExpected end {end}" + (f"  (in {rem // 60} min {rem % 60:02d} s)" if rem > 0 else "  (protocol should be done — press Stop)")
        self.clock.setText(txt)
        if r.auto_stop_due and not self._busy:
            self._begin_stop("protocol_complete")
            return
        if r.state == State.RUNNING and not r.bonsai_alive and not self._bonsai_warned:
            self._bonsai_warned = True
            r.record.warnings.append("Bonsai exited during the session")
            QMessageBox.warning(self, "Bonsai stopped", "Bonsai is no longer running. Press Stop to end the session.")

    def _update_buttons(self, force_busy: bool = False) -> None:
        self._busy = force_busy
        self._apply_enabled()

    # ------------------------------------------------------------------ close
    def closeEvent(self, event) -> None:
        r = self.runner
        if r and r.state in (State.STARTING, State.RUNNING, State.STOPPING):
            ans = QMessageBox.question(
                self,
                "Session running",
                "A session is running. Stop the Teensy and Bonsai immediately and quit?\n"
                "(Metadata will not be written; session_info.json is kept.)",
            )
            if ans != QMessageBox.Yes:
                event.ignore()
                return
            r.emergency_shutdown()
        self._save_settings()
        event.accept()


def main() -> None:
    import sys

    app = QApplication(sys.argv)
    try:
        cfg = load_config()
    except Exception as e:
        QMessageBox.critical(None, "config.yaml", str(e))
        sys.exit(1)
    w = MainWindow(cfg)
    w.resize(1100, 720)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
