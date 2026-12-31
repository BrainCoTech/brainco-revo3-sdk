"""Teaching Panel - Record and Playback Hand Movements (GUI)

Adapted from revo3/teaching_mode.py for PySide6 GUI integration.

Workflow:
  1. RECORD: Enter teaching mode (zero torque), record motor positions via QTimer.
  2. STOP:   Exit teaching mode, restore control, save trajectory.
  3. PLAY:   Validate and stream MIT frames on a dedicated asyncio worker.
"""

import asyncio
import math
import time
import json
import sys
from pathlib import Path
from typing import Optional, List, TYPE_CHECKING

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QPushButton, QLabel, QSpinBox, QDoubleSpinBox,
    QFileDialog, QTextEdit, QProgressBar, QFrame,
    QSizePolicy, QGridLayout
)
from PySide6.QtCore import Qt, QTimer, Signal

from .i18n import tr
from .styles import COLORS
from .sdk_adapter import open_gui_servo, teaching_mode_blocks_motion, teaching_mode_state

# Add parent directory to path for SDK import
sys.path.insert(0, str(Path(__file__).parent.parent))
from common_imports import sdk, run_async

from .shared_data import FpsCounter

if TYPE_CHECKING:
    from .shared_data import SharedDataManager


# Motor group labels (same as teaching_mode.py)
MOTOR_LABELS = {
    "Pinky":  [0, 1, 2, 3],
    "Ring":   [4, 5, 6, 7],
    "Middle": [8, 9, 10, 11],
    "Index":  [12, 13, 14, 15],
    "Thumb":  [16, 17, 18, 19, 20],
}

# Import constants from constants.py
from .constants import REVO3_ULTRA_JOINT_COUNT

DEFAULT_RECORD_FREQ = 100    # Hz
DEFAULT_PLAYBACK_SPEED = 1.0
DEFAULT_LOOP_COUNT = 1
PLAYBACK_KP = 1.0
PLAYBACK_KD = 0.1
PLAYBACK_PREPOSITION_MIN_DURATION = 1.0
PLAYBACK_PREPOSITION_MAX_DURATION = 2.0
PLAYBACK_PREPOSITION_SPEED_DEG_S = 30.0
PLAYBACK_PREPOSITION_DT = 0.01
DEG_S_TO_RPM = 1.0 / 6.0


async def _send_all_mit_params(
    device,
    slave_id,
    kp,
    kd,
    positions,
    velocities,
    feedforward_currents,
):
    """Send one full-hand MIT frame using ServoSession or clean API."""
    if hasattr(device, "send_mit_params"):
        await device.send_mit_params(
            slave_id, kp, kd, positions, velocities, feedforward_currents
        )
    else:
        await device.set_all_mit_params(
            slave_id, kp, kd, positions, velocities, feedforward_currents
        )


def _get_motor_count(device=None):
    return getattr(device, "joint_count", None) or REVO3_ULTRA_JOINT_COUNT


def _feedback_positions(snapshot):
    if snapshot is None:
        return []
    return list(getattr(snapshot, "positions_deg", getattr(snapshot, "positions", [])))


# =============================================================================
# Trajectory Data (same as teaching_mode.py)
# =============================================================================

class Trajectory:
    """Stores a sequence of timestamped motor position snapshots."""

    def __init__(self):
        self.frames = []       # List of (timestamp_sec, positions[N])
        self.start_time = None

    def add_frame(self, positions):
        """Add a position snapshot with relative timestamp."""
        now = time.perf_counter()
        if self.start_time is None:
            self.start_time = now
        relative_t = now - self.start_time
        self.frames.append((relative_t, list(positions)))

    @property
    def duration(self):
        if not self.frames:
            return 0.0
        return self.frames[-1][0]

    @property
    def frame_count(self):
        return len(self.frames)

    def save(self, filepath):
        """Save trajectory to JSON file."""
        actual_motor_count = len(self.frames[0][1]) if self.frames else 0
        data = {
            "motor_count": actual_motor_count,
            "frame_count": len(self.frames),
            "duration_sec": self.duration,
            "frames": [
                {"t": t, "pos": [round(p, 2) for p in pos]}
                for t, pos in self.frames
            ],
        }
        with open(filepath, "w") as f:
            json.dump(data, f, indent=2)

    @staticmethod
    def load(filepath):
        """Load trajectory from JSON file."""
        with open(filepath, "r") as f:
            data = json.load(f)
        traj = Trajectory()
        traj.start_time = 0
        for frame in data["frames"]:
            traj.frames.append((frame["t"], frame["pos"]))
        return traj

    def summary_text(self):
        """Return trajectory summary as text lines."""
        if not self.frames:
            return "(empty trajectory)"
        lines = []
        lines.append(f"Frames: {self.frame_count}")
        lines.append(f"Duration: {self.duration:.2f}s")
        avg_freq = self.frame_count / self.duration if self.duration > 0 else 0
        lines.append(f"Avg frequency: {avg_freq:.1f} Hz")

        # Show position range per finger group
        all_pos = [pos for _, pos in self.frames]
        pos_len = len(all_pos[0]) if all_pos else 0
        groups = MOTOR_LABELS if pos_len == REVO3_ULTRA_JOINT_COUNT else {"Joints": range(pos_len)}
        for name, motor_ids in groups.items():
            valid_ids = [mid for mid in motor_ids if mid < pos_len]
            if not valid_ids:
                continue
            mins = [min(frame[mid] for frame in all_pos) for mid in valid_ids]
            maxs = [max(frame[mid] for frame in all_pos) for mid in valid_ids]
            ranges = [f"M{mid}:[{mn:.0f}°,{mx:.0f}°]" for mid, mn, mx in zip(valid_ids, mins, maxs)]
            lines.append(f"  {name:6s}: {', '.join(ranges)}")
        return "\n".join(lines)


