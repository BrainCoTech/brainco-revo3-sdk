import asyncio

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QScrollArea, QFrame, QGroupBox, QComboBox, QCheckBox, QDoubleSpinBox, QSlider, QSpinBox
)
from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QPainter, QColor, QPen
from .i18n import tr
from .styles import COLORS
from .constants import REVO3_ULTRA_JOINT_COUNT, compact_joint_groups, compact_joint_label

import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from common_imports import sdk, run_async, logger
from .motor_control_panel_revo3 import run_async as submit_async

from .motor_control_panel_revo3 import (
    get_revo3_finger_names, get_revo3_finger_motors, MOTOR_JOINT_LABELS
)

# Parameter Type ID
MODE_JOINT_PROTECT = 1
MODE_POS_LIMITS = 2
MODE_SPEED_LIMITS = 3

PROTECTION_MIN_MA = 101
PROTECTION_MAX_MA = 600
PROTECTION_CURRENT_SETTLE_SECONDS = 0.1
PROTECTION_CURRENT_READ_ATTEMPTS = 3

PARAM_DEF = {
    MODE_POS_LIMITS: ("position_limits", -327.68, 327.67, "°"),
    MODE_SPEED_LIMITS: ("speed_limits", 0.0, 110.0, "rpm"),
    MODE_JOINT_PROTECT: ("joint_protect_current", PROTECTION_MIN_MA, PROTECTION_MAX_MA, "mA"),
}

class QRangeSlider(QWidget):
    rangeChanged = Signal(float, float)
    sliderReleased = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(24)
        self._min = 0.0
        self._max = 100.0
        self._low = 0.0
        self._high = 100.0
        self._handle_r = 7
        self._active = None
        self._drag_offset = 0

    def setRange(self, minimum, maximum):
        self._min = float(minimum)
        self._max = float(maximum)
        if self._low < self._min: self._low = self._min
        if self._high > self._max: self._high = self._max
        self.update()

    def setValues(self, low, high):
        self._low = max(self._min, min(low, self._max))
        self._high = max(self._min, min(high, self._max))
        if self._low > self._high: self._low, self._high = self._high, self._low
        self.update()

    def getValues(self):
        return self._low, self._high

    def _val_to_x(self, val):
        w = self.width() - 2 * self._handle_r
        if self._max == self._min: return self._handle_r
        return self._handle_r + int(w * (val - self._min) / (self._max - self._min))

    def _x_to_val(self, x):
        w = self.width() - 2 * self._handle_r
        if w <= 0: return self._min
        val = self._min + (x - self._handle_r) / w * (self._max - self._min)
        return max(self._min, min(self._max, val))

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        h = self.height()
        cy = h // 2

        # Track background
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#E0E0E0"))
        p.drawRoundedRect(self._handle_r, cy - 2, self.width() - 2*self._handle_r, 4, 2, 2)

        # Active track
        x1 = self._val_to_x(self._low)
        x2 = self._val_to_x(self._high)
        p.setBrush(QColor(COLORS.get("primary", "#4CAF50")))
        p.drawRoundedRect(x1, cy - 2, x2 - x1, 4, 2, 2)

        # Draw handles
        p.setBrush(QColor("#FFFFFF"))
        pen = QPen(QColor("#999999"))
        pen.setWidth(1)
        p.setPen(pen)

        p.drawEllipse(x1 - self._handle_r, cy - self._handle_r, self._handle_r*2, self._handle_r*2)
        p.drawEllipse(x2 - self._handle_r, cy - self._handle_r, self._handle_r*2, self._handle_r*2)

    def mousePressEvent(self, event):
        x = event.position().x()
        x1 = self._val_to_x(self._low)
        x2 = self._val_to_x(self._high)

        if abs(x - x1) < self._handle_r * 2 and abs(x - x2) < self._handle_r * 2:
            self._active = 'low' if abs(x - x1) < abs(x - x2) else 'high'
        elif abs(x - x1) < self._handle_r * 2:
            self._active = 'low'
        elif abs(x - x2) < self._handle_r * 2:
            self._active = 'high'
        elif x1 < x < x2:
            self._active = 'bar'
            self._drag_offset = x
        else:
            self._active = None

    def mouseMoveEvent(self, event):
        if not self._active: return
        x = event.position().x()
        if self._active == 'low':
            val = self._x_to_val(x)
            self._low = min(val, self._high)
            self.rangeChanged.emit(self._low, self._high)
        elif self._active == 'high':
            val = self._x_to_val(x)
            self._high = max(val, self._low)
            self.rangeChanged.emit(self._low, self._high)
        elif self._active == 'bar':
            dx = self._x_to_val(x) - self._x_to_val(self._drag_offset)
            span = self._high - self._low
            new_low = max(self._min, min(self._low + dx, self._max - span))
            new_high = new_low + span
            self._low, self._high = new_low, new_high
            self._drag_offset = x
            self.rangeChanged.emit(self._low, self._high)
        self.update()

    def mouseReleaseEvent(self, event):
        if self._active:
            self.sliderReleased.emit()
        self._active = None

