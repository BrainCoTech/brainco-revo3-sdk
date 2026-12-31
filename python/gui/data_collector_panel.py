"""Revo3 data collection panel for the current GUI workflow."""

import csv
import math
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, TYPE_CHECKING

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .constants import REVO3_ULTRA_JOINT_COUNT
from .i18n import tr

if TYPE_CHECKING:
    from .shared_data import SharedDataManager


def _sample_time(sample):
    stamp = getattr(sample, "timestamp", None)
    if stamp is None:
        return None
    return stamp.sec * 1_000_000_000 + stamp.nsec


def _aligned_touch_samples(motors, touches):
    """Use the latest preceding sample on the same clock, or mock order."""
    next_index = 0
    for index, motor in enumerate(motors):
        if not touches:
            yield None
            continue
        timestamp = _sample_time(motor)
        if timestamp is None or _sample_time(touches[0]) is None:
            yield touches[index * len(touches) // len(motors)]
            continue
        if motor.timestamp.clock != touches[0].timestamp.clock:
            yield None
            continue
        while next_index < len(touches) and _sample_time(touches[next_index]) <= timestamp:
            next_index += 1
        yield touches[next_index - 1] if next_index else None


class CollectorWorker(QObject):
    progress = Signal(int, int, float)
    log_message = Signal(str)
    finished = Signal(bool, str)

    def __init__(self, shared_data, save_path, duration, freq, collect_motor, collect_touch, joint_count):
        super().__init__()
        self.shared_data = shared_data
        self.save_path = save_path
        self.duration = duration
        self.freq = freq
        self.collect_motor = collect_motor
        self.collect_touch = collect_touch
        self.joint_count = joint_count
        self.is_running = True

    def stop(self):
        self.is_running = False

    def run(self):
        try:
            save_dir = Path(self.save_path)
            save_dir.mkdir(parents=True, exist_ok=True)
            filename = save_dir / f"revo3_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
            self.log_message.emit(f"Saving to: {filename}")

            motor_freq = max(1, self.freq)
            touch_freq = min(20, motor_freq) if self.collect_touch else 0
            self.shared_data.stop()
            if not self.shared_data.start(motor_freq, touch_freq):
                raise RuntimeError("Cannot start motor feedback collection")

            start_time = time.time()
            total_samples = self.duration * motor_freq
            while self.is_running and time.time() - start_time < self.duration:
                current_count = self.shared_data.revo3_motor_buffer.len() if self.shared_data.revo3_motor_buffer else 0
                self.progress.emit(current_count, total_samples, time.time() - start_time)
                time.sleep(0.5)

            motors = self.shared_data.revo3_motor_buffer.pop_all()
            touch = self.shared_data.revo3_touch_buffer.pop_all()
            self.shared_data.stop()
            if not motors:
                raise RuntimeError("No motor feedback was received")
            final_count = self._write_csv(filename, motors, touch)
            self.finished.emit(True, f"Collection completed, {final_count} records")
        except Exception as e:
            import traceback

            traceback.print_exc()
            self.finished.emit(False, f"Collection failed: {e}")

    def _write_csv(self, filename, motor_data, touch_data):
        with open(filename, "w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            headers = ["index"]
            if self.collect_motor:
                for prefix in ("status", "pos", "vel", "cur"):
                    headers.extend(f"{prefix}_{i}" for i in range(self.joint_count))
            if self.collect_touch:
                headers.extend(f"touch_summary_{i}" for i in range(42))
                layout = getattr(getattr(self.shared_data, "device", None), "touch_layout", None)
                modules = getattr(layout, "modules", ()) or ()
                tips = sorted(m.module_id for m in modules if m.layout_id.startswith("fingertip_force_torque"))
                arrays = sorted(m.module_id for m in modules if m.layout_id.startswith("array_"))
                headers.extend(f"touch_fn_mn_{mid}" for mid in tips)
                headers.extend(f"touch_peak_{mid}" for mid in arrays)
                samples = _aligned_touch_samples(motor_data, touch_data)
            writer.writerow(headers)

            for idx, motor in enumerate(motor_data):
                row = [str(idx)]
                if self.collect_motor:
                    speeds = getattr(motor, "velocities_rpm", None)
                    if speeds is None:
                        speeds = [value * 30 / math.pi for value in motor.velocities_rad_s]
                    values = [
                        motor.operating_states, motor.positions_deg, speeds, motor.currents_ma,
                    ]
                    for arr in values:
                        if len(arr) != self.joint_count:
                            raise ValueError("Motor feedback size does not match the joint layout")
                        row.extend(arr)
                if self.collect_touch:
                    touch = next(samples)
                    summary = getattr(touch, "summary_values", None) or getattr(touch, "summary", None) or []
                    row.extend(summary if len(summary) == 42 else [None] * 42)
                    forces = {
                        m.module_id: m.resultant_force_mn
                        for m in getattr(touch, "force_torque_modules", ())
                        if getattr(m, "valid", True)
                    }
                    row.extend(forces.get(mid) for mid in tips)
                    points = getattr(touch, "modules", ())
                    row.extend(max(points[mid]) if mid < len(points) and points[mid] else None for mid in arrays)
                writer.writerow(row)
        self.log_message.emit(f"CSV write completed: {len(motor_data)} rows")
        return len(motor_data)


class DataCollectorPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.shared_data: Optional["SharedDataManager"] = None
        self.worker = None
        self.thread = None
        self.joint_count = REVO3_ULTRA_JOINT_COUNT
        self.previous_frequencies = None
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        config_group = QGroupBox(tr("data_collection"))
        config_layout = QVBoxLayout(config_group)

        row1 = QHBoxLayout()
        self.duration_label = QLabel(tr("duration_sec") + ":")
        row1.addWidget(self.duration_label)
        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(1, 3600)
        self.duration_spin.setValue(10)
        row1.addWidget(self.duration_spin)
        self.freq_label = QLabel(tr("frequency") + ":")
        row1.addWidget(self.freq_label)
        self.freq_spin = QSpinBox()
        self.freq_spin.setRange(1, 2000)
        self.freq_spin.setValue(100)
        row1.addWidget(self.freq_spin)
        row1.addStretch()
        config_layout.addLayout(row1)

        row2 = QHBoxLayout()
        self.motor_check = QCheckBox(tr("motor_data"))
        self.motor_check.setChecked(True)
        self.touch_check = QCheckBox(tr("touch_data"))
        row2.addWidget(self.motor_check)
        row2.addWidget(self.touch_check)
        row2.addStretch()
        config_layout.addLayout(row2)

        row3 = QHBoxLayout()
        self.path_edit = QLineEdit(str(Path.home() / "revo3_data"))
        self.browse_btn = QPushButton(tr("btn_browse"))
        self.browse_btn.clicked.connect(self._browse)
        row3.addWidget(QLabel(tr("save_path") + ":"))
        row3.addWidget(self.path_edit, 1)
        row3.addWidget(self.browse_btn)
        config_layout.addLayout(row3)
        layout.addWidget(config_group)

        button_layout = QHBoxLayout()
        self.start_btn = QPushButton(tr("btn_start_collection"))
        self.start_btn.clicked.connect(self._start_collection)
        self.stop_btn = QPushButton(tr("btn_stop_collection"))
        self.stop_btn.clicked.connect(self._stop_collection)
        self.stop_btn.setEnabled(False)
        button_layout.addWidget(self.start_btn)
        button_layout.addWidget(self.stop_btn)
        button_layout.addStretch()
        layout.addLayout(button_layout)

        self.progress_bar = QProgressBar()
        layout.addWidget(self.progress_bar)
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        layout.addWidget(self.log_text, 1)

    def _browse(self):
        path = QFileDialog.getExistingDirectory(self, tr("select_directory"), self.path_edit.text())
        if path:
            self.path_edit.setText(path)

    def set_device(self, device, slave_id, device_info, shared_data=None, touch_available=True):
        self.shared_data = shared_data
        self.joint_count = getattr(device, "joint_count", None) or REVO3_ULTRA_JOINT_COUNT
        self.touch_check.setEnabled(touch_available)
        if not touch_available:
            self.touch_check.setChecked(False)
        self.start_btn.setEnabled(shared_data is not None)

    def clear_device(self):
        self._stop_collection()
        self.shared_data = None
        self.start_btn.setEnabled(False)

    def _start_collection(self):
        if not self.shared_data or self.is_collecting():
            return
        self.previous_frequencies = (self.shared_data.motor_frequency, self.shared_data.touch_frequency)
        self.thread = QThread()
        self.worker = CollectorWorker(
            self.shared_data,
            self.path_edit.text(),
            self.duration_spin.value(),
            self.freq_spin.value(),
            self.motor_check.isChecked(),
            self.touch_check.isChecked(),
            self.joint_count,
        )
        self.worker.moveToThread(self.thread)
        self.thread.started.connect(self.worker.run)
        self.worker.progress.connect(self._on_progress)
        self.worker.log_message.connect(self._log)
        self.worker.finished.connect(self._on_finished)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.finished.connect(self.thread.quit)
        self.thread.finished.connect(self._on_thread_finished)
        self.thread.finished.connect(self.thread.deleteLater)
        self.thread.start()
        self.start_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        self.progress_bar.setValue(0)

    def _stop_collection(self):
        if self.worker:
            self.worker.stop()
        self.stop_btn.setEnabled(False)

    def is_collecting(self):
        return self.thread is not None

    def _on_progress(self, count, total, elapsed):
        self.progress_bar.setValue(min(100, int(count * 100 / max(1, total))))
        self._log(f"Collected {count}/{total} samples, elapsed {elapsed:.1f}s")

    def _on_finished(self, success, message):
        self._log(("OK: " if success else "ERROR: ") + message)
        self.stop_btn.setEnabled(False)

    def _on_thread_finished(self):
        self.worker = None
        self.thread = None
        frequencies, self.previous_frequencies = self.previous_frequencies, None
        if self.shared_data and frequencies:
            self.shared_data.start(*frequencies)
        self.start_btn.setEnabled(self.shared_data is not None)

    def _log(self, message):
        self.log_text.append(message)

    def update_texts(self):
        self.start_btn.setText(tr("btn_start_collection"))
        self.stop_btn.setText(tr("btn_stop_collection"))
        self.browse_btn.setText(tr("btn_browse"))