# =============================================================================
# Teaching Mode Functions (adapted from teaching_mode.py)
# =============================================================================

def enter_teaching_mode(device, slave_id):
    """Enter teaching mode - hand becomes compliant (zero torque)."""
    # Set Impedance mode and zero stiffness
    run_async(lambda: device.set_teaching_mode(slave_id, True), raise_exception=True)


def exit_teaching_mode(device, slave_id, hold_positions=None):
    """Exit teaching mode and hold the requested posture."""
    async def _exit_and_hold():
        await device.set_teaching_mode(slave_id, False)
        count = _get_motor_count(device)
        if hold_positions is not None and count == REVO3_ULTRA_JOINT_COUNT:
            positions = list(hold_positions)[:count]
            kp = [PLAYBACK_KP] * len(positions)
            kd = [PLAYBACK_KD] * len(positions)
            zeros = [0.0] * len(positions)
            await _send_all_mit_params(device, slave_id, kp, kd, positions, zeros, zeros)

    run_async(_exit_and_hold, raise_exception=True)


# =============================================================================
# Teaching Panel Widget
# =============================================================================

class TeachingPanel(QWidget):
    """Teaching mode panel for recording and playing back hand trajectories."""

    sig_playback_progress = Signal(int, str)  # (frame_idx, status_text)
    operation_changed = Signal(bool)
    sig_playback_log = Signal(str)            # log message
    sig_playback_state = Signal(str)          # state changes

    # States
    STATE_IDLE = "idle"
    STATE_RECORDING = "recording"
    STATE_PLAYING = "playing"
    STATE_STOPPING = "stopping"
    STATE_RESTORE_FAILED = "restore_failed"

    def __init__(self):
        super().__init__()
        self.shared_data: Optional['SharedDataManager'] = None
        self._device = None
        self._slave_id = 1
        self._device_info = None

        self._state = self.STATE_IDLE
        self._trajectory: Optional[Trajectory] = None
        self._initial_positions: Optional[List[float]] = None

        # Recording state
        self._record_timer: Optional[QTimer] = None
        self._record_frame_count = 0
        self._last_recorded_sequence = None
        self._feedback_error_logged = False
        self._record_start_time = 0.0

        # Playback state
        self._playback_thread = None
        self.playback_commands = FpsCounter()
        self.can_start = None
        self._playback_running = False
        self._playback_frame_idx = 0
        self._collector_paused_for_playback = False

        # Connect signals for thread-safe UI updates
        self.sig_playback_progress.connect(self._update_playback_progress_ui)
        self.sig_playback_log.connect(self._log)
        self.sig_playback_state.connect(self._finish_playback)

        self._setup_ui()
        self.update_texts()

    @property
    def device(self):
        if self.shared_data and (
            self.shared_data.device is not self._device or self.shared_data.slave_id != self._slave_id
        ):
            return None
        return self._device

    @property
    def slave_id(self):
        return self._slave_id

    def _setup_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(12)
        layout.setContentsMargins(12, 12, 12, 12)
        self.setLayout(layout)

        # === Top: Controls ===
        controls_group = QGroupBox(tr("teaching_controls"))
        controls_layout = QGridLayout()
        controls_layout.setSpacing(8)
        controls_group.setLayout(controls_layout)

        # Row 0: Recording controls
        self.record_btn = QPushButton("🔴 " + tr("teaching_record"))
        self.record_btn.setMinimumHeight(40)
        self.record_btn.setStyleSheet("""
            QPushButton {
                font-size: 14px; font-weight: bold;
                background-color: #e74c3c; color: white;
                border-radius: 6px; padding: 8px 16px;
            }
            QPushButton:hover { background-color: #c0392b; }
            QPushButton:disabled { background-color: #95a5a6; }
        """)
        self.record_btn.clicked.connect(self._on_record)
        controls_layout.addWidget(self.record_btn, 0, 0)

        self.stop_btn = QPushButton("⏹ " + tr("teaching_stop"))
        self.stop_btn.setMinimumHeight(40)
        self.stop_btn.setStyleSheet("""
            QPushButton {
                font-size: 14px; font-weight: bold;
                background-color: #7f8c8d; color: white;
                border-radius: 6px; padding: 8px 16px;
            }
            QPushButton:hover { background-color: #636e72; }
            QPushButton:disabled { background-color: #95a5a6; }
        """)
        self.stop_btn.setEnabled(False)
        self.stop_btn.clicked.connect(self._on_stop)
        controls_layout.addWidget(self.stop_btn, 0, 1)

        self.play_btn = QPushButton("▶ " + tr("teaching_play"))
        self.play_btn.setMinimumHeight(40)
        self.play_btn.setStyleSheet("""
            QPushButton {
                font-size: 14px; font-weight: bold;
                background-color: #27ae60; color: white;
                border-radius: 6px; padding: 8px 16px;
            }
            QPushButton:hover { background-color: #219a52; }
            QPushButton:disabled { background-color: #95a5a6; }
        """)
        self.play_btn.setEnabled(False)
        self.play_btn.clicked.connect(self._on_play)
        controls_layout.addWidget(self.play_btn, 0, 2)

        # Row 1: Parameters
        param_layout = QHBoxLayout()

        param_layout.addWidget(QLabel(tr("teaching_record_freq")))
        self.freq_spin = QSpinBox()
        self.freq_spin.setRange(10, 500)
        self.freq_spin.setValue(DEFAULT_RECORD_FREQ)
        self.freq_spin.setSuffix(" Hz")
        self.freq_spin.setFixedWidth(100)
        param_layout.addWidget(self.freq_spin)

        param_layout.addSpacing(16)

        param_layout.addWidget(QLabel(tr("teaching_playback_speed")))
        self.speed_spin = QDoubleSpinBox()
        self.speed_spin.setRange(0.1, 5.0)
        self.speed_spin.setValue(DEFAULT_PLAYBACK_SPEED)
        self.speed_spin.setSingleStep(0.1)
        self.speed_spin.setSuffix("x")
        self.speed_spin.setFixedWidth(90)
        param_layout.addWidget(self.speed_spin)

        param_layout.addSpacing(16)

        param_layout.addWidget(QLabel(tr("teaching_loop_count")))
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(1, 100)
        self.loop_spin.setValue(DEFAULT_LOOP_COUNT)
        self.loop_spin.setFixedWidth(70)
        param_layout.addWidget(self.loop_spin)

        param_layout.addStretch()
        controls_layout.addLayout(param_layout, 1, 0, 1, 3)

        # Row 2: File operations
        file_layout = QHBoxLayout()

        self.save_btn = QPushButton("💾 " + tr("teaching_save"))
        self.save_btn.setEnabled(False)
        self.save_btn.clicked.connect(self._on_save)
        file_layout.addWidget(self.save_btn)

        self.load_btn = QPushButton("📂 " + tr("teaching_load"))
        self.load_btn.clicked.connect(self._on_load)
        file_layout.addWidget(self.load_btn)

        self.file_label = QLabel("")
        self.file_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-style: italic;")
        file_layout.addWidget(self.file_label)

        file_layout.addStretch()
        controls_layout.addLayout(file_layout, 2, 0, 1, 3)

        layout.addWidget(controls_group)

        # === Middle: Status ===
        status_group = QGroupBox(tr("teaching_status"))
        status_layout = QVBoxLayout()
        status_group.setLayout(status_layout)

        # State indicator
        state_row = QHBoxLayout()
        self.state_label = QLabel("⚪ " + tr("teaching_state_idle"))
        self.state_label.setStyleSheet("font-size: 14px; font-weight: bold;")
        state_row.addWidget(self.state_label)

        state_row.addStretch()

        self.frame_label = QLabel("")
        self.frame_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 12px;")
        state_row.addWidget(self.frame_label)

        status_layout.addLayout(state_row)

        # Progress bar (for playback)
        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet(f"""
            QProgressBar {{
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                text-align: center;
                height: 20px;
            }}
            QProgressBar::chunk {{
                background-color: {COLORS['primary']};
                border-radius: 3px;
            }}
        """)
        status_layout.addWidget(self.progress_bar)

        layout.addWidget(status_group)

        # === Bottom: Log & Trajectory Summary ===
        bottom_group = QGroupBox(tr("teaching_trajectory_info"))
        bottom_layout = QVBoxLayout()
        bottom_group.setLayout(bottom_layout)

        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(250)
        self.log_text.setStyleSheet(f"""
            QTextEdit {{
                background-color: #1e1e2e;
                color: #cdd6f4;
                font-family: 'Courier New';
                font-size: 12px;
                border: 1px solid {COLORS['border']};
                border-radius: 4px;
                padding: 8px;
            }}
        """)
        bottom_layout.addWidget(self.log_text)

        layout.addWidget(bottom_group, 1)

    def _log(self, msg):
        """Append a message to the log."""
        timestamp = time.strftime("%H:%M:%S")
        self.log_text.append(f"[{timestamp}] {msg}")
        # Auto-scroll to bottom
        scrollbar = self.log_text.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _update_playback_progress_ui(self, frame_idx, status_text):
        """Update progress bar and status label in UI thread."""
        self.progress_bar.setValue(frame_idx)
        self.frame_label.setText(status_text)

    # =========================================================================
    # Device Management
    # =========================================================================

    def set_device(self, device, slave_id, device_info, shared_data):
        """Called by MainWindow when device is connected."""
        if self._device is not None and (self._device is not device or self._slave_id != slave_id):
            self.clear_device()
        self._device = device
        self._slave_id = slave_id
        self._device_info = device_info
        self.shared_data = shared_data
        self._update_button_states()
        self._log("✅ Device connected")

    def is_active(self):
        # A failed restore must not prevent disconnecting an unreachable device.
        return self._state not in (self.STATE_IDLE, self.STATE_RESTORE_FAILED) or self._playback_running

    def clear_device(self):
        """Called by MainWindow when device is disconnected."""
        self._stop_all()
        self._collector_paused_for_playback = False
        self._device = None
        self._slave_id = 1
        self._device_info = None
        self.shared_data = None
        self._trajectory = None
        self._initial_positions = None
        self.file_label.setText("")
        self._update_button_states()

    # =========================================================================
    # State Management
    # =========================================================================

    def _set_state(self, state):
        """Update state and refresh UI."""
        self._state = state
        if state == self.STATE_IDLE:
            self.state_label.setText("⚪ " + tr("teaching_state_idle"))
            self.state_label.setStyleSheet("font-size: 14px; font-weight: bold;")
            self.progress_bar.setVisible(False)
        elif state == self.STATE_RECORDING:
            self.state_label.setText("🔴 " + tr("teaching_state_recording"))
            self.state_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #e74c3c;")
            self.progress_bar.setVisible(False)
        elif state == self.STATE_PLAYING:
            self.state_label.setText("▶ " + tr("teaching_state_playing"))
            self.state_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #27ae60;")
            self.progress_bar.setVisible(True)
        elif state == self.STATE_RESTORE_FAILED:
            self.state_label.setText(f"⚠ {tr('teaching_stop')} — retry")
            self.state_label.setStyleSheet("font-size: 14px; font-weight: bold; color: #e74c3c;")
        self._update_button_states()
        self.operation_changed.emit(self.is_active() or state == self.STATE_RESTORE_FAILED)

    def _update_button_states(self):
        """Enable/disable buttons based on state and device."""
        has_device = self.device is not None
        is_idle = self._state == self.STATE_IDLE and not self._playback_running
        has_trajectory = self._trajectory is not None and self._trajectory.frame_count >= 2

        self.record_btn.setEnabled(has_device and is_idle)
        self.stop_btn.setEnabled(has_device and self._state in (
            self.STATE_RECORDING, self.STATE_PLAYING, self.STATE_RESTORE_FAILED
        ))
        self.play_btn.setEnabled(has_device and is_idle and has_trajectory)
        self.save_btn.setEnabled(not self.is_active() and has_trajectory)
        self.load_btn.setEnabled(is_idle)
        self.freq_spin.setEnabled(is_idle)
        self.speed_spin.setEnabled(is_idle)
        self.loop_spin.setEnabled(is_idle)

    def _stop_all(self):
        """Stop any active recording or playback."""
        if hasattr(self, "_record_timer") and self._record_timer:
            self._record_timer.stop()
            self._record_timer = None

        if self._state == self.STATE_RECORDING and self.device:
            # Exit teaching mode and hold the last recorded posture.
            try:
                exit_teaching_mode(self._device, self._slave_id, self._get_last_recorded_positions())
            except Exception as e:
                print(f"[Teaching] Error exiting teaching mode: {e}")

        self._set_state(self.STATE_IDLE)

    # =========================================================================
    # Recording
    # =========================================================================

    def _on_record(self):
        """Start recording trajectory."""
        if self.can_start and not self.can_start():
            return
        if not self.device or not self.shared_data or self.is_active() or self._state != self.STATE_IDLE:
            return

        motor_count = _get_motor_count(self.device)
        buffer = self.shared_data.revo3_motor_buffer
        sequence = None
        # Save initial positions
        try:
            latest = None
            if buffer is not None:
                latest, sequence = buffer.peek_latest_with_sequence()
            positions = _feedback_positions(latest)
        except Exception as e:
            self._log(f"⚠ Failed to read initial positions: {e}")
            positions = []

        if len(positions) == motor_count and all(math.isfinite(position) for position in positions):
            self._initial_positions = positions
            pos_preview = " ".join(f"{position:.1f}" for position in positions[:5])
            self._log(f"Initial positions (M0-4): {pos_preview}")
        elif motor_count != REVO3_ULTRA_JOINT_COUNT:
            self._log(tr("compact_feedback_required"))
            return
        else:
            self._log("⚠ No motor data available, using zeros as initial")
            self._initial_positions = [0.0] * motor_count

        # Enter teaching mode
        self._log("Entering teaching mode (zero torque)...")
        try:
            enter_teaching_mode(self.device, self.slave_id)
        except Exception as e:
            self._log(f"❌ Failed to enter teaching mode: {e}")
            return

        self._log("✅ Teaching mode active — move fingers freely")

        # Initialize trajectory and recording
        self._trajectory = Trajectory()
        self._record_frame_count = 0
        self._last_recorded_sequence = sequence
        self._feedback_error_logged = False
        self._record_start_time = time.perf_counter()
        self.file_label.setText("[(Unsaved Trajectory)]")

        # Start recording timer
        interval_ms = max(1, int(1000 / self.freq_spin.value()))
        self._record_timer = QTimer()
        self._record_timer.timeout.connect(self._on_record_tick)
        self._record_timer.start(interval_ms)

        self._set_state(self.STATE_RECORDING)
        self._log(f"📝 Recording; checking for new feedback at {self.freq_spin.value()} Hz...")

    def _on_record_tick(self):
        """Called by timer to capture one frame."""
        self._capture_latest_record_frame()

    def _capture_latest_record_frame(self):
        """Capture the latest collector sample into the current trajectory."""
        if not self.device or not self.shared_data or not self.shared_data.revo3_motor_buffer:
            return None

        try:
            latest, sequence = self.shared_data.revo3_motor_buffer.peek_latest_with_sequence()
            if sequence == self._last_recorded_sequence:
                return None
            self._last_recorded_sequence = sequence
            positions = _feedback_positions(latest)
            if len(positions) != _get_motor_count(self.device) or not all(map(math.isfinite, positions)):
                return None
        except Exception as error:
            if not self._feedback_error_logged:
                self._log(f"Recording feedback unavailable: {error}")
                self._feedback_error_logged = True
            return None
        self._feedback_error_logged = False
        self._trajectory.add_frame(positions)
        self._record_frame_count += 1

        # Update UI every ~0.5 seconds
        elapsed = time.perf_counter() - self._record_start_time
        if self._record_frame_count % max(1, self.freq_spin.value() // 2) == 0:
            actual_freq = self._record_frame_count / elapsed if elapsed > 0 else 0
            pos_preview = " ".join([f"{positions[i]:.1f}" for i in range(min(5, len(positions)))])
            self.frame_label.setText(
                f"{self._record_frame_count} frames | {elapsed:.1f}s | {actual_freq:.0f}Hz | M0-4: {pos_preview}"
            )
        return positions

    def _get_last_recorded_positions(self):
        """Avoid driving back to an old posture when the final sample is unavailable."""
        if self.device and self.shared_data and self.shared_data.revo3_motor_buffer:
            try:
                latest = self.shared_data.revo3_motor_buffer.peek_latest()
                positions = _feedback_positions(latest)
                if len(positions) == _get_motor_count(self._device) and all(map(math.isfinite, positions)):
                    return positions
            except Exception as error:
                self._log(f"Hold skipped because final feedback is unavailable: {error}")
        return None

    def _finish_playback(self, state):
        self._resume_collector_after_playback()
        self._playback_running = False
        self._set_state(state)
        self.frame_label.clear()

    def _on_stop(self):
        """Stop recording or playback."""
        if self._state in (self.STATE_RECORDING, self.STATE_RESTORE_FAILED):
            retry = self._state == self.STATE_RESTORE_FAILED
            # Stop recording timer
            if self._record_timer:
                self._record_timer.stop()
                self._record_timer = None
            if not retry:
                self._capture_latest_record_frame()

            # Exit teaching mode
            self._log("Exiting teaching mode...")
            try:
                if not self.device:
                    raise RuntimeError("Device changed during recording")
                hold = None if retry else self._get_last_recorded_positions()
                exit_teaching_mode(self._device, self._slave_id, hold)
                self._log("✅ Teaching mode exited")
            except Exception as e:
                self._log(f"⚠ Error restoring control: {e}. Retry Stop or disconnect.")
                self._set_state(self.STATE_RESTORE_FAILED)
                return

            # Show summary
            if self._trajectory and self._trajectory.frame_count > 0:
                self._log(f"⏹ Recording stopped: {self._trajectory.frame_count} frames, "
                          f"{self._trajectory.duration:.2f}s")
                self._log(self._trajectory.summary_text())
            else:
                self._log("⏹ Recording stopped (no frames captured)")

        elif self._state == self.STATE_PLAYING:
            self._state = self.STATE_STOPPING
            self.stop_btn.setEnabled(False)
            self.state_label.setText(f"⏳ {tr('teaching_stop')}…")
            self._log(f"Playback stop requested at frame {self._playback_frame_idx}")
            return
        elif self._playback_running:
            return

        self._set_state(self.STATE_IDLE)
        self.frame_label.setText("")

    # =========================================================================
    # Playback
    # =========================================================================

    def _on_play(self):
        """Start trajectory playback."""
        if self.can_start and not self.can_start():
            return
        if not self.device or not self._trajectory or self._trajectory.frame_count < 2:
            return
        if self.is_active() or self._state != self.STATE_IDLE:
            return
        try:
            self._validate_trajectory(self._trajectory)
        except ValueError as error:
            self._log(f"❌ {error}")
            return

        speed = self.speed_spin.value()
        total_loops = self.loop_spin.value()

        self._log(f"▶ Playback: {self._trajectory.frame_count} frames, "
                 f"{self._trajectory.duration:.2f}s at {speed:.1f}x speed, "
                 f"{total_loops} loop(s)")

        self._pause_collector_for_playback()
        self._playback_frame_idx = 0
        # Start playback thread
        self._set_state(self.STATE_PLAYING)
        self.progress_bar.setRange(0, self._trajectory.frame_count)
        self.progress_bar.setValue(0)
        self._run_playback_thread(speed, total_loops)

    def _pause_collector_for_playback(self):
        if not self.shared_data or not self.shared_data.data_collector:
            return
        if self._collector_paused_for_playback:
            return
        try:
            if self.shared_data.pause_collector():
                self._collector_paused_for_playback = True
                self._log("DataCollector pause requested for playback")
        except Exception as e:
            self._log(f"DataCollector pause skipped: {e}")

    def _resume_collector_after_playback(self):
        if not self.shared_data or not self._collector_paused_for_playback:
            return
        try:
            if self.shared_data.resume_collector():
                self.sig_playback_log.emit("DataCollector resume requested")
        except Exception as e:
            self.sig_playback_log.emit(f"DataCollector resume skipped: {e}")
        finally:
            self._collector_paused_for_playback = False

    def _run_playback_thread(self, speed, total_loops):
        """Start trajectory playback in a dedicated background thread with a single Event Loop."""
        import asyncio
        import threading

        device = self.device
        slave_id = self.slave_id

        def thread_main():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)

            try:
                if self.device is device and self.slave_id == slave_id:
                    loop.run_until_complete(self._async_playback_loop(speed, total_loops))
            except (Exception, asyncio.CancelledError) as error:
                detail = str(error) or type(error).__name__
                self.sig_playback_log.emit(f"⚠ Playback failed at frame {self._playback_frame_idx}: {detail}")
            finally:
                loop.close()
                asyncio.set_event_loop(None)
                self.sig_playback_progress.emit(0, "")
                self.sig_playback_state.emit(self.STATE_IDLE)

        self._playback_thread = threading.Thread(target=thread_main)
        self._playback_thread.daemon = True
        self._playback_running = True
        try:
            self._playback_thread.start()
        except RuntimeError as error:
            self._finish_playback(self.STATE_IDLE)
            self._log(f"Playback worker failed to start: {error}")

    async def _async_playback_loop(self, speed, total_loops):
        device = self.device
        if not device or not self._trajectory or self._state != self.STATE_PLAYING:
            return
        frames = self._trajectory.frames
        slave_id = self.slave_id
        mock = getattr(device, "is_mock", False)
        config = await device.get_config_snapshot(slave_id) if mock else await device.hand.config.snapshot()
        if mock:
            self._check_playback_limits(config, _get_motor_count(device), frames, speed)
        if self._state != self.STATE_PLAYING or self.device is not device or self.slave_id != slave_id:
            return
        if teaching_mode_state(config) is None:
            # On legacy firmware the explicit disable replaces missing readback.
            if not mock:
                await self._check_playback_device(device, frames, speed, config)
            if self._state != self.STATE_PLAYING or self.device is not device:
                return
            await device.set_teaching_mode(slave_id, False)
            await asyncio.sleep(0.1)
            config = None
        if self._state != self.STATE_PLAYING or self.device is not device:
            self.sig_playback_log.emit("Playback stopped before motion")
            return
        if mock:
            for _ in range(total_loops):
                if self._state != self.STATE_PLAYING:
                    break
                await self._stream_timed_frames(device, frames, speed)
        elif _get_motor_count(device) == REVO3_ULTRA_JOINT_COUNT:
            hand = device.hand
            low, high = await self._check_playback_device(device, frames, speed, config)
            for _ in range(total_loops):
                if self._state != self.STATE_PLAYING:
                    break
                await self._preposition(hand, frames[0][1], low, high)
                if self._state != self.STATE_PLAYING:
                    break
                session = open_gui_servo(hand.motion, "gui.playback", command_timeout_ms=1000)
                try:
                    await self._stream_timed_frames(device, frames, speed, session)
                except (Exception, asyncio.CancelledError):
                    await self._stop_playback(hand)
                    raise
                finally:
                    session.close()
        else:
            await self._play_compact(device, frames, speed, total_loops, config)
        if self._state == self.STATE_PLAYING:
            self.sig_playback_log.emit("✅ Playback complete!")
        else:
            self.sig_playback_log.emit(f"Playback stopped at frame {self._playback_frame_idx}")

    @staticmethod
    def _playback_velocities(frames, index, speed):
        timestamp, positions = frames[index]
        next_time, next_positions = frames[index + 1]
        dt = max((next_time - timestamp) / speed, 0.001)
        velocities = [(b - a) / dt * DEG_S_TO_RPM for a, b in zip(positions, next_positions)]
        for joint, velocity in enumerate(velocities):
            if not -327.68 <= velocity <= 327.67:
                raise ValueError(
                    f"Frame {index + 1} J{joint} velocity exceeds the MIT range. Reduce playback speed."
                )
        return velocities

    async def _stream_timed_frames(self, device, frames, speed, session=None):
        """Preserve recorded timing and skip expired targets on the 21-axis hand."""
        count = _get_motor_count(device)
        zeros = [0.0] * count
        kp = [PLAYBACK_KP] * count
        kd = [PLAYBACK_KD] * count
        start = time.monotonic()
        index = 0
        target = frames[0][1]
        while index < len(frames) and self._state == self.STATE_PLAYING:
            elapsed = time.monotonic() - start
            remaining = frames[index][0] / speed - elapsed
            if remaining > 0:
                await asyncio.sleep(min(remaining, 0.02))
                if self._state != self.STATE_PLAYING:
                    break
                elapsed = time.monotonic() - start
                if elapsed < frames[index][0] / speed:
                    if session is not None:
                        await self._send_playback_mit(session, target, zeros, kp, kd, zeros)
                    continue
            while index + 1 < len(frames) and frames[index + 1][0] / speed <= elapsed:
                index += 1
            positions = frames[index][1]
            velocities = (self._playback_velocities(frames, index, speed)
                          if index + 1 < len(frames) else zeros)
            if session is None:
                await _send_all_mit_params(device, self.slave_id, kp, kd, positions, velocities, zeros)
                self.playback_commands.tick()
            else:
                await self._send_playback_mit(session, positions, velocities, kp, kd, zeros)
            target = positions
            index += 1
            self._playback_frame_idx = index
            self.sig_playback_progress.emit(index, f"Frame {index}/{len(frames)} | {elapsed:.1f}s")
        if session is not None and self._state != self.STATE_PLAYING:
            await self._send_playback_mit(session, target, zeros, zeros, zeros, zeros)

    async def _send_playback_mit(self, session, *args):
        await session.send_mit(*args)
        self.playback_commands.tick()

    async def _stop_playback(self, hand):
        try:
            try:
                await asyncio.wait_for(hand.motion.software_stop(), timeout=3.0)
            except Exception as error:
                self.sig_playback_log.emit(f"Software stop write failed: {error}. Checking readback.")
            config = await asyncio.wait_for(hand.config.snapshot(), timeout=3.0)
            if not config.software_stop_enabled:
                raise RuntimeError("The device reported software stop disabled")
            self.sig_playback_log.emit("Playback software stop confirmed")
        except Exception as error:
            detail = str(error) or type(error).__name__
            raise RuntimeError(
                f"Playback software stop not confirmed: {detail}. Use the independent stop path."
            ) from error

    def _check_playback_limits(self, config, count, frames, speed):
        low = config.joint_min_position_deg
        high = config.joint_max_position_deg
        if config.software_stop_enabled or teaching_mode_blocks_motion(config):
            raise RuntimeError(tr("compact_control_disabled"))
        if len(low) != count or len(high) != count or any(
            not math.isfinite(lo) or not math.isfinite(hi) or lo >= hi for lo, hi in zip(low, high)
        ):
            raise ValueError("Invalid device position limits")
        for index, (_, frame) in enumerate(frames):
            if len(frame) != count or any(not lo <= value <= hi for lo, value, hi in zip(low, frame, high)):
                raise ValueError(f"Trajectory frame {index} exceeds the device position limits")
        if count == REVO3_ULTRA_JOINT_COUNT:
            # Validate the actual velocity sent at the selected playback speed
            # before changing teaching mode or moving to the first posture.
            for index in range(len(frames) - 1):
                self._playback_velocities(frames, index, speed)
        return low, high

    async def _check_playback_device(self, device, frames, speed, config=None):
        hand = device.hand
        if config is None:
            config = await hand.config.snapshot()
        limits = self._check_playback_limits(config, _get_motor_count(device), frames, speed)
        if hasattr(hand.motion, "get_control_mode") and hasattr(sdk, "HandControlMode"):
            try:
                control_mode = await hand.motion.get_control_mode()
            except sdk.SdkError as error:
                # Older 21-axis firmware may explicitly reject the optional mode register.
                cause = error.low_level_cause or ""
                if (_get_motor_count(device) != REVO3_ULTRA_JOINT_COUNT
                        or error.code != sdk.SdkErrorCode.DeviceFault
                        or not cause.endswith(("device exception IllegalFunction",
                                               "device exception IllegalDataAddress"))):
                    raise
                self.sig_playback_log.emit("Firmware does not support control mode readback")
            else:
                if control_mode != sdk.HandControlMode.Mit:
                    raise RuntimeError("Playback requires MIT control mode")
        health = await hand.health.snapshot()
        safety_state = getattr(health, "safety_state", None)
        unsafe_states = tuple(
            getattr(sdk.SafetyState, name)
            for name in ("Faulted", "RecoveryRequired")
            if hasattr(sdk, "SafetyState") and hasattr(sdk.SafetyState, name)
        )
        if (
            health.system_state
            or health.error_code
            or health.faulted_motor_count
            or (safety_state is not None and safety_state in unsafe_states)
        ):
            raise RuntimeError("Device health reports an active fault")
        return limits

    async def _preposition(self, hand, first, low, high):
        count = len(low)
        initial = list(await hand.state.positions_deg())
        if len(initial) != count or any(not lo <= value <= hi for lo, value, hi in zip(low, initial, high)):
            raise ValueError("Initial feedback falls outside the device position limits")
        max_delta = max(abs(a - b) for a, b in zip(initial, first))
        duration = max(PLAYBACK_PREPOSITION_MIN_DURATION, max_delta / PLAYBACK_PREPOSITION_SPEED_DEG_S)
        if count == REVO3_ULTRA_JOINT_COUNT:
            duration = min(PLAYBACK_PREPOSITION_MAX_DURATION, duration)
        if self._state != self.STATE_PLAYING:
            return
        handle = None
        waiter = None
        try:
            handle = await hand.motion.move_to(first, duration=duration, dt=PLAYBACK_PREPOSITION_DT)
            waiter = asyncio.ensure_future(handle.wait(timeout=duration + 2.0))
            while not waiter.done():
                if self._state != self.STATE_PLAYING:
                    handle.cancel()
                    break
                await asyncio.wait((waiter,), timeout=0.05)
            state = await waiter
        except (Exception, asyncio.CancelledError) as error:
            if handle is not None:
                handle.cancel()
            if handle is not None or getattr(error, "operation_effect", None) != sdk.OperationEffect.NotApplied:
                await self._stop_playback(hand)
            raise
        finally:
            if waiter is not None:
                if not waiter.done():
                    waiter.cancel()
                await asyncio.gather(waiter, return_exceptions=True)
        if state in (sdk.OperationState.Pending, sdk.OperationState.Running):
            handle.cancel()
            await self._stop_playback(hand)
            raise RuntimeError("Playback start posture timed out; software stop is enabled")
        if state == sdk.OperationState.Indeterminate:
            await self._stop_playback(hand)
            raise RuntimeError("Playback start posture is unknown; software stop is enabled")
        error = handle.error if state == sdk.OperationState.Failed else None
        if state == sdk.OperationState.Failed and getattr(error, "operation_effect", None) != sdk.OperationEffect.NotApplied:
            await self._stop_playback(hand)
            raise error or RuntimeError("Playback start posture failed; software stop is enabled")
        if self._state != self.STATE_PLAYING:
            return
        if state != sdk.OperationState.Succeeded:
            raise error or RuntimeError("Unable to reach the playback start posture")

    async def _play_compact(self, device, frames, speed, total_loops, config=None):
        hand = device.hand
        low, high = await self._check_playback_device(device, frames, speed, config)
        count = _get_motor_count(device)
        zeros = [0.0] * count
        kp = [PLAYBACK_KP] * count
        kd = [PLAYBACK_KD] * count
        for _ in range(total_loops):
            if self._state != self.STATE_PLAYING:
                break
            first = frames[0][1]
            await self._preposition(hand, first, low, high)
            if self._state != self.STATE_PLAYING:
                return
            # A model-sized MIT frame can span several acknowledged Modbus writes.
            session = open_gui_servo(hand.motion, "gui.playback", command_timeout_ms=1000)
            target = first
            start = time.monotonic()
            try:
                for index, (timestamp, positions) in enumerate(frames):
                    while self._state == self.STATE_PLAYING:
                        remaining = timestamp / speed - (time.monotonic() - start)
                        if remaining <= 0:
                            break
                        await asyncio.sleep(min(remaining, 0.02))
                        if self._state != self.STATE_PLAYING:
                            break
                        # Hold only while waiting. A due frame replaces the old target.
                        if time.monotonic() - start < timestamp / speed:
                            await self._send_playback_mit(session, target, zeros, kp, kd, zeros)
                    if self._state != self.STATE_PLAYING:
                        break
                    # Preserve every compact frame without bursting after a late write.
                    now = time.monotonic()
                    if index + 1 < len(frames) and now - start >= frames[index + 1][0] / speed:
                        start = now - timestamp / speed
                    target = positions
                    await self._send_playback_mit(session, target, zeros, kp, kd, zeros)
                    self._playback_frame_idx = index + 1
                    self.sig_playback_progress.emit(index + 1, f"{index + 1}/{len(frames)}")
                if session.state != sdk.ServoSessionState.Active:
                    raise RuntimeError("Playback lost its servo session before the targets were cleared")
                await self._send_playback_mit(session, target, zeros, zeros, zeros, zeros)
            except (Exception, asyncio.CancelledError):
                await self._stop_playback(hand)
                raise
            finally:
                session.close()

    # =========================================================================
    # File Operations
    # =========================================================================

    def _on_save(self):
        """Save trajectory to file."""
        if not self._trajectory or self._trajectory.frame_count == 0:
            return

        filepath, _ = QFileDialog.getSaveFileName(
            self, tr("teaching_save_title"),
            f"trajectory_{int(time.time())}.json",
            "JSON Files (*.json)"
        )
        if filepath:
            try:
                self._trajectory.save(filepath)
                filename = Path(filepath).name
                self.file_label.setText(f"[{filename}]")
                self._log(f"💾 Saved: {filepath} ({self._trajectory.frame_count} frames, "
                         f"{self._trajectory.duration:.2f}s)")
            except Exception as e:
                self._log(f"❌ Save failed: {e}")

    def _on_load(self):
        """Load trajectory from file."""
        filepath, _ = QFileDialog.getOpenFileName(
            self, tr("teaching_load_title"),
            "",
            "JSON Files (*.json)"
        )
        if filepath:
            try:
                trajectory = Trajectory.load(filepath)
                self._validate_trajectory(trajectory)
                self._trajectory = trajectory
                filename = Path(filepath).name
                self.file_label.setText(f"[{filename}]")
                self._log(f"📂 Loaded: {filename}")
                self._log(self._trajectory.summary_text())
                self._update_button_states()
            except Exception as e:
                self._log(f"❌ Load failed: {e}")

    def _validate_trajectory(self, trajectory):
        if not trajectory.frames:
            raise ValueError("Trajectory contains no frames")
        count = _get_motor_count(self.device) if self.device else len(trajectory.frames[0][1])
        previous = -1.0
        speed = self.speed_spin.value()
        for timestamp, frame in trajectory.frames:
            if (type(timestamp) not in (int, float) or not math.isfinite(timestamp / speed)
                    or timestamp < 0 or timestamp <= previous):
                raise ValueError("Trajectory timestamps must be finite, nonnegative, and strictly increasing")
            if not isinstance(frame, list) or len(frame) != count or not all(
                type(value) in (float, int) and math.isfinite(value) for value in frame
            ):
                raise ValueError(f"Trajectory must have {count} finite joint values in every frame")
            previous = timestamp

    # =========================================================================
    # I18n
    # =========================================================================

    def update_texts(self):
        """Update all UI texts for language change."""
        # Buttons are updated via state; just re-apply current state text
        self._update_button_labels()

    def _update_button_labels(self):
        """Refresh button labels with current translations."""
        self.record_btn.setText("🔴 " + tr("teaching_record"))
        self.stop_btn.setText("⏹ " + tr("teaching_stop"))
        self.play_btn.setText("▶ " + tr("teaching_play"))
        self.save_btn.setText("💾 " + tr("teaching_save"))
        self.load_btn.setText("📂 " + tr("teaching_load"))