class ConfigSlider(QWidget):
    """Slider and spinbox for a single motor setting"""
    def __init__(self, motor_id, set_callback, compact=False):
        super().__init__()
        self.motor_id = motor_id
        self.set_callback = set_callback
        self.compact = compact
        self.current_mode = MODE_POS_LIMITS
        self._slider_scale = 10.0
        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        joint = MOTOR_JOINT_LABELS.get(self.motor_id, "")
        label_text = f"M{self.motor_id:02d} {joint}" if joint else f"M{self.motor_id:02d}"
        if self.compact:
            label_text = f"J{self.motor_id}"
        self.id_label = QLabel(label_text)
        self.id_label.setFixedWidth(65)
        self.id_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        layout.addWidget(self.id_label)

        # Min spinbox
        self.spin_min = QDoubleSpinBox()
        self.spin_min.setFixedWidth(65)
        self.spin_min.setStyleSheet("font-size: 11px;")
        self.spin_min.editingFinished.connect(self._on_spin_changed)
        layout.addWidget(self.spin_min)

        # Range slider
        self.range_slider = QRangeSlider()
        self.range_slider.rangeChanged.connect(self._on_range_slider_changed)
        self.range_slider.sliderReleased.connect(self._on_range_slider_released)
        layout.addWidget(self.range_slider)

        # Single slider
        self.single_slider = QSlider(Qt.Horizontal)
        self.single_slider.valueChanged.connect(self._on_single_slider_value_changed)
        self.single_slider.sliderReleased.connect(self._on_single_slider_released)
        layout.addWidget(self.single_slider)

        # Max / Single spinbox
        self.spin_max = QDoubleSpinBox()
        self.spin_max.setFixedWidth(65)
        self.spin_max.setStyleSheet("font-size: 11px;")
        self.spin_max.editingFinished.connect(self._on_spin_changed)
        layout.addWidget(self.spin_max)

        self.update_mode(self.current_mode)

    def update_mode(self, mode_id):
        self.current_mode = mode_id
        _, min_val, max_val, suffix = PARAM_DEF[mode_id]

        position_limits = mode_id == MODE_POS_LIMITS
        read_only_limits = mode_id in (MODE_POS_LIMITS, MODE_SPEED_LIMITS)
        self._slider_scale = 1 if mode_id == MODE_JOINT_PROTECT else 10

        self.single_slider.setRange(int(min_val * self._slider_scale), int(max_val * self._slider_scale))
        self.range_slider.setRange(min_val, max_val)
        self.range_slider.setEnabled(not read_only_limits)

        for sp in [self.spin_min, self.spin_max]:
            sp.blockSignals(True)
            sp.setDecimals(2 if position_limits else 0)
            sp.setRange(min_val, max_val)
            sp.setReadOnly(read_only_limits)
            sp.setSuffix(f" {suffix}")
            sp.setSingleStep(1.0)
            sp.blockSignals(False)

        if mode_id == MODE_JOINT_PROTECT:
            self.set_value_silently(500.0)
            self.spin_min.hide()
            self.range_slider.hide()
            self.single_slider.show()
        else:
            self.spin_min.show()
            self.range_slider.show()
            self.single_slider.hide()

    def set_value_silently(self, max_val, min_val=0.0):
        # We pass max_val first to handle MODE_JOINT_PROTECT easily
        self.spin_min.blockSignals(True)
        self.spin_max.blockSignals(True)
        self.single_slider.blockSignals(True)
        self.range_slider.blockSignals(True)

        if self.current_mode == MODE_JOINT_PROTECT:
            self.spin_max.setValue(max_val)
            self.single_slider.setValue(int(max_val * self._slider_scale))
        else:
            self.spin_min.setValue(min_val)
            self.spin_max.setValue(max_val)
            self.range_slider.setValues(min_val, max_val)

        self.spin_min.blockSignals(False)
        self.spin_max.blockSignals(False)
        self.single_slider.blockSignals(False)
        self.range_slider.blockSignals(False)

    def _on_single_slider_value_changed(self, val):
        if not self.spin_max.signalsBlocked():
            self.spin_max.blockSignals(True)
            self.spin_max.setValue(val / self._slider_scale)
            self.spin_max.blockSignals(False)

    def _on_single_slider_released(self):
        val = self.single_slider.value() / self._slider_scale
        self.spin_max.blockSignals(True)
        self.spin_max.setValue(val)
        self.spin_max.blockSignals(False)
        self.set_callback(self.motor_id, self.current_mode, val, 0.0)

    def _on_range_slider_changed(self, low, high):
        self.spin_min.blockSignals(True)
        self.spin_max.blockSignals(True)
        self.spin_min.setValue(low)
        self.spin_max.setValue(high)
        self.spin_min.blockSignals(False)
        self.spin_max.blockSignals(False)

    def _on_range_slider_released(self):
        low, high = self.range_slider.getValues()
        self.set_callback(self.motor_id, self.current_mode, high, low)

    def _on_spin_changed(self):
        if self.current_mode == MODE_JOINT_PROTECT:
            val = self.spin_max.value()
            self.single_slider.blockSignals(True)
            self.single_slider.setValue(int(val * self._slider_scale))
            self.single_slider.blockSignals(False)
            self.set_callback(self.motor_id, self.current_mode, val, 0.0)
        else:
            low = self.spin_min.value()
            high = self.spin_max.value()
            if low > high:
                if self.sender() == self.spin_min:
                    low = high
                    self.spin_min.setValue(low)
                else:
                    high = low
                    self.spin_max.setValue(high)

            self.range_slider.blockSignals(True)
            self.range_slider.setValues(low, high)
            self.range_slider.blockSignals(False)
            self.set_callback(self.motor_id, self.current_mode, high, low)

class ConfigFingerGroup(QGroupBox):
    def __init__(self, name, motor_ids, set_callback, compact=False):
        super().__init__(name)
        self.motor_ids = motor_ids
        self.sliders = {}

        self.setStyleSheet(f"""
            QGroupBox {{
                font-weight: bold;
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                margin-top: 8px;
                padding: 12px 8px 8px 8px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: {COLORS['primary']};
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(6)

        for motor_id in motor_ids:
            slider = ConfigSlider(motor_id, set_callback, compact=compact)
            layout.addWidget(slider)
            self.sliders[motor_id] = slider

    def update_mode(self, mode):
        for s in self.sliders.values():
            s.update_mode(mode)


class Revo3MotorConfigPanel(QWidget):
    """Separate panel to configure Revo3 motor protection & limits"""
    config_read = Signal(object)
    refresh_finished = Signal(object, object, object)
    write_finished = Signal(object, object, object, object)

    def __init__(self):
        super().__init__()
        self.device = None
        self.slave_id = 1
        self.shared_data = None
        self.consecutive_failures = 0

        self.current_mode = MODE_POS_LIMITS
        self._parameters_ready = False
        self.finger_groups = {}
        self.all_sliders = {}
        self.joint_count = REVO3_ULTRA_JOINT_COUNT
        self._layout_key = None

        self.auto_refresh_timer = QTimer(self)
        self.auto_refresh_timer.timeout.connect(self._on_refresh_data)
        self.auto_refresh_timer.setInterval(3000)  # 3 seconds as requested

        self._setup_ui()
        self.refresh_finished.connect(self._finish_refresh)
        self.write_finished.connect(self._finish_write)
        self._reset_requests()

    def _reset_requests(self):
        self._refresh_token = self._write_token = None
        self.max_continuous_current_btn.setEnabled(True)

    def set_device(self, device, slave_id, device_info, protocol, shared_data=None):
        self._reset_requests()
        self.device = device
        self.slave_id = slave_id
        self.shared_data = shared_data
        self._show_current_write_result("")
        joint_layout = getattr(device, "joint_layout", None)
        self._configure_groups(joint_layout)
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        self.calib_current_btn.setEnabled(not compact)
        self.calib_current_spin.setEnabled(not compact)
        self.calib_current_btn.setToolTip(tr("compact_calibration_unverified") if compact else "")
        self.consecutive_failures = 0
        self._set_parameter_state(False)
        if self.auto_refresh_cb.isChecked() and self.isVisible():
            self.auto_refresh_timer.start()
        self._on_refresh_data()

    def clear_device(self):
        self._reset_requests()
        self.device = None
        self.consecutive_failures = 0
        self.auto_refresh_timer.stop()
        self._show_current_write_result("")
        self._set_parameter_state(False)

    def update_texts(self):
        if hasattr(self, "mode_combo"):
            for index in range(self.mode_combo.count()):
                mode_id = self.mode_combo.itemData(index)
                if mode_id in PARAM_DEF:
                    self.mode_combo.setItemText(index, tr(PARAM_DEF[mode_id][0]))
        if hasattr(self, "refresh_btn"):
            self.refresh_btn.setText(tr("read_parameters"))
        if hasattr(self, "auto_refresh_cb"):
            self.auto_refresh_cb.setText(tr("auto_refresh"))
        if hasattr(self, "all_joint_protect_current_label"):
            self.all_joint_protect_current_label.setText(tr("all_joint_protect_current"))
            self.max_continuous_current_spin.setToolTip(tr("all_joint_current_readback_hint"))
        for group in self.finger_groups.values():
            title_key = getattr(group, "_title_key", None)
            if title_key:
                group.setTitle(tr(title_key))
        if self.joint_count == 16:
            for joint, slider in self.all_sliders.items():
                slider.id_label.setText(compact_joint_label(joint, self.joint_count))

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # --- Top Control Bar ---
        top_bar = QHBoxLayout()
        top_bar.addWidget(QLabel("Parameter Type:"))

        self.mode_combo = QComboBox()
        for mode_id, data in PARAM_DEF.items():
            self.mode_combo.addItem(tr(data[0]), mode_id)
        self.mode_combo.setCurrentIndex(0) # Default to Position Limits
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        top_bar.addWidget(self.mode_combo)

        self.refresh_btn = QPushButton(tr("read_parameters"))
        self.refresh_btn.setFixedWidth(120)
        self.refresh_btn.clicked.connect(self._on_refresh_data)
        top_bar.addWidget(self.refresh_btn)

        self.auto_refresh_cb = QCheckBox(tr("auto_refresh"))
        self.auto_refresh_cb.setChecked(True)
        self.auto_refresh_cb.stateChanged.connect(self._on_auto_refresh_changed)
        top_bar.addWidget(self.auto_refresh_cb)

        top_bar.addStretch()
        layout.addLayout(top_bar)

        self.parameter_status = QLabel()
        self.parameter_status.setWordWrap(True)
        self.parameter_status.hide()
        layout.addWidget(self.parameter_status)

        self.current_write_status = QLabel()
        self.current_write_status.setWordWrap(True)
        self.current_write_status.hide()
        layout.addWidget(self.current_write_status)

        # --- 2x3 Grid layout for joints ---
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        grid = self._joint_grid = QGridLayout(container)
        grid.setSpacing(8)
        self._configure_groups(None)

        # Build 6th slot container (row 1, col 2)
        slot6_container = QWidget()
        slot6_layout = QVBoxLayout(slot6_container)
        slot6_layout.setContentsMargins(0, 0, 0, 0)
        slot6_layout.setSpacing(6)

        # Turbo Mode Group
        self.turbo_group = QGroupBox(tr("turbo_mode"))
        self.turbo_group.setStyleSheet(f"""
            QGroupBox {{
                font-weight: bold;
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                margin-top: 8px;
                padding: 12px 8px 8px 8px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: {COLORS['primary']};
            }}
        """)
        t_layout = QVBoxLayout(self.turbo_group)
        t_layout.setSpacing(8)

        turbo_row1 = QHBoxLayout()
        self.turbo_check = QCheckBox(tr("enable_turbo"))
        self.turbo_check.stateChanged.connect(self._on_turbo_changed)
        turbo_row1.addWidget(self.turbo_check)
        turbo_row1.addStretch()
        t_layout.addLayout(turbo_row1)

        turbo_row2 = QHBoxLayout()
        turbo_row2.setContentsMargins(0, 0, 0, 0)

        lbl_i = QLabel(tr("turbo_interval") + ":")
        lbl_i.setStyleSheet("font-size: 12px;")
        turbo_row2.addWidget(lbl_i)

        self.turbo_interval_spin = QSpinBox()
        self.turbo_interval_spin.setRange(0, 10000)
        self.turbo_interval_spin.setValue(1000)
        self.turbo_interval_spin.setFixedWidth(65)
        turbo_row2.addWidget(self.turbo_interval_spin)

        lbl_d = QLabel(tr("turbo_duration") + ":")
        lbl_d.setStyleSheet("font-size: 12px;")
        turbo_row2.addWidget(lbl_d)

        self.turbo_duration_spin = QSpinBox()
        self.turbo_duration_spin.setRange(0, 10000)
        self.turbo_duration_spin.setValue(500)
        self.turbo_duration_spin.setFixedWidth(65)
        turbo_row2.addWidget(self.turbo_duration_spin)

        self.turbo_apply_btn = QPushButton(tr("btn_apply"))
        self.turbo_apply_btn.setFixedWidth(50)
        self.turbo_apply_btn.clicked.connect(self._apply_turbo_config)
        turbo_row2.addWidget(self.turbo_apply_btn)

        turbo_row2.addStretch()
        t_layout.addLayout(turbo_row2)
        slot6_layout.addWidget(self.turbo_group)

        # Build Global Settings for the 6th slot (row 1, col 2)
        self.global_group = QGroupBox(tr("global_settings"))
        self.global_group.setStyleSheet(f"""
            QGroupBox {{
                font-weight: bold;
                border: 1px solid {COLORS['border']};
                border-radius: 6px;
                margin-top: 8px;
                padding: 16px 8px 12px 8px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                color: {COLORS['primary']};
            }}
        """)
        g_layout = QVBoxLayout(self.global_group)
        g_layout.setSpacing(12)

        def add_global_row(label, spin, btn, action):
            row_w = QHBoxLayout()
            row_w.setContentsMargins(0, 0, 0, 0)
            lbl = QLabel(label)
            lbl.setFixedWidth(160)
            lbl.setStyleSheet("font-size: 13px; font-weight: bold;")
            row_w.addWidget(lbl)
            spin.setFixedWidth(110)
            spin.setStyleSheet("font-size: 13px;")
            row_w.addWidget(spin)
            btn.setFixedWidth(60)
            btn.clicked.connect(action)
            row_w.addWidget(btn)
            row_w.addStretch()
            g_layout.addLayout(row_w)
            return lbl

        self.calib_current_spin = QDoubleSpinBox()
        self.calib_current_spin.setRange(0.0, 1024.0)
        self.calib_current_spin.setSingleStep(10.0)
        self.calib_current_spin.setSuffix(" mA")
        self.calib_current_spin.setDecimals(1)
        self.calib_current_btn = QPushButton(tr("btn_set"))
        add_global_row(tr("calibration_current"), self.calib_current_spin, self.calib_current_btn, self._on_set_calibration_current)

        self.max_continuous_current_spin = QDoubleSpinBox()
        self.max_continuous_current_spin.setRange(PROTECTION_MIN_MA, PROTECTION_MAX_MA)
        self.max_continuous_current_spin.setValue(500.0)
        self.max_continuous_current_spin.setSingleStep(1.0)
        self.max_continuous_current_spin.setSuffix(" mA")
        self.max_continuous_current_spin.setDecimals(0)
        self.max_continuous_current_spin.setToolTip(tr("all_joint_current_readback_hint"))
        self.max_continuous_current_btn = QPushButton(tr("btn_set"))
        self.all_joint_protect_current_label = add_global_row(
            tr("all_joint_protect_current"),
            self.max_continuous_current_spin,
            self.max_continuous_current_btn,
            self._on_set_all_joint_protect_current,
        )
        self.all_joint_protect_current_label.setWordWrap(True)

        g_layout.addStretch()
        slot6_layout.addWidget(self.global_group)
        slot6_layout.addStretch()
        grid.addWidget(slot6_container, 1, 2)

        for c in range(3):
            grid.setColumnStretch(c, 1)
        for r in range(2):
            grid.setRowStretch(r, 1)

        scroll.setWidget(container)
        layout.addWidget(scroll)

    def _configure_groups(self, layout):
        count = layout.joint_count if layout else REVO3_ULTRA_JOINT_COUNT
        compact = count != REVO3_ULTRA_JOINT_COUNT
        key = (layout.layout_id, count) if compact else ("Revo3Ultra21", count)
        if self._layout_key == key:
            return
        self._layout_key = key
        self.joint_count = count
        for group in self.finger_groups.values():
            self._joint_grid.removeWidget(group)
            group.deleteLater()
        self.finger_groups.clear()
        self.all_sliders.clear()
        if compact:
            groups = [
                (f"finger_{name}" if name else "compact_joints", tr(f"finger_{name}") if name else tr("compact_joints"), joints)
                for name, joints in compact_joint_groups(layout)
            ]
        else:
            mapping = get_revo3_finger_motors()
            groups = [(None, name, mapping[name]) for name in get_revo3_finger_names()]
        for index, (title_key, name, joints) in enumerate(groups):
            group = ConfigFingerGroup(name, joints, self._on_set_single_parameter, compact=compact)
            group._title_key = title_key
            group.update_mode(self.current_mode)
            self.finger_groups[name] = group
            self.all_sliders.update(group.sliders)
            if compact and count != 16:
                self._joint_grid.addWidget(group, 0, 0, 2, 2)
            else:
                self._joint_grid.addWidget(group, *divmod(index, 3))
        if count == 16:
            for slider in self.all_sliders.values():
                slider.id_label.setFixedWidth(86)
        self.update_texts()

    def _on_auto_refresh_changed(self, state):
        if state == Qt.Checked and self.device and self.isVisible():
            self.auto_refresh_timer.start()
        else:
            self.auto_refresh_timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        if self.device and self.auto_refresh_cb.isChecked():
            self._on_refresh_data()
            self.auto_refresh_timer.start()

    def hideEvent(self, event):
        self.auto_refresh_timer.stop()
        super().hideEvent(event)

    def _on_mode_changed(self, idx):
        self._set_parameter_state(False)
        self.current_mode = self.mode_combo.itemData(idx)
        for group in self.finger_groups.values():
            group.update_mode(self.current_mode)
        self._on_refresh_data()

    def _on_turbo_changed(self, state):
        if state == Qt.Checked:
            self.turbo_check.blockSignals(True)
            self.turbo_check.setChecked(False)
            self.turbo_check.blockSignals(False)
        print("[Config] Turbo mode API is not available in this Revo3-only build")

    def _apply_turbo_config(self):
        print("[Config] Turbo config API is not available in this Revo3-only build")

    def _on_set_calibration_current(self):
        if not self.device:
            return
        val = self.calib_current_spin.value()
        try:
            run_async(
                lambda: self.device.set_calibration_current(self.slave_id, val),
                raise_exception=True,
            )
            print(f"[Config] Calibration current set to {val} mA")
        except Exception as error:
            self.parameter_status.setText(str(error))
            self.parameter_status.setVisible(True)
            logger.warning("Calibration current write failed: %s", error)

    def _on_set_all_joint_protect_current(self):
        if self.device:
            self._write_and_confirm_protection_current(self.max_continuous_current_spin.value())

    def _on_set_single_parameter(self, motor_id, mode, val, sister_val):
        if self.device and self._parameters_ready and mode == MODE_JOINT_PROTECT:
            self._write_and_confirm_protection_current(val, joint=motor_id)

    def _show_current_write_result(self, message):
        self.current_write_status.setText(message)
        self.current_write_status.setVisible(bool(message))

    def _write_and_confirm_protection_current(self, current_ma, joint=None):
        device = self.device
        slave_id = self.slave_id
        if not (PROTECTION_MIN_MA <= current_ma <= PROTECTION_MAX_MA and float(current_ma).is_integer()):
            self._show_current_write_result(tr("invalid_protection_current"))
            return
        expected_ma = int(current_ma)
        if joint is None:
            joints = range(self.joint_count)
        elif joint in (self.joint_count - 2, self.joint_count - 1):
            joints = (self.joint_count - 2, self.joint_count - 1)
        else:
            joints = (joint,)
        target = (
            tr("all_joint_protect_current") if joint is None else f"J{joint} {tr('joint_protect_current')}"
        )

        if self._write_token is not None:
            return
        token = self._write_token = object()
        self._refresh_token = None
        self._set_parameter_state(False)
        self.max_continuous_current_btn.setEnabled(False)
        self._show_current_write_result("")
        count = self.joint_count

        async def write():
            if token is not self._write_token:
                return
            stage = "joint_current_write_failed"
            try:
                if joint is None:
                    await device.set_all_joint_protect_current(slave_id, expected_ma)
                else:
                    await device.set_joint_protect_current(slave_id, joint, expected_ma)
                if token is not self._write_token:
                    return
                stage = "joint_current_readback_failed"
                result = await self._read_back_protection_current(
                    device, slave_id, joints, expected_ma, joint is None, count, token
                )
            except Exception as error:
                self.write_finished.emit(token, (target, expected_ma), None, (stage, error))
            else:
                self.write_finished.emit(token, (target, expected_ma), result, None)

        submit_async(write)

    def _finish_write(self, token, request, result, failure):
        if token is not self._write_token:
            return
        self._write_token = None
        self.max_continuous_current_btn.setEnabled(True)
        target, expected_ma = request
        if failure:
            stage, error = failure
            self._set_parameter_state(False, str(error))
            self._show_current_write_result(tr(stage).format(target=target, error=error))
            logger.warning("Protection current for %s: %s", target, error)
            return
        config, differences = result
        try:
            self._apply_config_snapshot(config)
        except (AttributeError, ValueError, TypeError) as error:
            self._set_parameter_state(False, tr("parameter_refresh_failed"))
            self._show_current_write_result(tr("joint_current_readback_failed").format(target=target, error=error))
            return
        if differences:
            actual = ", ".join(f"J{index}={value:g} mA" for index, value in differences)
            self._show_current_write_result(
                tr("joint_current_readback_mismatch").format(target=target, expected=expected_ma, actual=actual)
            )
            logger.warning("Protection current for %s: expected %s mA, read %s", target, expected_ma, actual)
        else:
            self._show_current_write_result(tr("joint_current_confirmed").format(target=target, value=expected_ma))
            logger.info("Protection current for %s confirmed at %s mA", target, expected_ma)

    async def _read_back_protection_current(self, device, slave_id, joints, expected_ma, wait_before_read, count, token):
        for attempt in range(PROTECTION_CURRENT_READ_ATTEMPTS):
            if wait_before_read or attempt:
                await asyncio.sleep(PROTECTION_CURRENT_SETTLE_SECONDS)
            if token is not self._write_token:
                return None
            config = await device.get_config_snapshot(slave_id)
            values = config.joint_protect_current_ma
            if len(values) != count:
                raise ValueError(f"Expected {count} joint protection current values")
            differences = [(index, values[index]) for index in joints if values[index] != expected_ma]
            if not differences:
                break
        return config, differences

    def _set_parameter_state(self, ready, message=""):
        self._parameters_ready = ready
        for slider in self.all_sliders.values():
            slider.setEnabled(ready)
        self.parameter_status.setText(message)
        self.parameter_status.setVisible(bool(message))

    def _on_refresh_data(self):
        device = self.device
        if not device:
            return
        if self.shared_data and not self.shared_data.is_running:
            return

        if self._refresh_token is not None or self._write_token is not None:
            return
        token = self._refresh_token = object()
        slave_id = self.slave_id

        async def refresh():
            if token is not self._refresh_token:
                return
            try:
                config = await device.get_config_snapshot(slave_id)
            except Exception as error:
                self.refresh_finished.emit(token, None, error)
            else:
                self.refresh_finished.emit(token, config, None)

        submit_async(refresh)

    def _finish_refresh(self, token, config, error):
        if token is not self._refresh_token:
            return
        self._refresh_token = None
        if error is None:
            try:
                self._apply_config_snapshot(config)
                return
            except (AttributeError, ValueError, TypeError) as exc:
                error = exc
        self._set_parameter_state(False, tr("parameter_refresh_failed"))
        self.consecutive_failures += 1
        logger.warning("[MotorConfig] Refresh failed (%s consecutive): %s", self.consecutive_failures, error)

    def _apply_config_snapshot(self, config):
        message = ""
        count = self.joint_count
        if hasattr(self, "config_read"):
            self.config_read.emit(config)
        if self.current_mode == MODE_JOINT_PROTECT:
            if not hasattr(config, "joint_protect_current_ma"):
                self._set_parameter_state(False, tr("joint_protect_sdk_required"))
                return
            values = list(config.joint_protect_current_ma)
            if len(values) != count:
                raise ValueError(f"Expected {count} joint protection current values")
            outside_range = [
                f"J{joint}={value:g} mA"
                for joint, value in enumerate(values)
                if not PROTECTION_MIN_MA <= value <= PROTECTION_MAX_MA
            ]
            if outside_range:
                message = tr("current_readback_outside_range").format(
                    values=", ".join(outside_range),
                    min_ma=PROTECTION_MIN_MA, max_ma=PROTECTION_MAX_MA,
                )
            for joint, value in enumerate(values):
                if joint in self.all_sliders:
                    self.all_sliders[joint].set_value_silently(value)
        elif self.current_mode == MODE_POS_LIMITS:
            message = tr("position_limits_read_only")
            min_pos = list(config.joint_min_position_deg)
            max_pos = list(config.joint_max_position_deg)
            if len(min_pos) != count or len(max_pos) != count:
                raise ValueError(f"Expected {count} joint position limits")
            for i in self.all_sliders:
                self.all_sliders[i].set_value_silently(max_pos[i], min_pos[i])
        elif self.current_mode == MODE_SPEED_LIMITS:
            if not getattr(config, "speed_limits_available", True):
                self._set_parameter_state(False, tr("speed_limits_unavailable"))
                return
            min_spd = list(config.joint_min_speed_rpm)
            max_spd = list(config.joint_max_speed_rpm)
            if len(min_spd) != count or len(max_spd) != count:
                raise ValueError(f"Expected {count} joint speed limits")
            for i in self.all_sliders:
                self.all_sliders[i].set_value_silently(max_spd[i], min_spd[i])

        self.consecutive_failures = 0
        self._set_parameter_state(True, message)
