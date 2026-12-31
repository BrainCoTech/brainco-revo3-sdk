"""Motor control for Revo3 joint layouts.

Joint IDs follow the connected device layout:
  - Position: degrees (float)
  - Velocity: float
  - Current: mA (float)
  - MIT: impedance control (position + velocity + current + Kp + Kd per motor)

Layout: mode selector switches between motor-level control views.
"""

import asyncio
import inspect
import math
import sys
import threading
import time
from pathlib import Path
from typing import Optional, TYPE_CHECKING
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGroupBox,
    QSlider, QDoubleSpinBox, QSpinBox, QPushButton, QLabel, QComboBox, QGridLayout, QMenu,
    QFrame, QSizePolicy, QScrollArea, QStackedWidget, QDialog
)
from PySide6.QtCore import Qt, QTimer, Signal, QSignalBlocker

from .i18n import tr
from .styles import COLORS, is_dark_mode

# Add parent directory to path for SDK import
sys.path.insert(0, str(Path(__file__).parent.parent))
from common_imports import sdk, logger
from utils import enum_name

from .shared_data import FpsCounter

if TYPE_CHECKING:
    from .shared_data import SharedDataManager

# Import constants from constants.py
from .constants import (
    MOTOR_PROTECTION_FAULT_MASK, REVO3_ULTRA_JOINT_COUNT,
    compact_joint_groups, compact_joint_label, joint_id_label,
)
from .gesture_dance import run_gesture_dance, supports_gesture_dance
from .sdk_adapter import device_has_touch_hardware, teaching_mode_state
from .system_config_panel import TeachingModeButton

REVO3_FINGER_COUNT = 5
SERVO_DRAG_INTERVAL_MS = 15
SERVO_DRAG_DEFAULT_KP = 2.0
SERVO_DRAG_DEFAULT_KD = 0.25
SERVO_DRAG_DEFAULT_VEL_CAP_RPM = 60.0
SERVO_DRAG_FILTER_MODE = 0
SERVO_DRAG_OMEGA = 35.0
SERVO_DRAG_IDLE_TIMEOUT_MS = 300
SERVO_DRAG_KEEPALIVE_MS = 100
COLLISION_UI_FAST_POLL_MS = 50
COLLISION_UI_IDLE_POLL_MS = 500
COLLISION_GUI_CACHE_MS = 80
COLLISION_GUI_AUTO_CLEAR_MS = 1000
COLLISION_GUI_DEFAULT_POSITION_ERROR_DEG = 25.0
COLLISION_GUI_DEFAULT_CURRENT_MA = 500.0
MOTOR_ERROR_DEBUG_LOG_INTERVAL_S = 1.0
FINGER_STATE_LOG_INTERVAL_S = 1.0
GUI_STALL_BLOCK_CONSECUTIVE_SAMPLES = 3
COLLISION_SOURCE_ITEMS = [
    ("collision_src_hardware", "HardwareOnly"),
    ("collision_src_hybrid", "Hybrid"),
    ("collision_src_software", "SoftwareOnly"),
]
COLLISION_STRATEGY_ITEMS = [
    ("collision_strat_softstop", "SoftStop"),
    ("collision_strat_zeroforce", "ZeroForce"),
    ("collision_strat_holdactual", "HoldActualPosition"),
]

# Finger -> motor_id mapping (top-to-bottom order per finger)
REVO3_FINGER_MOTORS = {
    "Thumb":  [18, 17, 16, 19, 20],  # 5 DOF (top-down: 18,17,16 + differential 19,20)
    "Index":  [15, 14, 13, 12],      # 4 DOF (top-down)
    "Middle": [11, 10, 9, 8],        # 4 DOF (top-down)
    "Ring":   [7, 6, 5, 4],          # 4 DOF (top-down)
    "Pinky":  [3, 2, 1, 0],          # 4 DOF (top-down)
}

MOTOR_FAULT_BITS = {
    0: "Over Current",
    1: "Over Voltage",
    2: "Under Voltage",
    3: "Over Temp",
    4: "Current Surge",
    5: "Calibration Failed",
    8: "Stall",
}
MOTOR_NON_FAULT_STATUS_BITS = {9, 11}
MOTOR_OVER_TEMPERATURE_FAULT_MASK = 1 << 3
MOTOR_DIAGNOSTIC_FAULT_MASK = MOTOR_PROTECTION_FAULT_MASK | MOTOR_OVER_TEMPERATURE_FAULT_MASK

FINGER_STATE_STYLE_OK = "color: white; background-color: #27ae60; border-radius: 3px; font-size: 11px; font-weight: bold; padding: 2px 6px;"
FINGER_STATE_STYLE_STALL = "color: #1f2933; background-color: #facc15; border-radius: 3px; font-size: 11px; font-weight: bold; padding: 2px 6px;"
FINGER_STATE_STYLE_GUARD = "color: white; background-color: #8b5cf6; border-radius: 3px; font-size: 11px; font-weight: bold; padding: 2px 6px;"
FINGER_STATE_STYLE_COLLISION = "color: white; background-color: #dc2626; border-radius: 3px; font-size: 11px; font-weight: bold; padding: 2px 6px;"
FINGER_STATE_STYLE_ERROR = "color: white; background-color: #f97316; border-radius: 3px; font-size: 11px; font-weight: bold; padding: 2px 6px;"
DIAG_COLOR_OK = "#27ae60"
DIAG_COLOR_STALL = "#facc15"
DIAG_COLOR_GUARD = "#8b5cf6"
DIAG_COLOR_WARN = "#f97316"
DIAG_COLOR_ERROR = "#dc2626"

def decode_motor_fault_code(err_val) -> list:
    """Decode a motor fault-code bitmask into fault names."""
    if err_val == 0:
        return []
    errs = []
    for bit, name in MOTOR_FAULT_BITS.items():
        if (err_val & (1 << bit)) != 0:
            errs.append(name)
    # Check for unknown bits
    known_bits = set(MOTOR_FAULT_BITS) | MOTOR_NON_FAULT_STATUS_BITS
    known_mask = sum(1 << bit for bit in known_bits)
    if (err_val & ~known_mask) != 0:
        errs.append(f"Unknown(0x{err_val:04X})")
    return errs

def build_finger_state_text(motor_ids, active_joints=None, blocked_joints=None, online=None, temps=None, errors=None, dragging_joints=None, is_connected=True, *, compact=False):
    if not is_connected:
        return "", "background-color: transparent;", ""
    active_joints = active_joints or set()
    blocked_joints = blocked_joints or set()
    dragging_joints = dragging_joints or set()
    errors = errors or []

    dragging = []
    collisions = []
    stall_guards = []
    stalls = []
    other_errors = []
    offline = []
    details = []

    for mid in motor_ids:
        label = joint_id_label(mid, compact)
        if mid in dragging_joints:
            dragging.append(label)
            details.append(f"{label}: Dragging")

        if mid in active_joints:
            collisions.append(label)
            details.append(f"{label}: Collision")
        if mid in blocked_joints:
            stall_guards.append(label)
            details.append(f"{label}: Stall guard")

        if online is not None and (online & (1 << mid)) == 0:
            offline.append(label)
            details.append(f"{label}: Offline")

        err_val = errors[mid] if mid < len(errors) else 0
        err_names = decode_motor_fault_code(err_val)
        if "Stall" in err_names:
            stalls.append(label)
            details.append(f"{label}: Stall")
        remaining_errors = [name for name in err_names if name != "Stall"]
        if remaining_errors:
            other_errors.append(label)
            details.append(f"{label}: {' + '.join(remaining_errors)}")

    parts = []
    if dragging:
        parts.append("Drag: " + ", ".join(dragging))
    if collisions:
        parts.append("Collision: " + ", ".join(collisions))
    if stall_guards:
        parts.append("Stall guard: " + ", ".join(stall_guards))
    if stalls:
        parts.append("Stall: " + ", ".join(stalls))
    if other_errors:
        parts.append("Error: " + ", ".join(other_errors))
    if offline:
        parts.append("Offline: " + ", ".join(offline))

    if not parts:
        return "OK", FINGER_STATE_STYLE_OK, "OK"
    if collisions:
        style = FINGER_STATE_STYLE_COLLISION
    elif stalls:
        style = FINGER_STATE_STYLE_STALL
    elif stall_guards:
        style = FINGER_STATE_STYLE_GUARD
    elif other_errors or offline:
        style = FINGER_STATE_STYLE_ERROR
    else:
        style = FINGER_STATE_STYLE_OK
    return " | ".join(parts), style, "\n".join(details)

def _format_motor_labels(motor_ids):
    return ", ".join(f"M{mid:02d}" for mid in sorted(motor_ids))

def motor_diag_style(color, text_color="white"):
    return f"color: {text_color}; background-color: {color}; border-radius: 3px; font-size: 9px; padding: 1px;"

def has_motor_over_temperature(errors, joint_count):
    """Use firmware fault feedback rather than a GUI temperature threshold."""
    return any(error & MOTOR_OVER_TEMPERATURE_FAULT_MASK
               for error in (errors or [])[:joint_count])


def motor_diag_color_and_text(temp, err_val, collision_active=False, stall_guard_active=False):
    if collision_active:
        return DIAG_COLOR_ERROR, "white", "!", ["Collision"]
    if stall_guard_active:
        return DIAG_COLOR_GUARD, "white", "G", ["Stall Guard"]
    err_names = decode_motor_fault_code(err_val)
    if err_names:
        if "Stall" in err_names:
            return DIAG_COLOR_STALL, "#1f2933", "⚠", err_names
        return DIAG_COLOR_WARN, "white", "⚠", err_names
    return DIAG_COLOR_OK, "white", f"{int(temp)}°", err_names

REVO3_FINGER_NAMES = ["Thumb", "Index", "Middle", "Ring", "Pinky"]

def get_revo3_finger_names():
    """Get active finger names based on protocol."""
    return ["Thumb", "Index", "Middle", "Ring", "Pinky"]

def get_revo3_finger_motors():
    """Get active finger-motor mapping based on protocol."""
    return REVO3_FINGER_MOTORS

def get_revo3_motor_count():
    """Get motor/joint count based on protocol."""
    return REVO3_ULTRA_JOINT_COUNT

# Control modes
MODE_POSITION = 0
MODE_CURRENT = 1
MODE_IMPEDANCE = 2
MODE_DAMPING = 3
MODE_MIT = 4
MODE_TRAJECTORY = 5

# Initial UI position ranges, aligned with the SDK defaults.
# These values do not write device configuration.
# Specification thumb MCP/PIP/DIP map to logical J16/J17/J18 respectively.
MOTOR_POSITION_RANGES = {
    # Pinky: [0]=Abd, [1]=MCP, [2]=PIP, [3]=DIP
    0:  (-30.0, 10.0),   # Pinky Abduction
    1:  (-5.0, 90.0),     # Pinky MCP
    2:  (-8.0, 91.0),     # Pinky PIP
    3:  (-18.0, 91.0),     # Pinky DIP
    # Ring: [4]=Abd, [5]=MCP, [6]=PIP, [7]=DIP
    4:  (-25.0, 20.0),   # Ring Abduction
    5:  (-5.0, 90.0),     # Ring MCP
    6:  (-8.0, 91.0),     # Ring PIP
    7:  (-18.0, 91.0),     # Ring DIP
    # Middle: [8]=Abd, [9]=MCP, [10]=PIP, [11]=DIP
    8:  (-20.0, 25.0),   # Middle Abduction
    9:  (-5.0, 90.0),     # Middle MCP
    10: (-8.0, 91.0),     # Middle PIP
    11: (-18.0, 91.0),     # Middle DIP
    # Index: [12]=Abd, [13]=MCP, [14]=PIP, [15]=DIP
    12: (-10.0, 30.0),   # Index Abduction
    13: (-5.0, 90.0),     # Index MCP
    14: (-8.0, 91.0),     # Index PIP
    15: (-18.0, 91.0),     # Index DIP
    # Thumb: [16]=CMC-Flex, [17]=MCP, [18]=IP, [19]=CMC-Abd(diff), [20]=CMC-Rot
    16: (-4.0, 76.0),     # Thumb base flexion
    17: (-15.0, 89.0),   # Thumb MCP (specification PIP)
    18: (-9.0, 100.0),   # Thumb IP (specification DIP)
    19: (0.0, 110.0),    # Thumb CMC Abduction (differential)
    20: (0.0, 106.0),     # Thumb CMC Rotation
}

# Joint labels for display (motor_id -> label)
MOTOR_JOINT_LABELS = {
    0: "Abd", 1: "MCP", 2: "PIP", 3: "DIP",       # Pinky
    4: "Abd", 5: "MCP", 6: "PIP", 7: "DIP",       # Ring
    8: "Abd", 9: "MCP", 10: "PIP", 11: "DIP",     # Middle
    12: "Abd", 13: "MCP", 14: "PIP", 15: "DIP",   # Index
    16: "Flex", 17: "MCP", 18: "IP",                # Thumb
    19: "Abd", 20: "Rot",                          # Thumb CMC (diff)
}

def get_motor_position_range(motor_id):
    """Get position range for a specific motor based on product joint specs."""
    return MOTOR_POSITION_RANGES.get(motor_id, (-90.0, 90.0))

# Joint type classification: flexion joints participate in open/close,
# abduction/rotation/wrist joints stay neutral.
# "flexion" joints: MCP, PIP, DIP, IP, Flex
# "neutral" joints: Abd, Rot, Wrist
FLEXION_MOTOR_IDS = {
    1, 2, 3,          # Pinky MCP, PIP, DIP
    5, 6, 7,          # Ring MCP, PIP, DIP
    9, 10, 11,        # Middle MCP, PIP, DIP
    13, 14, 15,       # Index MCP, PIP, DIP
    16, 17, 18,       # Thumb CMC Flex, MCP, IP
}

def get_motor_open_position(motor_id):
    """Get 'open hand' target for a motor. Flexion → 0°, others → 0° (neutral)."""
    return 0.0

def get_motor_close_position(motor_id):
    """Get 'close hand' target for a motor. Flexion → max range, others → 0° (neutral)."""
    if motor_id in FLEXION_MOTOR_IDS:
        _, max_pos = get_motor_position_range(motor_id)
        return max_pos
    return 0.0  # Abduction, rotation, wrist → neutral

# Value ranges per mode (user-facing, used as default; position mode overrides per motor)
MODE_RANGES = {
    MODE_POSITION:  (-30.0, 110.0, 1.0, "°"),  # envelope of all motor ranges
    MODE_TRAJECTORY:(-30.0, 110.0, 1.0, "°"),  # same as position
    MODE_CURRENT:   (0.0, 600.0, 1.0, "mA"),
    MODE_IMPEDANCE: (0.0, 10.0, 0.1, ""),    # impedance coefficient (Kp), 0~10.0
    MODE_DAMPING:   (0.0, 10.0, 0.1, ""),    # damping coefficient (Kd), 0~10.0
}

# MIT parameter ranges (position uses per-motor range via get_motor_position_range)
MIT_POS_RANGE = (-30.0, 110.0, 1.0)  # envelope range for UI default
MIT_VEL_RANGE = (0.0, 110.0, 1.0)
MIT_CUR_RANGE = (0.0, 600.0, 1.0)
MIT_KP_RANGE = (0.0, 5.0, 0.1)
MIT_KD_RANGE = (0.0, 5.0, 0.1)

def enum_display_name(value) -> str:
    return (enum_name(value) or "--") if value is not None else "--"


def touch_layout_display_name(device) -> str:
    layout = getattr(getattr(getattr(device, "hand", None), "touch", None), "layout", None)
    modules = list(getattr(layout, "modules", []) or [])
    if not modules:
        return "--"
    layout_ids = sorted({str(getattr(module, "layout_id", "")) for module in modules})
    layout_ids = [layout_id for layout_id in layout_ids if layout_id]
    if not layout_ids:
        return "--"
    if len(layout_ids) == 1:
        return layout_ids[0]
    return f"{layout_ids[0]} (+{len(layout_ids) - 1})"


class DeviceInfoPanel(QWidget):
    """Device info summary panel for the empty grid slot."""
    def __init__(self):
        super().__init__()
        vl = QVBoxLayout()
        vl.setContentsMargins(4, 8, 4, 4)
        vl.setSpacing(12)
        self.setLayout(vl)

        self.group_dev = QGroupBox(tr("device_info"))
        self.group_motor = QGroupBox(tr("motor_status_info"))

        is_dark = is_dark_mode()
        bg_dev = "#2d3748" if is_dark else "#f8f9fa"
        bg_motor = "#2d3748" if is_dark else "#fdfbf7"
        text_color = "#ecf0f1" if is_dark else "#2c3e50"

        style_dev = f"""
            QGroupBox {{
                font-weight: bold;
                background-color: {bg_dev};
                border: 2px solid #5D9CEC;
                border-radius: 6px;
                margin-top: 8px;
                padding: 10px 8px 8px 8px;
                color: {text_color};
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
                background-color: transparent;
                color: #5D9CEC;
                font-size: 14px;
            }}
            QLabel {{ font-size: 14px; color: {text_color}; }}
        """
        self.group_dev.setStyleSheet(style_dev)
        style_motor = style_dev.replace("#5D9CEC", "#e67e22").replace(bg_dev, bg_motor)
        self.group_motor.setStyleSheet(style_motor)
        self._info_values = {
            "model": "--",
            "hw": "--",
            "fw": "--",
            "sn": "--",
            "sku": "--",
            "touch_layout": "--",
        }
        self.joint_count = REVO3_ULTRA_JOINT_COUNT

        # Device info UI
        l_dev = QVBoxLayout()
        self.lbl_type = QLabel(f"{tr('model')}: --")
        self.lbl_hw = QLabel(f"{tr('hw')}: --")
        self.lbl_fw = QLabel(f"{tr('fw')}: --")
        self.lbl_sn = QLabel(f"{tr('sn')}: --")
        self.lbl_sku = QLabel(f"{tr('sku')}: --")
        self.lbl_touch_layout = QLabel(f"{tr('touch_layout_label')}: --")
        self.lbl_touch_layout.hide()
        self.lbl_online = QLabel(f"{tr('online')}: --")
        for lbl in [
            self.lbl_type,
            self.lbl_hw,
            self.lbl_fw,
            self.lbl_sn,
            self.lbl_sku,
            self.lbl_touch_layout,
            self.lbl_online,
        ]:
            l_dev.addWidget(lbl)
        self.group_dev.setLayout(l_dev)

        # Motor status UI
        l_motor = QVBoxLayout()
        self.lbl_temp = QLabel(f"{tr('temp')}: --")
        self.lbl_temp.setToolTip(tr("drive_temperature_tooltip"))
        self.lbl_errors = QLabel(f"{tr('error_nodes')}: --")
        self.lbl_last_update = QLabel("")
        self.lbl_last_update.setStyleSheet("color: #999; font-size: 10px;")
        for lbl in [self.lbl_temp, self.lbl_errors, self.lbl_last_update]:
            l_motor.addWidget(lbl)
        self.group_motor.setLayout(l_motor)

        vl.addWidget(self.group_dev)
        vl.addWidget(self.group_motor)
        vl.addStretch()

    def update_info(
        self,
        hw=None,
        fw=None,
        sn=None,
        online=None,
        temps=None,
        errors=None,
        model=None,
        sku=None,
        touch_layout=None,
    ):
        """Update all device info labels."""
        import time
        if model is not None:
            self._info_values["model"] = enum_display_name(model)
        if hw is not None:
            self._info_values["hw"] = hw
        if fw is not None:
            self._info_values["fw"] = fw
        if sn is not None:
            self._info_values["sn"] = sn if sn else "(empty)"
        if sku is not None:
            self._info_values["sku"] = enum_display_name(sku)
        if touch_layout is not None:
            self._info_values["touch_layout"] = touch_layout
        self._refresh_static_info_labels()
        if online is not None:
            total = self.joint_count
            cnt = (online & ((1 << total) - 1)).bit_count()
            offline = [joint_id_label(i, total != REVO3_ULTRA_JOINT_COUNT)
                       for i in range(total) if not (online & (1 << i))]
            if offline:
                self.lbl_online.setText(f"{tr('online')}: ⚠ {cnt}/{total}")
                self.lbl_online.setToolTip(f"{tr('offline')}: {', '.join(offline)}")
                self.lbl_online.setStyleSheet("color: #e74c3c; font-weight: bold;")
            else:
                self.lbl_online.setText(f"{tr('online')}: ✅ {cnt}/{total}")
                self.lbl_online.setToolTip("")
                self.lbl_online.setStyleSheet("")
        if temps is not None and len(temps) >= self.joint_count:
            max_t = max(temps[:self.joint_count])
            max_i = temps[:self.joint_count].index(max_t)
            color = "#e74c3c" if has_motor_over_temperature(errors, self.joint_count) else ""
            joint = joint_id_label(max_i, self.joint_count != REVO3_ULTRA_JOINT_COUNT)
            self.lbl_temp.setText(f"{tr('temp')}: {int(max_t)}°C {tr('max_temp')} ({joint})")
            self.lbl_temp.setStyleSheet(f"color: {color};" if color else "")
        if errors is not None:
            err_count = sum(bool(e & MOTOR_DIAGNOSTIC_FAULT_MASK) for e in errors[:self.joint_count])
            if err_count:
                self.lbl_errors.setText(f"{tr('error_nodes')}: ❌ {err_count}")
                self.lbl_errors.setStyleSheet("color: #e74c3c; font-weight: bold;")
            else:
                self.lbl_errors.setText(f"{tr('error_nodes')}: ✅ {tr('no_errors')}")
                self.lbl_errors.setStyleSheet(f"color: {COLORS['primary']};")
        self.lbl_last_update.setText(f"Updated: {time.strftime('%H:%M:%S')}")

    def clear_info(self):
        """Reset all labels."""
        self.lbl_touch_layout.hide()
        for lbl in [
            self.lbl_type,
            self.lbl_hw,
            self.lbl_fw,
            self.lbl_sn,
            self.lbl_sku,
            self.lbl_touch_layout,
            self.lbl_online,
            self.lbl_temp,
            self.lbl_errors,
        ]:
            lbl.setText(lbl.text().split(':')[0] + ": --")
            lbl.setStyleSheet("")
        self._info_values = {key: "--" for key in self._info_values}
        self._refresh_static_info_labels()
        self.lbl_last_update.setText("")

    def _refresh_static_info_labels(self):
        self.lbl_type.setText(f"{tr('model')}: {self._info_values['model']}")
        self.lbl_hw.setText(f"{tr('hw')}: {self._info_values['hw']}")
        self.lbl_fw.setText(f"{tr('fw')}: {self._info_values['fw']}")
        self.lbl_sn.setText(f"{tr('sn')}: {self._info_values['sn']}")
        self.lbl_sku.setText(f"{tr('sku')}: {self._info_values['sku']}")
        self.lbl_touch_layout.setText(f"{tr('touch_layout_label')}: {self._info_values['touch_layout']}")

    def update_texts(self):
        self.group_dev.setTitle(tr("device_info"))
        self.group_motor.setTitle(tr("motor_status_info"))
        self.lbl_temp.setToolTip(tr("drive_temperature_tooltip"))
        self._refresh_static_info_labels()
        # Simplistic approach: if not connected, just reset format, else it updates automatically on next poll
        if "⚠" not in self.lbl_online.text() and "✅" not in self.lbl_online.text():
            self.lbl_online.setText(f"{tr('online')}: --")
        if "max" not in self.lbl_temp.text() and "最高" not in self.lbl_temp.text():
            self.lbl_temp.setText(f"{tr('temp')}: --")
        if "❌" not in self.lbl_errors.text() and "✅" not in self.lbl_errors.text():
            self.lbl_errors.setText(f"{tr('error_nodes')}: --")


class _GuiAsyncRunner:
    """Runs GUI SDK coroutines on one persistent background event loop."""

    def __init__(self):
        self._loop = None
        self._thread = None
        self._ready = threading.Event()
        self._lock = threading.Lock()

    def submit(self, coro_fn):
        self._ensure_started()

        async def _wrapper():
            try:
                result = coro_fn()
                if inspect.isawaitable(result):
                    return await result
                return result
            except Exception as e:
                print(f"[GUI Async Task] Warning/Error: {str(e)}")
                return None

        return asyncio.run_coroutine_threadsafe(_wrapper(), self._loop)

    def _ensure_started(self):
        with self._lock:
            if self._thread and self._thread.is_alive() and self._loop:
                return
            self._ready.clear()
            self._thread = threading.Thread(target=self._run_loop, daemon=True)
            self._thread.start()
        self._ready.wait(timeout=2.0)

    def _run_loop(self):
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        self._ready.set()
        loop.run_forever()


_gui_async_runner = _GuiAsyncRunner()
_gui_control_runner = _GuiAsyncRunner()


def run_async(coro_fn):
    """Run an SDK coroutine from Qt callbacks without blocking the GUI thread."""
    return _gui_async_runner.submit(coro_fn)


def run_control_async(coro_fn):
    """Run latency-sensitive control coroutines on a dedicated event loop."""
    return _gui_control_runner.submit(coro_fn)


# ============================================================================
# Motor Slider (shared by Position/Current modes)
# ============================================================================

class Revo3MotorSlider(QWidget):
    """Single motor control: slider + spinbox + status label"""

    def __init__(self, motor_id, send_callback):
        super().__init__()
        self.motor_id = motor_id
        self.send_callback = send_callback
        self.run_callback = None
        self.position_limits = None
        self.current_limit_ma = None
        self._slider_scale = 10
        self.live_update = True
        self.current_mode = MODE_POSITION # 默认是位置模式

        # 轨迹限频控制 (80ms 间隔 / 12.5Hz 刷新率，支持尾部补偿与瞬时物理打断)
        self._last_traj_send_time = 0.0
        self._traj_pending_value = None
        self._traj_throttle_timer = QTimer()
        self._traj_throttle_timer.setSingleShot(True)
        self._traj_throttle_timer.timeout.connect(self._on_traj_throttle_timeout)

        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.setLayout(layout)

        joint = MOTOR_JOINT_LABELS.get(self.motor_id, "")
        label_text = f"M{self.motor_id:02d} {joint}" if joint else f"M{self.motor_id:02d}"
        self.id_label = QLabel(label_text)
        self.id_label.setFixedWidth(60)
        self.id_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        layout.addWidget(self.id_label)

        self.diag_label = QLabel("")
        self.diag_label.setFixedWidth(55)
        self.diag_label.setAlignment(Qt.AlignCenter)
        self.diag_label.setStyleSheet("font-size: 11px; border-radius: 3px;")
        layout.addWidget(self.diag_label)

        min_pos, max_pos = get_motor_position_range(self.motor_id)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(int(min_pos * self._slider_scale), int(max_pos * self._slider_scale))
        self.slider.setTracking(True)
        self.slider.setValue(0)
        self.slider.valueChanged.connect(self._on_slider_changed)
        self.slider.sliderMoved.connect(self._on_slider_moved)
        self.slider.sliderReleased.connect(self._on_slider_released)
        self.slider.sliderPressed.connect(self._on_slider_pressed)
        layout.addWidget(self.slider, 1)

        self.spin = QDoubleSpinBox()
        self.spin.setRange(min_pos, max_pos)
        self.spin.setDecimals(1)
        self.spin.setSingleStep(1.0)
        self.spin.setFixedWidth(85)
        self.spin.valueChanged.connect(self._on_spin_changed)
        self.spin.editingFinished.connect(self._on_spin_editing_finished)
        layout.addWidget(self.spin)

        self.run_btn = QPushButton("▶")
        self.run_btn.setFixedWidth(24)
        self.run_btn.setStyleSheet("font-size: 10px; font-weight: bold; padding: 2px;")
        self.run_btn.setToolTip("Run Trajectory")
        self.run_btn.clicked.connect(self._on_run_clicked)
        self.run_btn.hide()
        layout.addWidget(self.run_btn)

        self.status_label = QLabel("--")
        self.status_label.setFixedWidth(55)
        self.status_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status_label.setStyleSheet(f"color: {COLORS['primary']}; font-size: 11px;")
        layout.addWidget(self.status_label)

    def set_mode_range(self, min_val, max_val, step, mode=None):
        if mode != self.current_mode:
            self._traj_throttle_timer.stop()
            self._traj_pending_value = None
        if mode is not None:
            self.current_mode = mode
        if mode == MODE_POSITION or mode == MODE_TRAJECTORY:
            min_val, max_val = self.position_limits or get_motor_position_range(self.motor_id)
        elif mode == MODE_CURRENT and self.current_limit_ma is not None:
            max_val, step = self.current_limit_ma, 1.0
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self._slider_scale = 1 if max_val > 1000 else 10
        self.slider.setRange(math.ceil(min_val * self._slider_scale), math.floor(max_val * self._slider_scale))
        self.slider.setValue(0)
        self.spin.setRange(min_val, max_val)
        self.spin.setSingleStep(step)
        self.spin.setSuffix(" mA" if mode == MODE_CURRENT else "")
        self.spin.setValue(0.0)
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)

    def _on_slider_changed(self, value):
        float_val = value / self._slider_scale
        self.spin.blockSignals(True)
        self.spin.setValue(float_val)
        self.spin.blockSignals(False)

        if self.current_mode == MODE_TRAJECTORY:
            import time
            now = time.time()
            interval = 0.08 # 80ms interval (12.5Hz) for physical following
            self._traj_pending_value = float_val
            if now - self._last_traj_send_time >= interval:
                self._send_pending_trajectory()
            else:
                rem = interval - (now - self._last_traj_send_time)
                self._traj_throttle_timer.start(int(rem * 1000))
        else:
            if self.live_update and not (self.current_mode == MODE_POSITION and self.slider.isSliderDown()):
                self.send_callback(self.motor_id, float_val)

    def _on_slider_moved(self, value):
        if self.current_mode != MODE_POSITION or not hasattr(self.send_callback, "__self__"):
            return
        owner = self.send_callback.__self__
        float_val = value / self._slider_scale
        if self.motor_id in getattr(owner, "_servo_drag_blocked_until_release", set()):
            return
        collision_active = getattr(owner, "_collision_active", [])
        if self.motor_id < len(collision_active) and collision_active[self.motor_id]:
            return
        if hasattr(owner, "_start_servo_drag") and self.motor_id not in getattr(owner, "_active_servo_drags", set()):
            owner._start_servo_drag(self.motor_id, float_val)
        if hasattr(owner, "_update_servo_drag_target"):
            owner._update_servo_drag_target(self.motor_id, float_val)

    def _on_spin_changed(self, value):
        self.slider.blockSignals(True)
        self.slider.setValue(int(value * self._slider_scale))
        self.slider.blockSignals(False)

        if self.current_mode == MODE_TRAJECTORY:
            import time
            now = time.time()
            interval = 0.08
            self._traj_pending_value = value
            if now - self._last_traj_send_time >= interval:
                self._send_pending_trajectory()
            else:
                rem = interval - (now - self._last_traj_send_time)
                self._traj_throttle_timer.start(int(rem * 1000))
        else:
            if self.live_update:
                self.send_callback(self.motor_id, value)

    def _send_pending_trajectory(self):
        if self.current_mode == MODE_TRAJECTORY and self._traj_pending_value is not None:
            import time
            self._last_traj_send_time = time.time()
            val = self._traj_pending_value
            self._traj_pending_value = None
            self._traj_throttle_timer.stop()
            if self.run_callback:
                self.run_callback(self.motor_id, val)

    def _on_traj_throttle_timeout(self):
        self._send_pending_trajectory()

    def _on_run_clicked(self):
        if self.run_callback:
            self.run_callback(self.motor_id, self.spin.value())

    def _on_slider_pressed(self):
        if self.current_mode == MODE_POSITION and hasattr(self.send_callback, "__self__"):
            owner = self.send_callback.__self__
            collision_active = getattr(owner, "_collision_active", [])
            if (
                self.motor_id in getattr(owner, "_servo_drag_blocked_until_release", set())
                or self.motor_id < len(collision_active) and collision_active[self.motor_id]
            ):
                return
            if hasattr(owner, "_start_servo_drag"):
                owner._start_servo_drag(self.motor_id, self.spin.value())

    def _on_slider_released(self):
        slider_value = self.slider.value() / self._slider_scale
        self.spin.blockSignals(True)
        self.spin.setValue(slider_value)
        self.spin.blockSignals(False)
        if self.current_mode == MODE_POSITION and hasattr(self.send_callback, "__self__"):
            owner = self.send_callback.__self__
            was_blocked = self.motor_id in getattr(owner, "_servo_drag_blocked_until_release", set())
            collision_active = getattr(owner, "_collision_active", [])
            is_collision_active = self.motor_id < len(collision_active) and collision_active[self.motor_id]
            if hasattr(owner, "_release_servo_drag_block"):
                owner._release_servo_drag_block(self.motor_id)
            if was_blocked or is_collision_active:
                if was_blocked and hasattr(owner, "_end_servo_drag_control_priority"):
                    owner._end_servo_drag_control_priority()
                if hasattr(owner, "_update_collision_status_label"):
                    owner._update_collision_status_label()
                if hasattr(owner, "_update_finger_collision_state"):
                    owner._update_finger_collision_state()
                if hasattr(owner, "_update_motor_diagnostic_badges"):
                    owner._update_motor_diagnostic_badges()
                return
            if hasattr(owner, "_stop_servo_drag") and self.motor_id in getattr(owner, "_active_servo_drags", set()):
                owner._stop_servo_drag(self.motor_id, slider_value)
                return

        # Force a terminal absolute target update on mouse release
        if self.current_mode == MODE_TRAJECTORY and self.run_callback:
            self._traj_throttle_timer.stop()
            self._traj_pending_value = None
            self.run_callback(self.motor_id, slider_value)

    def _on_spin_editing_finished(self):
        if self.current_mode == MODE_POSITION and hasattr(self.send_callback, "__self__"):
            owner = self.send_callback.__self__
            was_blocked = self.motor_id in getattr(owner, "_servo_drag_blocked_until_release", set())
            collision_active = getattr(owner, "_collision_active", [])
            is_collision_active = self.motor_id < len(collision_active) and collision_active[self.motor_id]
            if hasattr(owner, "_release_servo_drag_block"):
                owner._release_servo_drag_block(self.motor_id)
            if was_blocked or is_collision_active:
                if was_blocked and hasattr(owner, "_end_servo_drag_control_priority"):
                    owner._end_servo_drag_control_priority()
                if hasattr(owner, "_update_collision_status_label"):
                    owner._update_collision_status_label()
                if hasattr(owner, "_update_finger_collision_state"):
                    owner._update_finger_collision_state()
                if hasattr(owner, "_update_motor_diagnostic_badges"):
                    owner._update_motor_diagnostic_badges()
                return
            if hasattr(owner, "_stop_servo_drag") and self.motor_id in getattr(owner, "_active_servo_drags", set()):
                owner._stop_servo_drag(self.motor_id, self.spin.value())
                return

        if self.current_mode == MODE_TRAJECTORY and self.run_callback:
            self._traj_throttle_timer.stop()
            self._traj_pending_value = None
            self.run_callback(self.motor_id, self.spin.value())

    def update_diagnostics(self, temp, is_online, err_val=0, collision_active=False, stall_guard_active=False):
        if not is_online:
            self.diag_label.setText("OFF")
            self.diag_label.setStyleSheet(motor_diag_style(DIAG_COLOR_WARN))
            self.diag_label.setToolTip('<span style="font-size:14px;">Offline</span>')
        else:
            color, text_color, text, real_errs = motor_diag_color_and_text(temp, err_val, collision_active, stall_guard_active)
            self.diag_label.setText(text)
            self.diag_label.setStyleSheet(motor_diag_style(color, text_color))

            if not real_errs:
                self.diag_label.setToolTip(
                    f'<span style="font-size:14px;">{tr("drive_temperature")}: {temp}°C'
                    f'<br/>{tr("drive_temperature_tooltip")}</span>'
                )
            else:
                err_text = ', '.join(real_errs)
                self.diag_label.setToolTip(
                    f'<span style="font-size:14px;">{tr("drive_temperature")}: {temp}°C'
                    f'<br/>⚠ {err_text}<br/>{tr("drive_temperature_tooltip")}</span>'
                )

    def set_value_silent(self, value):
        self.slider.blockSignals(True)
        self.spin.blockSignals(True)
        self.slider.setValue(int(value * self._slider_scale))
        self.spin.setValue(value)
        self.slider.blockSignals(False)
        self.spin.blockSignals(False)

    def update_status(self, value):
        self.status_label.setText(f"{value:.1f}")


# ============================================================================
# Finger Group (shared by Position/Current modes)
# ============================================================================

class FingerGroup(QGroupBox):
    """A finger group containing multiple motor sliders"""

    def __init__(self, finger_name, motor_ids, send_callback, finger_action_callback=None):
        super().__init__(finger_name)
        self.finger_name = finger_name
        self.motor_ids = motor_ids
        self.motor_sliders = {}
        self.finger_action_callback = finger_action_callback
        self.run_finger_callback = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(8, 16, 8, 8)
        self.setLayout(layout)

        # Header row with Open/Close buttons
        header = QHBoxLayout()
        header.setSpacing(4)
        self.open_btn = QPushButton(tr("btn_open"))
        self.open_btn.setFixedHeight(32)
        self.open_btn.setStyleSheet("font-size: 13px; font-weight: bold; padding: 4px 14px; min-width: 60px;")
        self.open_btn.clicked.connect(self._on_open)
        header.addWidget(self.open_btn)
        self.close_btn = QPushButton(tr("btn_close"))
        self.close_btn.setFixedHeight(32)
        self.close_btn.setStyleSheet("font-size: 13px; font-weight: bold; padding: 4px 14px; min-width: 60px;")
        self.close_btn.clicked.connect(self._on_close)
        header.addWidget(self.close_btn)

        self.run_finger_btn = QPushButton(tr("btn_run_finger"))
        self.run_finger_btn.setFixedHeight(32)
        self.run_finger_btn.setStyleSheet("font-size: 13px; font-weight: bold; padding: 4px 10px;")
        self.run_finger_btn.clicked.connect(self._on_run_finger)
        self.run_finger_btn.hide()
        header.addWidget(self.run_finger_btn)

        header.addStretch()
        self.state_label = QLabel("OK")
        self.state_label.setAlignment(Qt.AlignCenter)
        self.state_label.setFixedHeight(22)
        self.state_label.setMinimumWidth(80)
        self.state_label.setStyleSheet(FINGER_STATE_STYLE_OK)
        header.addWidget(self.state_label)
        layout.addLayout(header)

        for mid in motor_ids:
            slider = Revo3MotorSlider(mid, send_callback)
            self.motor_sliders[mid] = slider
            layout.addWidget(slider)

    def _on_open(self):
        if self.finger_action_callback:
            self.finger_action_callback(self.finger_name, "open")

    def _on_close(self):
        if self.finger_action_callback:
            self.finger_action_callback(self.finger_name, "close")

    def _on_run_finger(self):
        if self.run_finger_callback:
            targets = {mid: slider.spin.value() for mid, slider in self.motor_sliders.items()}
            self.run_finger_callback(self.finger_name, targets)

    def set_mode_range(self, min_val, max_val, step, mode=None):
        for slider in self.motor_sliders.values():
            slider.set_mode_range(min_val, max_val, step, mode)
        # Show Open/Close only in Position mode
        visible = (mode == MODE_POSITION) if mode is not None else True
        self.open_btn.setVisible(visible)
        self.close_btn.setVisible(visible)

    def update_motor_status(self, motor_id, value):
        if motor_id in self.motor_sliders:
            self.motor_sliders[motor_id].update_status(value)

    def update_state(self, active_joints=None, blocked_joints=None, online=None, temps=None, errors=None, dragging_joints=None, is_connected=True, *, compact=False):
        text, style, tooltip = build_finger_state_text(
            self.motor_ids, active_joints, blocked_joints, online, temps, errors, dragging_joints, is_connected,
            compact=compact,
        )
        self.state_label.setText(text)
        self.state_label.setStyleSheet(style)
        self.state_label.setToolTip(tooltip)

    def set_all_values(self, value):
        for slider in self.motor_sliders.values():
            slider.set_value_silent(value)
            slider._on_spin_changed(value)


    def update_texts(self):
        self.open_btn.setText(tr("btn_open"))
        self.close_btn.setText(tr("btn_close"))
        self.run_finger_btn.setText(tr("btn_run_finger"))

# ============================================================================
# MIT Motor Row (per motor: position + velocity + current + Kp + Kd)
# ============================================================================

class MitMotorRow(QWidget):
    """Single motor MIT control: 5 spinboxes in a row"""

    def __init__(self, motor_id, send_callback):
        super().__init__()
        self.motor_id = motor_id
        self.send_callback = send_callback
        self._setup_ui()

    def _setup_ui(self):
        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        self.setLayout(layout)

        joint = MOTOR_JOINT_LABELS.get(self.motor_id, "")
        label_text = f"M{self.motor_id:02d} {joint}" if joint else f"M{self.motor_id:02d}"
        self.id_label = QLabel(label_text)
        self.id_label.setFixedWidth(60)
        self.id_label.setStyleSheet("font-size: 11px; font-weight: bold;")
        layout.addWidget(self.id_label)

        self.diag_label = QLabel("")
        self.diag_label.setFixedWidth(26)
        self.diag_label.setAlignment(Qt.AlignCenter)
        self.diag_label.setStyleSheet("font-size: 9px;")
        layout.addWidget(self.diag_label)

        min_pos, max_pos = get_motor_position_range(self.motor_id)

        # Position spinbox (per-motor range)
        self.pos_spin = QDoubleSpinBox()
        self.pos_spin.setRange(min_pos, max_pos)
        self.pos_spin.setDecimals(1)
        self.pos_spin.setSingleStep(MIT_POS_RANGE[2])
        self.pos_spin.setPrefix("P:")
        self.pos_spin.setFixedWidth(80)
        self.pos_spin.valueChanged.connect(self._on_changed)
        layout.addWidget(self.pos_spin)

        # Velocity spinbox
        self.vel_spin = QDoubleSpinBox()
        self.vel_spin.setRange(*MIT_VEL_RANGE[:2])
        self.vel_spin.setDecimals(1)
        self.vel_spin.setSingleStep(MIT_VEL_RANGE[2])
        self.vel_spin.setPrefix("V:")
        self.vel_spin.setFixedWidth(80)
        self.vel_spin.valueChanged.connect(self._on_changed)
        layout.addWidget(self.vel_spin)

        # Current spinbox
        self.cur_spin = QDoubleSpinBox()
        self.cur_spin.setRange(*MIT_CUR_RANGE[:2])
        self.cur_spin.setDecimals(2)
        self.cur_spin.setSingleStep(MIT_CUR_RANGE[2])
        self.cur_spin.setPrefix("I:")
        self.cur_spin.setSuffix(" mA")
        self.cur_spin.setMinimumWidth(110)
        self.cur_spin.valueChanged.connect(self._on_changed)
        layout.addWidget(self.cur_spin)

        # Kp spinbox
        self.kp_spin = QDoubleSpinBox()
        self.kp_spin.setRange(*MIT_KP_RANGE[:2])
        self.kp_spin.setDecimals(2)
        self.kp_spin.setSingleStep(MIT_KP_RANGE[2])
        self.kp_spin.setPrefix("Kp:")
        self.kp_spin.setFixedWidth(85)
        self.kp_spin.valueChanged.connect(self._on_changed)
        layout.addWidget(self.kp_spin)

        # Kd spinbox
        self.kd_spin = QDoubleSpinBox()
        self.kd_spin.setRange(*MIT_KD_RANGE[:2])
        self.kd_spin.setDecimals(2)
        self.kd_spin.setSingleStep(MIT_KD_RANGE[2])
        self.kd_spin.setPrefix("Kd:")
        self.kd_spin.setFixedWidth(85)
        self.kd_spin.valueChanged.connect(self._on_changed)
        layout.addWidget(self.kd_spin)

        # Status label
        self.status_label = QLabel("--")
        self.status_label.setFixedWidth(45)
        self.status_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.status_label.setStyleSheet(f"color: {COLORS['primary']}; font-size: 11px;")
        layout.addWidget(self.status_label)

    def _on_changed(self, _value):
        """Send MIT command with all 5 params"""
        params = {
            'position': self.pos_spin.value(),
            'velocity': self.vel_spin.value(),
            'current': self.cur_spin.value(),
            'kp': self.kp_spin.value(),
            'kd': self.kd_spin.value(),
        }
        self.send_callback(self.motor_id, params)

    def set_gains_silent(self, kp, kd):
        self.kp_spin.blockSignals(True)
        self.kd_spin.blockSignals(True)
        self.kp_spin.setValue(kp)
        self.kd_spin.setValue(kd)
        self.kp_spin.blockSignals(False)
        self.kd_spin.blockSignals(False)

    def update_status(self, value):
        self.status_label.setText(f"{value:.1f}")

    def update_diagnostics(self, temp, is_online, err_val=0, collision_active=False, stall_guard_active=False):
        if not is_online:
            self.diag_label.setText("OFF")
            self.diag_label.setStyleSheet(motor_diag_style(DIAG_COLOR_WARN))
            self.diag_label.setToolTip('<span style="font-size:14px;">Offline</span>')
        else:
            color, text_color, text, real_errs = motor_diag_color_and_text(temp, err_val, collision_active, stall_guard_active)
            self.diag_label.setText(text)
            self.diag_label.setStyleSheet(motor_diag_style(color, text_color))

            if not real_errs:
                self.diag_label.setToolTip(
                    f'<span style="font-size:14px;">{tr("drive_temperature")}: {temp}°C'
                    f'<br/>{tr("drive_temperature_tooltip")}</span>'
                )
            else:
                err_text = ', '.join(real_errs)
                self.diag_label.setToolTip(
                    f'<span style="font-size:14px;">{tr("drive_temperature")}: {temp}°C'
                    f'<br/>⚠ {err_text}<br/>{tr("drive_temperature_tooltip")}</span>'
                )

    def zero_all(self):
        for spin in [self.pos_spin, self.vel_spin, self.cur_spin, self.kp_spin, self.kd_spin]:
            spin.blockSignals(True)
            spin.setValue(0.0)
            spin.blockSignals(False)


# ============================================================================
# MIT Finger Group
# ============================================================================

class MitFingerGroup(QGroupBox):
    """MIT finger group with 5-param rows per motor"""

    def __init__(self, finger_name, motor_ids, send_callback):
        super().__init__(finger_name)
        self.motor_ids = motor_ids
        self.motor_rows = {}
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)

        layout = QVBoxLayout()
        layout.setSpacing(4)
        layout.setContentsMargins(8, 16, 8, 8)
        self.setLayout(layout)

        header = QHBoxLayout()
        header.setSpacing(4)
        header.addStretch()
        self.state_label = QLabel("OK")
        self.state_label.setAlignment(Qt.AlignCenter)
        self.state_label.setFixedHeight(22)
        self.state_label.setMinimumWidth(80)
        self.state_label.setStyleSheet(FINGER_STATE_STYLE_OK)
        header.addWidget(self.state_label)
        layout.addLayout(header)

        for mid in motor_ids:
            row = MitMotorRow(mid, send_callback)
            self.motor_rows[mid] = row
            layout.addWidget(row)

    def update_motor_status(self, motor_id, value):
        if motor_id in self.motor_rows:
            self.motor_rows[motor_id].update_status(value)

    def update_state(self, active_joints=None, blocked_joints=None, online=None, temps=None, errors=None, dragging_joints=None, is_connected=True, *, compact=False):
        text, style, tooltip = build_finger_state_text(
            self.motor_ids, active_joints, blocked_joints, online, temps, errors, dragging_joints, is_connected,
            compact=compact,
        )
        self.state_label.setText(text)
        self.state_label.setStyleSheet(style)
        self.state_label.setToolTip(tooltip)

    def zero_all(self):
        for row in self.motor_rows.values():
            row.zero_all()


# ============================================================================
# Main Revo3 Motor Control Panel
# ============================================================================

class GestureDanceDialog(QDialog):
    def __init__(self, parent, stop_requested):
        super().__init__(parent)
        self.stop_requested = stop_requested
        self.setWindowTitle(tr("gesture_dance"))
        self.setWindowModality(Qt.WindowModal)
        layout = QVBoxLayout(self)
        self.status = QLabel(tr("gesture_dance_running"))
        layout.addWidget(self.status)
        self.stop_button = QPushButton(tr("gesture_dance_stop"))
        self.stop_button.clicked.connect(self.reject)
        layout.addWidget(self.stop_button)

    def reject(self):
        self.request_stop("dance dialog")

    def request_stop(self, source):
        if not self.stop_requested.is_set():
            logger.info("Gesture dance stop requested from %s", source)
        self.stop_requested.set()
        self.status.setText(tr("gesture_dance_stopping"))
        self.stop_button.setEnabled(False)

    def show_stage(self, stage):
        if not self.stop_requested.is_set():
            self.status.setText(tr(stage))


class Revo3MotorControlPanel(QWidget):
    """Motor control for the connected Revo3 joint layout.

    Modes:
      - Position / Current: per-motor slider control
      - MIT: per-motor impedance control (pos + vel + cur + Kp + Kd)
    """

    sig_diag_fetched = Signal(object, object)
    sig_stop_result = Signal(object, bool, object, str)
    stop_state_changed = Signal(object, bool)
    sig_drag_failure = Signal(object, str)
    sig_motion_error = Signal(str)
    sig_trajectory_started = Signal(object, object)
    sig_dance_stage = Signal(str)
    sig_dance_finished = Signal(str, object)
    sig_toggles_fetched = Signal(object, object)
    sig_collision_active_fetched = Signal(object, list)
    sig_control_priority = Signal(bool, int)
    sig_servo_drag_inactive = Signal(int, object)
    sig_servo_drag_stopped = Signal(int, object)
    sig_collision_finished = Signal(object, object, object)

    def __init__(self):
        super().__init__()
        self.shared_data: Optional['SharedDataManager'] = None
        self._device = None
        self.joint_count = REVO3_ULTRA_JOINT_COUNT
        self._joint_layout_key = ("Revo3Ultra21", REVO3_ULTRA_JOINT_COUNT)
        self._motion_ready = False
        self._targets_pending = False
        self._motion_epoch = 0
        self._manual_allowed = True
        self._feedback_after = None
        self.manual_commands = FpsCounter()
        self.drag_updates = FpsCounter()
        self._limits_epoch = 0
        self._stop_request = None
        self._stop_state = None
        self._slave_id = 1
        self.current_mode = MODE_POSITION
        self._active_servo_drags = set()
        self._servo_drag_starting = set()
        self._servo_drag_latest_targets = {}
        self._servo_drag_pending_stop = {}
        self._servo_drag_blocked_until_release = set()
        self._servo_drag_stall_counts = {}
        self._servo_drag_started_at = {}
        self._servo_drag_first_stall_at = {}
        self._servo_drag_first_stall_seq = {}
        self._collision_enabled = False
        self._teaching_active = False
        self._servo_drag_next_token = 0
        self._servo_drag_locks = {}
        self._motion_control_lock = None
        self._input_lock = threading.Lock()
        self._pending_inputs = {}
        self._input_batch = 0
        self._dance_dialog = None
        self._servo_drag_priority_active = False
        self._servo_drag_tokens = {}
        self._collision_active = [False] * REVO3_ULTRA_JOINT_COUNT
        self._last_motor_online = None
        self._last_motor_temps = []
        self._last_motor_fault_codes = []
        self._last_finger_state_signature = None
        self._last_finger_state_log_signature = None
        self._last_finger_state_log_time = 0.0
        self._last_motor_status_sequence = 0
        self._last_motor_status_sample_time = 0.0
        self._last_motor_fault_debug_signature = None
        self._last_motor_fault_debug_log_time = 0.0
        self.enable_motor_fault_debug = False

        self._setup_ui()
        self.update_texts()
        self.sig_dance_finished.connect(self._on_dance_finished)

        self.sig_diag_fetched.connect(self._accept_diagnostics)
        self.sig_stop_result.connect(self._finish_stop)
        self.sig_drag_failure.connect(self._drag_failed)
        self.sig_toggles_fetched.connect(self._accept_settings)
        self.sig_collision_active_fetched.connect(self._accept_collision_active)
        self.sig_control_priority.connect(self._set_servo_drag_control_priority)
        self.sig_servo_drag_inactive.connect(self._accept_servo_drag_inactive)
        self.sig_servo_drag_stopped.connect(self._handle_servo_drag_stopped)
        self.sig_collision_finished.connect(self._finish_collision_request)

        # Timer for reading from shared Revo3 data.
        self.update_timer = QTimer()
        self._trajectories = []
        self.sig_trajectory_started.connect(self._track_trajectory)
        self.update_timer.timeout.connect(self._update_status_from_shared)
        self.update_timer.setInterval(50)  # 20Hz UI update

        self.collision_ui_timer = QTimer()
        self.collision_ui_timer.timeout.connect(self._refresh_collision_ui_realtime)
        self.collision_ui_timer.setInterval(COLLISION_UI_IDLE_POLL_MS)

        # Timer for periodic diagnostics refresh (5s)
        self.diag_timer = QTimer()
        self.diag_timer.timeout.connect(self._on_read_diagnostics)
        self.diag_timer.setInterval(5000)  # 5 seconds
        self.diag_consecutive_failures = 0

    @property
    def device(self):
        if self.shared_data and self.shared_data.device:
            return self.shared_data.device
        return self._device

    @property
    def slave_id(self):
        if self.shared_data:
            return self.shared_data.slave_id
        return self._slave_id

    def _setup_ui(self):
        layout = QVBoxLayout()
        layout.setSpacing(8)
        layout.setContentsMargins(12, 12, 12, 12)
        self.setLayout(layout)

        # Top bar: mode + global buttons
        top_layout = QHBoxLayout()
        top_layout.setSpacing(12)

        self.mode_label = QLabel(tr("mode") + ":")
        top_layout.addWidget(self.mode_label)

        self.mode_combo = QComboBox()
        self.mode_combo.addItems([
            tr("mode_position"), tr("mode_current"),
            tr("mode_impedance"), tr("mode_damping"),
            tr("mode_mit"), tr("mode_trajectory")
        ])
        self.mode_combo.setMinimumWidth(120)
        self.mode_combo.currentIndexChanged.connect(self._on_mode_changed)
        top_layout.addWidget(self.mode_combo)

        top_layout.addWidget(QLabel("|"))

        self.open_all_btn = QPushButton(tr("btn_open_all"))
        self.open_all_btn.clicked.connect(self._open_all)
        top_layout.addWidget(self.open_all_btn)

        self.close_all_btn = QPushButton(tr("btn_close_all"))
        self.close_all_btn.clicked.connect(self._close_all)
        top_layout.addWidget(self.close_all_btn)

        self.default_gesture_btn = QPushButton("默认手势")
        self.default_gesture_btn.clicked.connect(self._default_gesture)
        top_layout.addWidget(self.default_gesture_btn)

        self.btn_half = QPushButton("1/2")
        self.btn_half.setFixedWidth(40)
        self.btn_half.clicked.connect(lambda: self._move_all_to_ratio(1/2))
        top_layout.addWidget(self.btn_half)

        self.btn_third = QPushButton("1/3")
        self.btn_third.setFixedWidth(40)
        self.btn_third.clicked.connect(lambda: self._move_all_to_ratio(1/3))
        top_layout.addWidget(self.btn_third)

        self.btn_quarter = QPushButton("1/4")
        self.btn_quarter.setFixedWidth(40)
        self.btn_quarter.clicked.connect(lambda: self._move_all_to_ratio(1/4))
        top_layout.addWidget(self.btn_quarter)

        self.btn_fifth = QPushButton("1/5")
        self.btn_fifth.setFixedWidth(40)
        self.btn_fifth.clicked.connect(lambda: self._move_all_to_ratio(1/5))
        top_layout.addWidget(self.btn_fifth)

        self.btn_two_thirds = QPushButton("2/3")
        self.btn_two_thirds.setFixedWidth(40)
        self.btn_two_thirds.clicked.connect(lambda: self._move_all_to_ratio(2/3))
        top_layout.addWidget(self.btn_two_thirds)

        self.btn_three_quarters = QPushButton("3/4")
        self.btn_three_quarters.setFixedWidth(40)
        self.btn_three_quarters.clicked.connect(lambda: self._move_all_to_ratio(3/4))
        top_layout.addWidget(self.btn_three_quarters)

        self.btn_four_fifths = QPushButton("4/5")
        self.btn_four_fifths.setFixedWidth(40)
        self.btn_four_fifths.clicked.connect(lambda: self._move_all_to_ratio(4/5))
        top_layout.addWidget(self.btn_four_fifths)

        self.zero_all_btn = QPushButton(tr("btn_zero_all"))
        self.zero_all_btn.clicked.connect(self._zero_all)
        top_layout.addWidget(self.zero_all_btn)

        self.dance_btn = QPushButton(tr("gesture_dance"))
        self.dance_btn.setEnabled(False)
        self.dance_btn.clicked.connect(self._on_run_dance)
        top_layout.addWidget(self.dance_btn)

        top_layout.addWidget(QLabel("|"))

        self.btn_read_diag = QPushButton(tr("diag_read"))
        self.btn_read_diag.clicked.connect(self._on_read_diagnostics)
        top_layout.addWidget(self.btn_read_diag)

        self.clear_faults_btn = QPushButton(tr("clear_faults"))
        self.clear_faults_btn.clicked.connect(self._on_clear_motor_faults)
        top_layout.addWidget(self.clear_faults_btn)

        self.manual_calib_btn = QPushButton(tr("btn_manual_calibration"))
        self.manual_calib_btn.clicked.connect(self._on_manual_calibration)
        top_layout.addWidget(self.manual_calib_btn)

        self.reset_finger_btn = QPushButton(tr("reset_finger_defaults"))
        self.reset_finger_btn.clicked.connect(self._on_reset_finger_defaults)
        top_layout.addWidget(self.reset_finger_btn)

        self.fps_badge = QLabel("FPS: --")
        self.fps_badge.setStyleSheet(
            "background-color: rgba(39, 174, 96, 0.15); "
            "border: 1px solid #27ae60; color: #27ae60; "
            "border-radius: 4px; padding: 2px 8px; "
            "font-weight: bold; font-size: 11px; "
            "font-family: 'SF Mono', 'Segoe UI Mono', monospace;"
        )
        top_layout.addWidget(self.fps_badge)
        top_layout.addStretch()

        self.lbl_diag_result = QLabel("")
        self.lbl_diag_result.setVisible(False)

        layout.addLayout(top_layout)

        # Top bar 2: Additional settings/actions (moved from bottom settings panel)
        top_layout2 = QHBoxLayout()
        top_layout2.setSpacing(12)

        # --- Quick actions ---
        self.auto_calib_cb = QPushButton(tr("auto_calibration"))
        self.auto_calib_cb.setCheckable(True)
        self.auto_calib_cb.clicked.connect(self._on_set_power_on_auto_calibration)
        top_layout2.addWidget(self.auto_calib_cb)

        self.touch_screen_cb = QPushButton(tr("touch_screen"))
        self.touch_screen_cb.setCheckable(True)
        self.touch_screen_cb.clicked.connect(self._on_touch_screen_changed)
        top_layout2.addWidget(self.touch_screen_cb)

        self.buzzer_cb = QPushButton(tr("buzzer"))
        self.buzzer_cb.setCheckable(True)
        self.buzzer_cb.clicked.connect(self._on_buzzer_changed)
        top_layout2.addWidget(self.buzzer_cb)

        self.vibration_cb = QPushButton(tr("vibration"))
        self.vibration_cb.setCheckable(True)
        self.vibration_cb.clicked.connect(self._on_vibration_changed)
        top_layout2.addWidget(self.vibration_cb)

        self.teaching_mode_button = TeachingModeButton()
        self.teaching_mode_button.requested.connect(self._on_teaching_mode_changed)
        top_layout2.addWidget(self.teaching_mode_button)

        self.software_e_stop_cb = QPushButton(tr("software_e_stop"))
        self.software_e_stop_cb.setCheckable(True)
        self.software_e_stop_cb.clicked.connect(self._on_software_e_stop_changed)
        top_layout2.addWidget(self.software_e_stop_cb)

        self.use_broadcast_id_cb = QPushButton(tr("use_broadcast_id"))
        self.use_broadcast_id_cb.setCheckable(True)
        self.use_broadcast_id_cb.setChecked(True)
        self.use_broadcast_id_cb.clicked.connect(self._on_use_broadcast_id_changed)
        top_layout2.addWidget(self.use_broadcast_id_cb)

        self.err_log_cb = QPushButton(tr("motor_fault_log"))
        self.err_log_cb.setCheckable(True)
        self.err_log_cb.setChecked(False)
        self.err_log_cb.clicked.connect(self._on_motor_fault_log_changed)
        top_layout2.addWidget(self.err_log_cb)

        top_layout2.addStretch()
        layout.addLayout(top_layout2)

        # Collision protection controls for testing SDK-owned servo drag and trajectory loops.
        collision_layout = QHBoxLayout()
        collision_layout.setSpacing(8)

        self.collision_enable_cb = QPushButton(tr("collision_protection"))
        self.collision_enable_cb.setObjectName("collisionProtectionToggle")
        self.collision_enable_cb.setCheckable(True)
        self.collision_enable_cb.setChecked(False)
        self.collision_enable_cb.setStyleSheet(f"""
            QPushButton#collisionProtectionToggle {{
                background-color: #eef1f4;
                color: #2c3e50;
                border: 1px solid #b8c2cc;
                border-radius: 4px;
                padding: 4px 12px;
                font-weight: 600;
                min-width: 96px;
            }}
            QPushButton#collisionProtectionToggle:hover {{
                background-color: #dde6ee;
            }}
            QPushButton#collisionProtectionToggle:checked {{
                background-color: {COLORS['success']};
                color: white;
                border: 1px solid {COLORS['success']};
            }}
        """)
        self.collision_enable_cb.clicked.connect(self._on_collision_apply)
        collision_layout.addWidget(self.collision_enable_cb)

        self.collision_source_combo = QComboBox()
        for key, _name in COLLISION_SOURCE_ITEMS:
            self.collision_source_combo.addItem(tr(key))
        self.collision_source_combo.setCurrentIndex(0)
        self.collision_source_combo.setFixedWidth(115)
        collision_layout.addWidget(self.collision_source_combo)

        self.collision_strategy_combo = QComboBox()
        for key, _name in COLLISION_STRATEGY_ITEMS:
            self.collision_strategy_combo.addItem(tr(key))
        self.collision_strategy_combo.setFixedWidth(105)
        collision_layout.addWidget(self.collision_strategy_combo)

        self.collision_label_err = QLabel(tr("collision_err_deg"))
        collision_layout.addWidget(self.collision_label_err)
        self.collision_error_spin = QDoubleSpinBox()
        self.collision_error_spin.setRange(1.0, 60.0)
        self.collision_error_spin.setDecimals(1)
        self.collision_error_spin.setSingleStep(1.0)
        self.collision_error_spin.setValue(COLLISION_GUI_DEFAULT_POSITION_ERROR_DEG)
        self.collision_error_spin.setFixedWidth(70)
        collision_layout.addWidget(self.collision_error_spin)

        self.collision_label_cur = QLabel(tr("collision_cur_ma"))
        collision_layout.addWidget(self.collision_label_cur)
        self.collision_current_spin = QDoubleSpinBox()
        self.collision_current_spin.setRange(100.0, 3000.0)
        self.collision_current_spin.setDecimals(0)
        self.collision_current_spin.setSingleStep(50.0)
        self.collision_current_spin.setValue(COLLISION_GUI_DEFAULT_CURRENT_MA)
        self.collision_current_spin.setFixedWidth(75)
        collision_layout.addWidget(self.collision_current_spin)

        self.collision_label_debounce = QLabel(tr("collision_debounce"))
        collision_layout.addWidget(self.collision_label_debounce)
        self.collision_debounce_spin = QSpinBox()
        self.collision_debounce_spin.setRange(0, 1000)
        self.collision_debounce_spin.setValue(100)
        self.collision_debounce_spin.setSuffix(" ms")
        self.collision_debounce_spin.setFixedWidth(85)
        collision_layout.addWidget(self.collision_debounce_spin)

        self.collision_label_cache = QLabel(tr("collision_cache"))
        collision_layout.addWidget(self.collision_label_cache)
        self.collision_cache_spin = QSpinBox()
        self.collision_cache_spin.setRange(0, 500)
        self.collision_cache_spin.setValue(COLLISION_GUI_CACHE_MS)
        self.collision_cache_spin.setSuffix(" ms")
        self.collision_cache_spin.setFixedWidth(80)
        collision_layout.addWidget(self.collision_cache_spin)

        self.collision_label_auto_clear = QLabel(tr("collision_auto_clear"))
        collision_layout.addWidget(self.collision_label_auto_clear)
        self.collision_auto_clear_spin = QSpinBox()
        self.collision_auto_clear_spin.setRange(0, 5000)
        self.collision_auto_clear_spin.setValue(COLLISION_GUI_AUTO_CLEAR_MS)
        self.collision_auto_clear_spin.setSuffix(" ms")
        self.collision_auto_clear_spin.setFixedWidth(85)
        collision_layout.addWidget(self.collision_auto_clear_spin)

        self.collision_apply_btn = QPushButton(tr("btn_apply"))
        self.collision_apply_btn.clicked.connect(self._on_collision_apply)
        collision_layout.addWidget(self.collision_apply_btn)

        self.collision_reset_btn = QPushButton(tr("btn_reset_collision"))
        self.collision_reset_btn.clicked.connect(self._on_collision_reset)
        collision_layout.addWidget(self.collision_reset_btn)

        self.collision_status_label = QLabel(f"{tr('collision_status_prefix')}: --")
        self.collision_status_label.setStyleSheet("color: #4a5568; font-size: 11px;")
        collision_layout.addWidget(self.collision_status_label)
        collision_layout.addStretch()
        layout.addLayout(collision_layout)
        self._update_collision_widgets_enabled()

        # Trajectory Params Toolbar (Hidden by default)
        self.traj_bar = QWidget()
        traj_layout = QHBoxLayout()
        traj_layout.setContentsMargins(0, 0, 0, 0)

        traj_layout.addWidget(QLabel("T(ms):"))
        self.spin_T = QSpinBox()
        self.spin_T.setRange(10, 10000)
        self.spin_T.setValue(500)
        self.spin_T.setFixedWidth(75)
        traj_layout.addWidget(self.spin_T)

        self.lbl_speed_or = QLabel(tr("or_speed") + "(rpm):")
        traj_layout.addWidget(self.lbl_speed_or)
        self.spin_speed = QDoubleSpinBox()
        self.spin_speed.setRange(0.0, 110.0)
        self.spin_speed.setValue(0.0)
        self.spin_speed.setToolTip(tr("speed_priority_tooltip"))
        self.spin_speed.setFixedWidth(80)
        traj_layout.addWidget(self.spin_speed)

        traj_layout.addWidget(QLabel("dt(ms):"))
        self.spin_dt = QSpinBox()
        self.spin_dt.setRange(1, 100)
        self.spin_dt.setValue(10)
        self.spin_dt.setFixedWidth(70)
        traj_layout.addWidget(self.spin_dt)

        traj_layout.addWidget(QLabel("Kp:"))
        self.spin_kp = QDoubleSpinBox()
        self.spin_kp.setRange(0, 10.0)
        self.spin_kp.setSingleStep(0.1)
        self.spin_kp.setValue(SERVO_DRAG_DEFAULT_KP)
        self.spin_kp.setFixedWidth(75)
        traj_layout.addWidget(self.spin_kp)

        traj_layout.addWidget(QLabel("Kd:"))
        self.spin_kd = QDoubleSpinBox()
        self.spin_kd.setRange(0, 5.0)
        self.spin_kd.setSingleStep(0.01)
        self.spin_kd.setValue(SERVO_DRAG_DEFAULT_KD)
        self.spin_kd.setFixedWidth(75)
        traj_layout.addWidget(self.spin_kd)

        self.preset_btn = QPushButton(tr("load_gesture"))
        menu = QMenu(self.preset_btn)
        self.preset_actions = {}
        for name in ("Fist", "Point", "Victory", "Open"):
            action = menu.addAction(tr("preset_" + name.lower()))
            action.triggered.connect(lambda checked=False, key=name: self._load_gesture(key))
            self.preset_actions[name] = action
        self.preset_btn.setMenu(menu)
        self.preset_btn.setEnabled(False)
        traj_layout.addWidget(self.preset_btn)
        self.run_all_btn = QPushButton("▶ Run All")
        self.run_all_btn.setStyleSheet("font-size: 13px; font-weight: bold; padding: 4px 14px; background-color: #27ae60; color: white;")
        self.run_all_btn.clicked.connect(self._on_run_all)
        traj_layout.addWidget(self.run_all_btn)
        traj_layout.addStretch()

        self.traj_bar.setLayout(traj_layout)
        layout.addWidget(self.traj_bar)

        # Stacked widget: page 0 = motor sliders, page 1 = MIT
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)

        # --- Page 0: Motor sliders (Position/Velocity/Current) ---
        self._build_motor_page()

        # --- Page 1: MIT control ---
        self._build_mit_page()

        # Set default mode to Position after all UI elements are built.
        self.mode_combo.setCurrentIndex(MODE_POSITION)
        self._on_mode_changed(MODE_POSITION)

    def _build_motor_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        grid = self._motor_grid = QGridLayout()
        grid.setSpacing(8)
        container.setLayout(grid)

        self.finger_groups = {}
        finger_names = get_revo3_finger_names()
        finger_motors = get_revo3_finger_motors()
        self._install_motor_groups(((name, finger_motors[name]) for name in finger_names))

        # Device info panel in the empty slot (row 1, col 2)
        self.info_panel = DeviceInfoPanel()
        grid.addWidget(self.info_panel, 1, 2)

        for c in range(3):
            grid.setColumnStretch(c, 1)
        for r in range(2):
            grid.setRowStretch(r, 1)

        scroll.setWidget(container)
        self.stack.addWidget(scroll)  # index 0

    def _build_mit_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        vbox = QVBoxLayout()
        vbox.setSpacing(8)
        container.setLayout(vbox)

        # MIT Global Top Bar
        mit_bar = QHBoxLayout()
        mit_bar.setContentsMargins(0, 0, 0, 0)

        mit_bar.addWidget(QLabel("Global Kp:"))
        self.mit_global_kp = QDoubleSpinBox()
        self.mit_global_kp.setRange(*MIT_KP_RANGE[:2])
        self.mit_global_kp.setSingleStep(MIT_KP_RANGE[2])
        self.mit_global_kp.setValue(1.0)
        self.mit_global_kp.setFixedWidth(65)
        mit_bar.addWidget(self.mit_global_kp)

        mit_bar.addWidget(QLabel("Global Kd:"))
        self.mit_global_kd = QDoubleSpinBox()
        self.mit_global_kd.setRange(*MIT_KD_RANGE[:2])
        self.mit_global_kd.setSingleStep(MIT_KD_RANGE[2])
        self.mit_global_kd.setValue(0.1)
        self.mit_global_kd.setFixedWidth(65)
        mit_bar.addWidget(self.mit_global_kd)

        apply_btn = QPushButton("Apply Kp/Kd to All")
        apply_btn.clicked.connect(self._on_mit_apply_all_gains)
        mit_bar.addWidget(apply_btn)
        mit_bar.addStretch()

        vbox.addLayout(mit_bar)

        grid = self._mit_grid = QGridLayout()
        grid.setSpacing(8)
        vbox.addLayout(grid)

        self.mit_groups = {}
        finger_names = get_revo3_finger_names()
        finger_motors = get_revo3_finger_motors()
        self._install_motor_groups(((name, finger_motors[name]) for name in finger_names), mit=True)

        # MIT info panel in the empty slot (row 1, col 2)
        self.mit_info_panel = DeviceInfoPanel()
        grid.addWidget(self.mit_info_panel, 1, 2)

        for c in range(3):
            grid.setColumnStretch(c, 1)
        for r in range(2):
            grid.setRowStretch(r, 1)

        scroll.setWidget(container)
        self.stack.addWidget(scroll)  # index 1

    def _install_motor_groups(self, groups, mit=False):
        grid = self._mit_grid if mit else self._motor_grid
        widgets = self.mit_groups if mit else self.finger_groups
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        for group in widgets.values():
            grid.removeWidget(group)
            group.deleteLater()
        widgets.clear()
        for index, (name, joints) in enumerate(groups):
            if mit:
                group = MitFingerGroup(name, joints, self._on_mit_value_changed)
                rows = group.motor_rows
            else:
                group = FingerGroup(name, joints, self._on_motor_value_changed, self._on_finger_action)
                group.run_finger_callback = self._on_run_finger_trajectory
                if self.joint_count == 16 and 12 in joints:
                    group.run_finger_btn.setEnabled(False)
                    group.run_finger_btn.setToolTip(tr("compact_thumb_trajectory_unverified"))
                rows = group.motor_sliders
                for slider in rows.values():
                    slider.run_callback = self._on_run_motor_trajectory
            if compact:
                for joint, row in rows.items():
                    row.id_label.setText(compact_joint_label(joint, self.joint_count))
                    if self.joint_count == 16:
                        row.id_label.setFixedWidth(86)
                group.setEnabled(False)
            widgets[name] = group
            if compact and self.joint_count != 16:
                grid.addWidget(group, 0, 0, 2, 2)
            else:
                grid.addWidget(group, *divmod(index, 3))

    def _configure_joint_layout(self, layout):
        count = layout.joint_count if layout else REVO3_ULTRA_JOINT_COUNT
        key = (layout.layout_id, count) if layout else ("Revo3Ultra21", count)
        if key == self._joint_layout_key:
            return
        self._joint_layout_key = key
        self.joint_count = count
        compact = count != REVO3_ULTRA_JOINT_COUNT
        self._motion_ready = False
        if compact:
            compact_specs = [
                (f"finger_{name}" if name else "compact_joints", ids)
                for name, ids in compact_joint_groups(layout)
            ]
            groups = [(tr(title_key), ids) for title_key, ids in compact_specs]
            self._compact_group_title_keys = {tr(title_key): title_key for title_key, _ in compact_specs}
        else:
            mapping = get_revo3_finger_motors()
            groups = [(name, mapping[name]) for name in get_revo3_finger_names()]
            self._compact_group_title_keys = {}
        self._install_motor_groups(groups)
        self._install_motor_groups(groups, mit=True)
        if compact:
            for groups_map in (self.finger_groups, self.mit_groups):
                for group_name, group in groups_map.items():
                    group._compact_title_key = self._compact_group_title_keys.get(group_name)
        for panel in (self.info_panel, self.mit_info_panel):
            panel.joint_count = count
        self._collision_active = [False] * count
        for button in self._pose_buttons():
            button.setEnabled(not compact)
            button.setToolTip(tr("compact_presets_unverified") if compact else "")
        for button in (self.default_gesture_btn, self.manual_calib_btn, self.reset_finger_btn):
            button.setEnabled(not compact)
            button.setToolTip(tr("compact_calibration_unverified") if compact else "")
        self._on_mode_changed(self.current_mode)

    def apply_joint_config(self, config):
        low = getattr(config, "joint_min_position_deg", None) or ()
        high = getattr(config, "joint_max_position_deg", None) or ()
        is_compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        if (len(low) != self.joint_count or len(high) != self.joint_count
                or any(not math.isfinite(lo) or not math.isfinite(hi) or lo >= hi
                       for lo, hi in zip(low, high))):
            for group in (*self.finger_groups.values(), *self.mit_groups.values()):
                group.setEnabled(False)
            self._motion_ready = False
            self._limits_epoch += 1
            self.sig_motion_error.emit("Position limits do not match the joint layout")
            return
        limits_changed = not self._motion_ready
        current_limits = getattr(config, "joint_protect_current_ma", ()) or ()
        cap = 3000.0 if is_compact else MODE_RANGES[MODE_CURRENT][1]
        current_limits = [
            min(limit, cap) if math.isfinite(limit) and limit > 0 else 0.0
            for limit in current_limits
        ] if len(current_limits) == self.joint_count else [0.0] * self.joint_count
        for group in self.finger_groups.values():
            for joint, slider in group.motor_sliders.items():
                limits_changed |= slider.position_limits != (low[joint], high[joint])
                slider.position_limits = (low[joint], high[joint])
                if slider.current_limit_ma != current_limits[joint]:
                    self._limits_epoch += 1
                    slider.current_limit_ma = current_limits[joint]
                    if self.current_mode == MODE_CURRENT:
                        slider.set_mode_range(*MODE_RANGES[MODE_CURRENT][:3], MODE_CURRENT)
        for group in self.mit_groups.values():
            for joint, row in group.motor_rows.items():
                row.pos_spin.blockSignals(True)
                row.pos_spin.setRange(low[joint], high[joint])
                row.pos_spin.blockSignals(False)
                with QSignalBlocker(row.cur_spin):
                    row.cur_spin.setMaximum(current_limits[joint])
        for group in (*self.finger_groups.values(), *self.mit_groups.values()):
            group.setEnabled(True)
        self._motion_ready = True
        if limits_changed:
            self._limits_epoch += 1
            self._on_mode_changed(self.current_mode)

    @staticmethod
    def _wrap_layout(layout):
        """Wrap a QLayout in a QWidget for use with QFormLayout"""
        w = QWidget()
        w.setLayout(layout)
        return w

    # ========================================================================
    # Settings callbacks
    # ========================================================================

    def _submit_setting(self, method, *args):
        device, slave_id = self.device, self.slave_id
        if not device:
            return

        async def write():
            if self.device is device and self.slave_id == slave_id:
                try:
                    await getattr(device, method)(slave_id, *args)
                except Exception as error:
                    if self.device is device:
                        self.sig_motion_error.emit(f"{method}: {error}")

        run_async(write)

    def _on_set_power_on_auto_calibration(self):
        self._submit_setting("set_power_on_auto_calibration", self.auto_calib_cb.isChecked())

    def _on_manual_calibration(self):
        self._submit_maintenance("manual_calibration")

    def _on_clear_motor_faults(self):
        self._submit_setting("clear_motor_faults")

    def _on_reset_finger_defaults(self):
        self._submit_maintenance("reset_finger_defaults")

    def _submit_maintenance(self, method):
        device, slave_id = self.device, self.slave_id
        if device and self.joint_count == REVO3_ULTRA_JOINT_COUNT:
            self._run_direct_motion_async(lambda: getattr(device, method)(slave_id))

    def _on_touch_screen_changed(self):
        self._submit_setting("set_touch_screen", self.touch_screen_cb.isChecked())

    def _on_buzzer_changed(self):
        self._submit_setting("set_buzzer", self.buzzer_cb.isChecked())

    def _on_vibration_changed(self):
        self._submit_setting("set_vibration", self.vibration_cb.isChecked())

    def _on_teaching_mode_changed(self, enabled):
        self._submit_setting("set_teaching_mode", enabled)

    def _on_software_e_stop_changed(self):
        self.request_software_stop(self.software_e_stop_cb.isChecked())

    def manual_busy(self):
        return bool(
            self._stop_pending or self._dance_dialog is not None or self._trajectories
            or self._servo_drag_blocks_direct_command()
            or (self._motion_control_lock and self._motion_control_lock.locked())
        )

    def switch_manual_input(self, allowed):
        # Invalidate queued callbacks and require a sample after the switch.
        with self._input_lock:
            if self.manual_busy():
                raise RuntimeError(tr("source_busy"))
            self._manual_allowed = allowed
            self._motion_epoch += 1
        self._clear_manual_targets()

    def _clear_manual_targets(self):
        self._reset_mit_inputs()
        for group in self.finger_groups.values():
            for slider in group.motor_sliders.values():
                slider._traj_throttle_timer.stop()
                slider._traj_pending_value = None
                slider.set_value_silent(0)
        if self.shared_data:
            buffer = self.shared_data.revo3_motor_buffer
            self._feedback_after = buffer.sequence() if buffer else 0
            self._targets_pending = True

    def set_teaching_active(self, active):
        if self._teaching_active and not active:
            self._clear_manual_targets()
        self._teaching_active = active
        self._motion_epoch += 1
        self._show_stop_state(None)
        if not active:
            self._on_read_diagnostics()

    def _show_stop_state(self, state):
        if state is not False:
            for group in self.finger_groups.values():
                for slider in group.motor_sliders.values():
                    slider._traj_throttle_timer.stop()
                    slider._traj_pending_value = None
        if state != self._stop_state:
            self._motion_epoch += 1
            if state is False:
                self._request_position_targets()
        self._stop_state = state
        self.software_e_stop_cb.setChecked(state is True)
        self.software_e_stop_cb.setEnabled(not self._stop_pending)
        suffix = " …" if self._stop_pending else (" ?" if state is None else "")
        self.software_e_stop_cb.setText(tr("software_e_stop") + suffix)
        self.stop_state_changed.emit(state, self._stop_pending)

    @property
    def _stop_pending(self):
        return self._stop_request is not None

    def request_software_stop(self, enabled):
        device, slave_id = self.device, self.slave_id
        if not device:
            return
        if self._stop_pending:
            # A stop supersedes a pending clear, never the reverse.
            if enabled:
                self._stop_request.set()
            return
        self._motion_epoch += 1
        request = threading.Event()
        if enabled:
            request.set()
        self._stop_request = request
        self._show_stop_state(None)
        for joint in list(self._active_servo_drags):
            self._cancel_servo_drag_locally(joint)
        self._reset_mit_inputs()

        async def write_and_confirm():
            if self._stop_request is not request:
                return
            enabled = request.is_set()
            if self.device is not device or self.slave_id != slave_id:
                self.sig_stop_result.emit(request, enabled, None, tr("stop_unknown"))
                return
            state = None
            error_text = ""
            try:
                await asyncio.wait_for(device.set_software_e_stop(slave_id, enabled), timeout=3.0)
            except Exception as error:
                error_text = str(error) or type(error).__name__
            if not enabled and request.is_set():
                # Skip the obsolete clear readback and schedule the stop immediately.
                self.sig_stop_result.emit(request, enabled, None, error_text)
                return
            try:
                state = await asyncio.wait_for(device.get_software_e_stop(slave_id), timeout=3.0)
                if state != enabled and not error_text:
                    error_text = tr("stop_mismatch")
            except Exception as error:
                error_text = str(error) or type(error).__name__
            self.sig_stop_result.emit(request, enabled, state, error_text)

        run_async(write_and_confirm)

    def _finish_stop(self, request, enabled, state, error):
        if self._stop_request is not request:
            return
        self._motion_epoch += 1
        self._stop_request = None
        if not enabled and request.is_set():
            self.request_software_stop(True)
            return
        self._show_stop_state(state)
        if error:
            self.sig_motion_error.emit(f"{tr('software_e_stop')}: {error}")

    def _drag_failed(self, device, error):
        if self.device is device:
            self._motion_epoch += 1
            self._show_stop_state(None)
            self.sig_motion_error.emit(error)

    def _on_use_broadcast_id_changed(self):
        if not self.device:
            return
        enabled = self.use_broadcast_id_cb.isChecked()
        self._submit_setting("set_use_broadcast_id", enabled)
        print(f"[Settings] Use broadcast ID: {'enabled' if enabled else 'disabled'}")

    def _on_motor_fault_log_changed(self, checked):
        self.enable_motor_fault_debug = checked
        print(f"[Settings] Motor error debug log: {'enabled' if checked else 'disabled'}")

    def _collision_enum_value(self, enum_name, value_name):
        if sdk is None:
            return value_name
        enum = getattr(sdk, enum_name, None)
        if enum is None:
            return value_name
        return getattr(enum, value_name, value_name)

    def _build_collision_config(self):
        source_name = COLLISION_SOURCE_ITEMS[self.collision_source_combo.currentIndex()][1]
        strategy_name = COLLISION_STRATEGY_ITEMS[self.collision_strategy_combo.currentIndex()][1]
        return {
            "enable": self.collision_enable_cb.isChecked(),
            "source": source_name,
            "position_error_threshold_deg": self.collision_error_spin.value(),
            "current_threshold_ma": self.collision_current_spin.value(),
            "debounce_time_ms": self.collision_debounce_spin.value(),
            "max_cached_status_age_ms": self.collision_cache_spin.value(),
            "strategy": strategy_name,
            "auto_clear_time_ms": self.collision_auto_clear_spin.value(),
        }

    def _update_collision_widgets_enabled(self, applying=False):
        if not hasattr(self, "collision_enable_cb"):
            return
        enabled = self.collision_enable_cb.isChecked()
        for widget in (
            self.collision_source_combo,
            self.collision_strategy_combo,
            self.collision_label_err,
            self.collision_error_spin,
            self.collision_label_cur,
            self.collision_current_spin,
            self.collision_label_debounce,
            self.collision_debounce_spin,
            self.collision_label_cache,
            self.collision_cache_spin,
            self.collision_label_auto_clear,
            self.collision_auto_clear_spin,
        ):
            widget.setEnabled(enabled and not applying)
        self.collision_apply_btn.setEnabled(enabled and not applying)
        self.collision_reset_btn.setEnabled(enabled and not applying)

    def _on_collision_apply(self):
        self._submit_collision_request(self._build_collision_config())

    def _on_collision_reset(self):
        self._submit_collision_request(None)

    def _submit_collision_request(self, config):
        device, slave_id = self.device, self.slave_id
        method = "reset_collision_state" if config is None else "set_collision_protection_config"
        if not callable(getattr(device, method, None)):
            self.collision_enable_cb.setChecked(self._collision_enabled)
            self._update_collision_widgets_enabled()
            self.collision_status_label.setText(tr("collision_status_unsupported"))
            return
        self.collision_enable_cb.setEnabled(False)
        self.collision_enable_cb.setChecked(self._collision_enabled)
        self._update_collision_widgets_enabled(applying=True)
        self.collision_status_label.setText(tr("collision_status_prefix") + " …")

        async def submit():
            if self.device is not device or self.slave_id != slave_id:
                return
            args = (slave_id,) if config is None else (slave_id, config)
            try:
                result = getattr(device, method)(*args)
                if inspect.isawaitable(result):
                    result = await asyncio.wait_for(result, timeout=3.0)
                if result is False:
                    raise RuntimeError(method)
            except Exception as error:
                self.sig_collision_finished.emit(device, config, str(error) or type(error).__name__)
            else:
                self.sig_collision_finished.emit(device, config, None)

        run_async(submit)

    def _finish_collision_request(self, device, config, error):
        if self.device is not device:
            return
        self.collision_enable_cb.setEnabled(True)
        if error:
            self.sig_motion_error.emit(f"{tr('collision_status_prefix')}: {error}")
        elif config is not None:
            self._collision_enabled = config["enable"]
        self.collision_enable_cb.setChecked(self._collision_enabled)
        if not error and (config is None or not self._collision_enabled):
            self._collision_active = [False] * self.joint_count
            self._servo_drag_blocked_until_release.clear()
            self._servo_drag_stall_counts.clear()
            self._servo_drag_first_stall_at.clear()
            self._servo_drag_first_stall_seq.clear()
        self._update_collision_widgets_enabled()
        self._update_collision_status_label()
        self._update_finger_collision_state()
        self._update_motor_diagnostic_badges()
        self._update_collision_ui_timer()

    def _update_collision_status_label(self):
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        active_ids = {i for i, flag in enumerate(self._collision_active) if flag}
        active = [joint_id_label(i, compact) for i in sorted(active_ids)]
        if active:
            self.collision_status_label.setText(tr("collision_status_active") + ": " + ", ".join(active[:6]))
            self.collision_status_label.setStyleSheet("color: #e74c3c; font-weight: bold; font-size: 11px;")
        elif self._servo_drag_blocked_until_release:
            guarded = [joint_id_label(i, compact) for i in sorted(self._servo_drag_blocked_until_release)]
            self.collision_status_label.setText("Stall guard: " + ", ".join(guarded[:6]))
            self.collision_status_label.setStyleSheet("color: #b7791f; font-weight: bold; font-size: 11px;")
        else:
            state = tr("collision_status_enabled") if self.collision_enable_cb.isChecked() else tr("collision_status_disabled")
            color = COLORS['success'] if self.collision_enable_cb.isChecked() else "#4a5568"
            self.collision_status_label.setText(f"{tr('collision_status_prefix')}: {state}")
            self.collision_status_label.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: 600;")

    def _should_fast_poll_collision_ui(self):
        return (
            bool(self._active_servo_drags)
            or any(self._collision_active)
            or bool(self._servo_drag_blocked_until_release)
        )

    def _update_collision_ui_timer(self):
        if not hasattr(self, "collision_ui_timer"):
            return
        if not self.device:
            self.collision_ui_timer.stop()
            return
        interval = COLLISION_UI_FAST_POLL_MS if self._should_fast_poll_collision_ui() else COLLISION_UI_IDLE_POLL_MS
        if self.collision_ui_timer.interval() != interval:
            self.collision_ui_timer.setInterval(interval)
        if not self.collision_ui_timer.isActive():
            self.collision_ui_timer.start()

    def _refresh_collision_ui_realtime(self):
        if not self.device:
            self.collision_ui_timer.stop()
            return
        self._poll_collision_state(force=self._should_fast_poll_collision_ui())

    def _update_finger_collision_state(self):
        active_joints = {idx for idx, active in enumerate(self._collision_active) if active}
        blocked_joints = set(self._servo_drag_blocked_until_release)
        dragging_joints = set(self._active_servo_drags)
        is_connected = self.device is not None
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        self._log_finger_state_transition(active_joints, blocked_joints, dragging_joints, is_connected)
        for group in getattr(self, "finger_groups", {}).values():
            group.update_state(
                active_joints,
                blocked_joints,
                self._last_motor_online,
                self._last_motor_temps,
                self._last_motor_fault_codes,
                dragging_joints,
                is_connected,
                compact=compact,
            )
        for group in getattr(self, "mit_groups", {}).values():
            group.update_state(
                active_joints,
                blocked_joints,
                self._last_motor_online,
                self._last_motor_temps,
                self._last_motor_fault_codes,
                dragging_joints,
                is_connected,
                compact=compact,
            )

    def _update_motor_diagnostic_badges(self):
        if self._last_motor_online is None:
            return
        temps = self._last_motor_temps or []
        errors = self._last_motor_fault_codes or []
        blocked_joints = set(self._servo_drag_blocked_until_release) if hasattr(self, "_servo_drag_blocked_until_release") else set()
        for group in getattr(self, "finger_groups", {}).values():
            for mid, slider in group.motor_sliders.items():
                is_online = (self._last_motor_online & (1 << mid)) != 0
                temp_val = temps[mid] if mid < len(temps) else 0.0
                err_val = errors[mid] if mid < len(errors) else 0
                collision_active = mid < len(self._collision_active) and self._collision_active[mid]
                stall_guard_active = mid in blocked_joints
                slider.update_diagnostics(temp_val, is_online, err_val, collision_active, stall_guard_active)
        for group in getattr(self, "mit_groups", {}).values():
            for mid, row in group.motor_rows.items():
                is_online = (self._last_motor_online & (1 << mid)) != 0
                temp_val = temps[mid] if mid < len(temps) else 0.0
                err_val = errors[mid] if mid < len(errors) else 0
                collision_active = mid < len(self._collision_active) and self._collision_active[mid]
                stall_guard_active = mid in blocked_joints
                row.update_diagnostics(temp_val, is_online, err_val, collision_active, stall_guard_active)

    def _log_motor_fault_sample_debug(self, errors, status_sequence, is_new_sample):
        if not self.enable_motor_fault_debug:
            return
        faulted = tuple(
            (idx, errors[idx], tuple(decode_motor_fault_code(errors[idx])))
            for idx in range(min(len(errors or []), self.joint_count))
            if decode_motor_fault_code(errors[idx])
        )
        now = time.monotonic()
        signature = faulted
        should_log = faulted and now - self._last_motor_fault_debug_log_time >= MOTOR_ERROR_DEBUG_LOG_INTERVAL_S
        if not faulted:
            if self._last_motor_fault_debug_signature:
                print("[MotorErrorDebug] cleared")
            self._last_motor_fault_debug_signature = None
            self._last_motor_fault_debug_log_time = now
            return
        if not should_log:
            return
        self._last_motor_fault_debug_signature = signature
        self._last_motor_fault_debug_log_time = now
        sample_age_ms = int((now - self._last_motor_status_sample_time) * 1000)
        freq = getattr(self.shared_data, "motor_frequency", None) if self.shared_data else None
        raw = ", ".join(
            f"M{idx:02d}=0x{raw_val:04X}({'+'.join(names)})"
            for idx, raw_val, names in faulted
        )
        freshness = "fresh" if is_new_sample else "reused"
        print(
            f"[MotorErrorDebug] {freshness} sample, age={sample_age_ms}ms, "
            f"collector={freq if freq is not None else 'n/a'}Hz, "
            f"seq={status_sequence}, faults={raw}"
        )

    def _current_finger_state_signature(self, active_joints, blocked_joints, dragging_joints, is_connected):
        if not is_connected:
            return None
        stall_joints = set()
        error_joints = set()
        offline_joints = set()
        errors = self._last_motor_fault_codes or []
        for mid in range(self.joint_count):
            err_val = errors[mid] if mid < len(errors) else 0
            err_names = decode_motor_fault_code(err_val)
            if "Stall" in err_names:
                stall_joints.add(mid)
            if [name for name in err_names if name != "Stall"]:
                error_joints.add(mid)
            if self._last_motor_online is not None and (self._last_motor_online & (1 << mid)) == 0:
                offline_joints.add(mid)
        return (
            tuple(sorted(active_joints)),
            tuple(sorted(blocked_joints)),
            tuple(sorted(stall_joints)),
            tuple(sorted(error_joints)),
            tuple(sorted(offline_joints)),
            tuple(sorted(dragging_joints)),
        )

    def _log_finger_state_transition(self, active_joints, blocked_joints, dragging_joints, is_connected):
        if not self.enable_motor_fault_debug:
            return
        signature = self._current_finger_state_signature(active_joints, blocked_joints, dragging_joints, is_connected)
        if signature == self._last_finger_state_signature:
            return
        self._last_finger_state_signature = signature
        if signature is None:
            return
        active, blocked, stall, errors, offline, dragging = (set(items) for items in signature)
        reasons = []
        if active:
            reasons.append(f"collision_active={_format_motor_labels(active)}")
        if blocked:
            reasons.append(f"stall_guard={_format_motor_labels(blocked)}")
        if stall:
            reasons.append(f"stall_bit={_format_motor_labels(stall)}")
        if errors:
            reasons.append(f"errors={_format_motor_labels(errors)}")
        if offline:
            reasons.append(f"offline={_format_motor_labels(offline)}")
        if not reasons:
            if self._last_finger_state_log_signature is not None:
                logger.info(
                    "[FingerState] OK "
                    f"(collision_toggle={self.collision_enable_cb.isChecked()}, "
                    f"dragging={_format_motor_labels(dragging) if dragging else 'none'})"
                )
            self._last_finger_state_log_signature = None
            self._last_finger_state_log_time = time.monotonic()
            return

        now = time.monotonic()
        has_collision = bool(active)
        should_log = (
            has_collision
            or signature != self._last_finger_state_log_signature
            and now - self._last_finger_state_log_time >= FINGER_STATE_LOG_INTERVAL_S
        )
        if not should_log:
            return

        self._last_finger_state_log_signature = signature
        self._last_finger_state_log_time = now
        logger.info(
            "[FingerState] State: "
            + "; ".join(reasons)
            + f"; collision_toggle={self.collision_enable_cb.isChecked()}; "
            + f"dragging={_format_motor_labels(dragging) if dragging else 'none'}"
        )

    def _update_active_drag_stall_guard(self, advance=False, status_sequence=None):
        if not hasattr(self, "collision_enable_cb") or not self.collision_enable_cb.isChecked():
            self._servo_drag_stall_counts.clear()
            self._servo_drag_first_stall_at.clear()
            self._servo_drag_first_stall_seq.clear()
            return
        if not self._active_servo_drags and not self._servo_drag_starting:
            self._servo_drag_stall_counts.clear()
            self._servo_drag_first_stall_at.clear()
            self._servo_drag_first_stall_seq.clear()
            return
        errors = self._last_motor_fault_codes or []
        dragging = set(self._active_servo_drags).union(self._servo_drag_starting)
        for motor_id in list(self._servo_drag_stall_counts):
            if motor_id not in dragging:
                self._servo_drag_stall_counts.pop(motor_id, None)
                self._servo_drag_first_stall_at.pop(motor_id, None)
                self._servo_drag_first_stall_seq.pop(motor_id, None)
        for motor_id in sorted(dragging):
            stalled = motor_id < len(errors) and (errors[motor_id] & (1 << 8)) != 0
            if not stalled:
                self._servo_drag_stall_counts.pop(motor_id, None)
                self._servo_drag_first_stall_at.pop(motor_id, None)
                self._servo_drag_first_stall_seq.pop(motor_id, None)
                continue
            if advance:
                now = time.monotonic()
                if motor_id not in self._servo_drag_first_stall_at:
                    self._servo_drag_first_stall_at[motor_id] = now
                    self._servo_drag_first_stall_seq[motor_id] = status_sequence
                    drag_started_at = self._servo_drag_started_at.get(motor_id)
                    drag_elapsed_ms = int((now - drag_started_at) * 1000) if drag_started_at else -1
                    logger.info(
                        "[Collision] GUI first firmware Stall sample "
                        f"M{motor_id:02d}, drag_elapsed={drag_elapsed_ms}ms, "
                        f"seq={status_sequence}, raw=0x{errors[motor_id]:04X}"
                    )
                self._servo_drag_stall_counts[motor_id] = self._servo_drag_stall_counts.get(motor_id, 0) + 1
            count = self._servo_drag_stall_counts.get(motor_id, 0)
            if count < GUI_STALL_BLOCK_CONSECUTIVE_SAMPLES:
                continue
            if motor_id not in self._servo_drag_blocked_until_release:
                now = time.monotonic()
                drag_started_at = self._servo_drag_started_at.get(motor_id)
                first_stall_at = self._servo_drag_first_stall_at.get(motor_id)
                drag_elapsed_ms = int((now - drag_started_at) * 1000) if drag_started_at else -1
                stall_elapsed_ms = int((now - first_stall_at) * 1000) if first_stall_at else -1
                logger.info(
                    f"[Collision] GUI blocking drag M{motor_id:02d} after "
                    f"{count} consecutive firmware Stall samples, "
                    f"drag_elapsed={drag_elapsed_ms}ms, stall_elapsed={stall_elapsed_ms}ms, "
                    f"first_seq={self._servo_drag_first_stall_seq.get(motor_id)}, "
                    f"seq={status_sequence}"
                )
            self._block_servo_drag_until_release(motor_id)
            self._cancel_servo_drag_locally(motor_id, restore_control_priority=False)

    def _accept_collision_active(self, device, active):
        if self.device is device:
            self._apply_collision_active(active)

    def _apply_collision_active(self, active):
        self._collision_active = active
        active_set = {idx for idx, flag in enumerate(active) if flag}
        affected_drags = self._active_servo_drags.intersection(active_set)
        for motor_id in list(affected_drags):
            print(f"[Collision] GUI stopping local drag state for M{motor_id:02d} because collision is active")
            self._block_servo_drag_until_release(motor_id)
            self._cancel_servo_drag_locally(motor_id)
        self._update_collision_status_label()
        self._update_finger_collision_state()
        self._update_motor_diagnostic_badges()
        self._update_collision_ui_timer()

    def _poll_collision_state(self, force=False):
        """Poll shared collision state asynchronously or synchronously without blocking GUI thread."""
        device = self.device
        if not device:
            return
        func = getattr(device, "collision_active", None)
        if not callable(func):
            func = getattr(device, "get_all_collision_active", None)
        if not callable(func):
            return
        if getattr(self, "_collision_poll_in_flight", False):
            return
        self._collision_poll_in_flight = True

        async def fetch():
            try:
                if self.device is not device:
                    return
                raw = func()
                if inspect.isawaitable(raw):
                    raw = await asyncio.wait_for(raw, timeout=3.0)
                if self.device is device:
                    self.sig_collision_active_fetched.emit(device, [bool(v) for v in raw])
            except Exception as error:
                if self.device is device:
                    logger.warning("Collision state poll failed: %s", error)
            finally:
                if self.device is device or self.device is None:
                    self._collision_poll_in_flight = False

        run_async(fetch)

    def _on_read_diagnostics(self):
        if self._trajectories:
            return
        if self._servo_drag_blocks_direct_command():
            logger.debug("[Diag] Skipping periodic diagnostics while Servo Drag owns control")
            return

        device, slave_id = self.device, self.slave_id
        epoch = self._motion_epoch
        if device is None:
            return

        async def fetch_diag():
            if self.device is not device or self._servo_drag_blocks_direct_command():
                return
            try:
                hw = await device.get_hardware_revision(slave_id)
                online = await device.get_motor_online_mask(slave_id)
                temps = await device.get_all_motor_module_temperatures(slave_id)
                errors = await device.get_all_joint_fault_codes(slave_id)
            except Exception as error:
                if not self.shared_data or self.shared_data.is_running:
                    self.sig_diag_fetched.emit(device, (False, str(error), 0, [], []))
                return
            self.sig_diag_fetched.emit(device, (True, hw, online, temps, errors))
            if self.device is device and not self._stop_pending:
                try:
                    config = await device.get_config_snapshot()
                    self.sig_toggles_fetched.emit(device, (epoch, config))
                except Exception as error:
                    logger.warning("Settings refresh failed: %s", error)

        run_async(fetch_diag)

    def _accept_diagnostics(self, device, values):
        if self.device is device:
            self._update_diag_ui(*values)

    def _accept_settings(self, device, result):
        epoch, config = result
        if (self.device is device and self._motion_epoch == epoch
                and not self._stop_pending and not self._teaching_active):
            self._on_initial_config_fetched(device, config)

    def _update_diag_ui(self, success, hw, online, temps, errors):
        self.lbl_diag_result.setToolTip("")
        if True:
            if success:
                total = self.joint_count
                compact = total != REVO3_ULTRA_JOINT_COUNT
                online_count = (online & ((1 << total) - 1)).bit_count()
                if online_count == 0:
                    self.diag_consecutive_failures += 1
                    self._last_motor_online = online
                    self._last_motor_temps = []
                    self._last_motor_fault_codes = []
                    self._servo_drag_stall_counts.clear()
                    self._servo_drag_first_stall_at.clear()
                    self._servo_drag_first_stall_seq.clear()
                    self._update_finger_collision_state()
                    self._update_motor_diagnostic_badges()
                    msg = f"FW: N/A | HW: {hw} | ⚠ 0/{total} Online"
                    self.lbl_diag_result.setStyleSheet("color: red; font-weight: bold;")
                    if self.diag_consecutive_failures >= 2:
                        logger.warning("[MotorControl] All motors offline. Connection might be lost.")
                        self.diag_timer.stop()
                        if self.shared_data:
                            self.shared_data.connection_lost.emit()
                    self.lbl_diag_result.setText(msg)
                    for panel in [self.info_panel, self.mit_info_panel]:
                        panel.update_info(hw=hw, online=online, temps=[], errors=[])
                    return

                self.diag_consecutive_failures = 0
                self._last_motor_online = online
                self._last_motor_temps = temps or []
                self._last_motor_fault_codes = errors or []
                self._update_active_drag_stall_guard(advance=True)

                # Build offline motor ID list
                offline_ids = [joint_id_label(i, compact) for i in range(total) if not (online & (1 << i))]
                if offline_ids:
                    online_str = f"⚠ {online_count}/{total} Online  Offline: {', '.join(offline_ids)}"
                else:
                    online_str = f"✅ {online_count}/{total} Online"

                # Find max temperature and which motor
                if temps:
                    max_temp = max(temps[:total])
                    max_mid = temps[:total].index(max_temp)
                    joint = joint_id_label(max_mid, compact)
                    temp_str = f"🌡 {tr('temp')}: {int(max_temp)}°C ({joint})"
                else:
                    temp_str = "🌡 N/A"
                if has_motor_over_temperature(errors, total):
                    temp_str += f" ⚠ {tr('overheat')}"

                # Count protection faults. Per-joint indicators still show warning states.
                if errors:
                    err_motors = [(i, e) for i, e in enumerate(errors[:total]) if e & MOTOR_DIAGNOSTIC_FAULT_MASK]
                    if err_motors:
                        err_parts = []
                        for i, e in err_motors[:4]:
                            err_names = decode_motor_fault_code(e)
                            err_parts.append(f"{joint_id_label(i, compact)}={'+'.join(err_names)}")

                        if len(err_motors) > 4:
                            err_parts.append(f"+{len(err_motors)-4} more")
                        err_str = f"❌ ERR: {', '.join(err_parts)}"
                    else:
                        err_str = "✅ No Errors"
                else:
                    err_str = ""
                self.lbl_diag_result.setToolTip("\n".join(filter(None, (online_str, temp_str, err_str))))

                fw = getattr(self._device_info, 'firmware_version', 'N/A') if hasattr(self, '_device_info') and self._device_info else 'N/A'

                # Build compact toolbar status (brief indicator)
                issues = []
                if offline_ids:
                    issues.append(f"{len(offline_ids)} offline")
                if errors and err_motors:
                    issues.append(f"{len(err_motors)} err")
                if has_motor_over_temperature(errors, total):
                    issues.append(tr("overheat"))

                if issues:
                    msg = f"FW: {fw} | HW: {hw} | ⚠ {', '.join(issues)}  |  {temp_str}"
                    self.lbl_diag_result.setStyleSheet("color: #e74c3c; font-weight: bold;")
                else:
                    msg = f"FW: {fw} | HW: {hw} | ✅ {online_count}/{total} Online  |  {temp_str}"
                    self.lbl_diag_result.setStyleSheet(f"color: {COLORS['primary']};")

                # Update individual motor UI badges
                self._update_motor_diagnostic_badges()

                self._update_finger_collision_state()
                self._update_collision_ui_timer()

            else:
                msg = hw  # error message is in hw
                self.lbl_diag_result.setStyleSheet("color: red; font-weight: bold;")
                self.diag_consecutive_failures += 1
                if self.diag_consecutive_failures >= 3:
                    logger.warning("[MotorControl] Diagnostic refresh failed 3 times. Connection might be lost.")
                    self.diag_timer.stop()
                    if self.shared_data:
                        self.shared_data.connection_lost.emit()

            self.lbl_diag_result.setText(msg)

            # Update info panels on all pages
            for panel in [self.info_panel, self.mit_info_panel]:
                panel.update_info(hw=hw, online=online, temps=temps, errors=errors)

    def update_texts(self):
        self.mode_label.setText(tr("mode") + ":")
        self.mode_combo.setItemText(0, tr("mode_position"))
        self.mode_combo.setItemText(1, tr("mode_current"))
        self.mode_combo.setItemText(2, tr("mode_impedance"))
        self.mode_combo.setItemText(3, tr("mode_damping"))
        self.mode_combo.setItemText(4, tr("mode_mit"))
        self.mode_combo.setItemText(5, tr("mode_trajectory"))
        self.open_all_btn.setText(tr("btn_open_all"))
        self.close_all_btn.setText(tr("btn_close_all"))
        self.zero_all_btn.setText(tr("btn_zero_all"))
        self.preset_btn.setText(tr("load_gesture"))
        for name, action in self.preset_actions.items():
            action.setText(tr("preset_" + name.lower()))
        self.dance_btn.setText(tr("gesture_dance"))
        self.auto_calib_cb.setText(tr("auto_calibration"))
        self.manual_calib_btn.setText(tr("btn_manual_calibration"))
        self.clear_faults_btn.setText(tr("clear_faults"))
        self.reset_finger_btn.setText(tr("reset_finger_defaults"))
        self.touch_screen_cb.setText(tr("touch_screen"))
        self.buzzer_cb.setText(tr("buzzer"))
        self.vibration_cb.setText(tr("vibration"))
        self.teaching_mode_button.update_texts()
        self._show_stop_state(self._stop_state)
        self.use_broadcast_id_cb.setText(tr("use_broadcast_id"))
        self.err_log_cb.setText(tr("motor_fault_log"))
        self.btn_read_diag.setText(tr("diag_read"))

        if hasattr(self, 'lbl_speed_or'):
            self.lbl_speed_or.setText(tr("or_speed") + "(rpm):")
        if hasattr(self, 'spin_speed'):
            self.spin_speed.setToolTip(tr("speed_priority_tooltip"))

        # Update finger group buttons
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        if hasattr(self, 'finger_groups'):
            for group in self.finger_groups.values():
                group.update_texts()
                if compact:
                    group.open_btn.setToolTip(tr("compact_presets_unverified"))
                    group.close_btn.setToolTip(tr("compact_presets_unverified"))
                    if self.joint_count == 16 and 12 in group.motor_ids:
                        group.run_finger_btn.setToolTip(tr("compact_thumb_trajectory_unverified"))
                title_key = getattr(group, "_compact_title_key", None)
                if title_key:
                    group.setTitle(tr(title_key))
        if hasattr(self, 'mit_groups'):
            for group in self.mit_groups.values():
                title_key = getattr(group, "_compact_title_key", None)
                if title_key:
                    group.setTitle(tr(title_key))
        for button in self._pose_buttons():
            button.setToolTip(tr("compact_presets_unverified") if compact else "")
        for button in (self.default_gesture_btn, self.manual_calib_btn, self.reset_finger_btn):
            button.setToolTip(tr("compact_calibration_unverified") if compact else "")
        if self.joint_count == 16:
            for groups, rows_attr in ((self.finger_groups, "motor_sliders"),
                                      (self.mit_groups, "motor_rows")):
                for group in groups.values():
                    for joint, row in getattr(group, rows_attr).items():
                        row.id_label.setText(compact_joint_label(joint, self.joint_count))

        # Update info panels
        for panel in [self.info_panel, self.mit_info_panel]:
            if hasattr(panel, 'update_texts'):
                panel.update_texts()

        # Update collision protection texts
        if hasattr(self, 'collision_enable_cb'):
            self.collision_enable_cb.setText(tr("collision_protection"))
            self.collision_label_err.setText(tr("collision_err_deg"))
            self.collision_label_cur.setText(tr("collision_cur_ma"))
            self.collision_label_debounce.setText(tr("collision_debounce"))
            self.collision_label_cache.setText(tr("collision_cache"))
            self.collision_label_auto_clear.setText(tr("collision_auto_clear"))
            self.collision_apply_btn.setText(tr("btn_apply"))
            self.collision_reset_btn.setText(tr("btn_reset_collision"))

            for i, (key, _) in enumerate(COLLISION_SOURCE_ITEMS):
                self.collision_source_combo.setItemText(i, tr(key))
            for i, (key, _) in enumerate(COLLISION_STRATEGY_ITEMS):
                self.collision_strategy_combo.setItemText(i, tr(key))

            self._update_collision_status_label()

    # ========================================================================
    # Mode switching
    # ========================================================================

    def _on_mode_changed(self, index):
        if self.current_mode != index:
            self._motion_epoch += 1
        if index != MODE_POSITION:
            self._stop_all_servo_drags()
        self.current_mode = index
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT

        if hasattr(self, 'traj_bar'):
            self.traj_bar.setVisible(index in (MODE_POSITION, MODE_TRAJECTORY))
            self.preset_btn.setVisible(index == MODE_TRAJECTORY)
            self.run_all_btn.setVisible(index == MODE_TRAJECTORY)
        for button in self._pose_buttons():
            button.setVisible(index in (MODE_POSITION, MODE_TRAJECTORY))

        if index <= MODE_DAMPING or index == MODE_TRAJECTORY:
            # Position / Current / Impedance / Damping / Trajectory -> motor slider page
            self.stack.setCurrentIndex(0)
            min_val, max_val, step, _ = MODE_RANGES[index]
            is_traj = (index == MODE_TRAJECTORY)
            for group in self.finger_groups.values():
                group.set_mode_range(min_val, max_val, step, index)
                group.run_finger_btn.setVisible(is_traj)
                group.open_btn.setVisible(not is_traj)
                group.close_btn.setVisible(not is_traj)
                group.open_btn.setEnabled(not compact)
                group.close_btn.setEnabled(not compact)
                if compact:
                    group.open_btn.setToolTip(tr("compact_presets_unverified"))
                    group.close_btn.setToolTip(tr("compact_presets_unverified"))
                for slider in group.motor_sliders.values():
                    slider.live_update = not is_traj
                    slider.run_btn.setVisible(is_traj)

        elif index == MODE_MIT:
            self.stack.setCurrentIndex(1)
        self._request_position_targets()

    def _request_position_targets(self):
        if self._feedback_after is not None:
            self._targets_pending = True
            return
        # Mode changes reset the spin boxes. Never treat their default zeros as feedback.
        self._targets_pending = bool(
            self.shared_data and self._motion_ready
            and self.current_mode in (MODE_POSITION, MODE_TRAJECTORY, MODE_MIT)
        )
        if self._targets_pending:
            status = self.shared_data.get_latest_revo3_motor()
            if status is not None:
                self._initialize_position_targets(status.positions_deg)

    def _initialize_position_targets(self, positions):
        if len(positions) != self.joint_count or not all(math.isfinite(v) for v in positions):
            return
        if self.current_mode == MODE_MIT:
            for group in self.mit_groups.values():
                for joint, row in group.motor_rows.items():
                    with QSignalBlocker(row.pos_spin):
                        row.pos_spin.setValue(positions[joint])
        else:
            for group in self.finger_groups.values():
                for joint, slider in group.motor_sliders.items():
                    slider.set_value_silent(positions[joint])
        self._targets_pending = False

    def _pose_buttons(self):
        return (
            self.open_all_btn, self.close_all_btn, self.btn_half, self.btn_third,
            self.btn_quarter, self.btn_fifth, self.btn_two_thirds,
            self.btn_three_quarters, self.btn_four_fifths,
        )

    # ========================================================================
    # Motor value callbacks
    # ========================================================================

    def _on_motor_value_changed(self, motor_id, value):
        device = self.device
        if not device or not self._motion_ready:
            return
        mode = self.current_mode
        if mode == MODE_POSITION and motor_id in self._active_servo_drags:
            self._update_servo_drag_target(motor_id, value)
            return
        slave_id = self.slave_id
        self._run_direct_motion_async(
            lambda: self._send_motor_command(device, slave_id, mode, motor_id, value), live_joint=motor_id
        )

    def _servo_drag_blocks_direct_command(self):
        return bool(
            self._servo_drag_priority_active
            or self._servo_drag_has_control_work()
        )

    def _servo_drag_has_control_work(self):
        return bool(
            self._active_servo_drags
            or self._servo_drag_starting
            or self._servo_drag_pending_stop
        )

    def _get_servo_drag_params(self):
        return {
            "kp": getattr(self, "spin_kp", None).value() if hasattr(self, "spin_kp") else SERVO_DRAG_DEFAULT_KP,
            "kd": getattr(self, "spin_kd", None).value() if hasattr(self, "spin_kd") else SERVO_DRAG_DEFAULT_KD,
            "vel_cap": (
                getattr(self, "spin_speed", None).value()
                if hasattr(self, "spin_speed") and self.spin_speed.value() > 0.0
                else SERVO_DRAG_DEFAULT_VEL_CAP_RPM
            ),
            "interval_ms": SERVO_DRAG_INTERVAL_MS,
            "filter_mode": SERVO_DRAG_FILTER_MODE,
            "omega": SERVO_DRAG_OMEGA,
            "idle_timeout_ms": SERVO_DRAG_IDLE_TIMEOUT_MS,
        }

    def _next_servo_drag_token(self):
        self._servo_drag_next_token += 1
        return self._servo_drag_next_token

    def _is_servo_drag_token_current(self, motor_id, token):
        return self._servo_drag_tokens.get(motor_id) == token

    def _clear_servo_drag_timing(self, motor_id):
        self._servo_drag_started_at.pop(motor_id, None)
        self._servo_drag_stall_counts.pop(motor_id, None)
        self._servo_drag_first_stall_at.pop(motor_id, None)
        self._servo_drag_first_stall_seq.pop(motor_id, None)

    async def _await_servo_drag_sdk(self, label, call_fn):
        result = call_fn()
        if inspect.isawaitable(result):
            return await asyncio.wait_for(result, timeout=3.0)
        return result

    def _run_servo_drag_async(self, motor_id, coro_fn):
        return run_control_async(lambda: self._run_servo_drag_locked(motor_id, coro_fn))

    def _run_direct_motion_async(self, coro_fn, *, live_joint=None):
        if not self._manual_allowed or self._teaching_active or self._dance_dialog is not None:
            return
        if self._targets_pending or self._feedback_after is not None:
            self.sig_motion_error.emit(tr("compact_feedback_required"))
            return
        if self._stop_state is not False or not self._motion_ready:
            self.sig_motion_error.emit(tr("compact_control_disabled"))
            return
        device, slave_id = self.device, self.slave_id
        mode, epoch = self.current_mode, self._motion_epoch
        limits_epoch = self._limits_epoch
        # Coalesce unsent edits per joint. Explicit commands separate input batches.
        key = None
        if live_joint is None:
            self._input_batch += 1
        else:
            key = (epoch, limits_epoch, self._input_batch, live_joint)
            with self._input_lock:
                already_queued = key in self._pending_inputs
                self._pending_inputs[key] = coro_fn
            if already_queued:
                return

        async def guarded():
            nonlocal key
            command = coro_fn
            with self._input_lock:
                if key is not None:
                    command = self._pending_inputs.pop(key)
                    key = None
                valid = (self.device is device and self.slave_id == slave_id and self.current_mode == mode
                         and self._motion_epoch == epoch and self._limits_epoch == limits_epoch
                         and self._stop_state is False)
            if valid:
                result = await command()
                if result is not False:
                    self.manual_commands.tick()
                if mode == MODE_TRAJECTORY and isinstance(result, getattr(sdk, "OperationHandle", ())):
                    self.sig_trajectory_started.emit(device, result)
                return result
            return False

        async def dispatch():
            try:
                return await self._run_motion_control_locked(guarded, direct=True)
            finally:
                # Drag ownership or cancellation can reject the command before guarded runs.
                if key is not None:
                    with self._input_lock:
                        self._pending_inputs.pop(key, None)

        return run_control_async(dispatch)

    def _supports_gesture_dance(self):
        return supports_gesture_dance(getattr(self.device, "hand", None), sdk)

    def stop_gesture_dance(self):
        if self._dance_dialog is None:
            return False
        self._dance_dialog.request_stop("disconnect or device cleanup")
        return True

    def _on_run_dance(self):
        device = self.device
        if (not self._manual_allowed or self._teaching_active or self._feedback_after is not None
                or self._stop_state is not False or not self._motion_ready
                or self._dance_dialog is not None or not self._supports_gesture_dance()):
            return
        if self._servo_drag_has_control_work():
            self.sig_motion_error.emit(tr("compact_stopping"))
            return
        self._motion_epoch += 1
        stop_requested = threading.Event()
        dialog = GestureDanceDialog(self, stop_requested)
        self._dance_dialog = dialog
        self.sig_dance_stage.connect(dialog.show_stage)
        shared_data = self.shared_data
        if shared_data is not None and device.hand.joint_layout.joint_count == 16:
            shared_data.begin_control_priority()
            dialog.finished.connect(lambda _result: shared_data.end_control_priority())
        self.dance_btn.setEnabled(False)
        dialog.show()

        def report_stage(stage):
            logger.info("Gesture dance stage: %s", stage)
            self.sig_dance_stage.emit(stage)

        async def execute():
            software_stop_enabled = None
            message = tr("gesture_dance_stopped")
            try:
                logger.info("Gesture dance requested for %s joints", device.hand.joint_layout.joint_count)
                device._close_servo()
                await run_gesture_dance(device.hand, sdk, stop_requested.is_set, report_stage)
                logger.info("Gesture dance completed and the return pose was verified")
                software_stop_enabled = False
                message = tr("gesture_dance_completed")
            except BaseException as error:
                message = (
                    tr("gesture_dance_stopped")
                    if isinstance(error, (InterruptedError, asyncio.CancelledError))
                    else str(error)
                )
                logger.warning("Gesture dance ended: %s: %s", type(error).__name__, error)
                try:
                    config = await asyncio.wait_for(device.get_config_snapshot(), timeout=2.0)
                    software_stop_enabled = config.software_stop_enabled
                    if isinstance(error, InterruptedError) and not software_stop_enabled:
                        message = tr("gesture_dance_stopped_ready")
                    logger.info("Gesture dance software stop readback: enabled=%s", software_stop_enabled)
                except Exception as readback_error:
                    logger.warning("Could not read software stop after gesture dance: %s", readback_error)
                if isinstance(error, asyncio.CancelledError):
                    raise
            finally:
                self.sig_dance_finished.emit(message, software_stop_enabled)

        run_control_async(lambda: self._run_motion_control_locked(execute))

    def _on_dance_finished(self, message, software_stop_enabled):
        if self._dance_dialog is not None:
            self._dance_dialog.accept()
            self._dance_dialog.deleteLater()
            self._dance_dialog = None
        self._motion_epoch += 1
        if not self._stop_pending:
            self._show_stop_state(software_stop_enabled)
        self.dance_btn.setEnabled(self._supports_gesture_dance())
        self.sig_motion_error.emit(message)

    async def _run_motion_control_locked(self, coro_fn, direct=False):
        lock = self._motion_control_lock
        if lock is None:
            lock = asyncio.Lock()
            self._motion_control_lock = lock
        async with lock:
            if direct and self._servo_drag_blocks_direct_command():
                logger.debug(
                    "[Motor] Dropping queued direct motion while Servo Drag owns control"
                )
                return False
            if direct and not self._motion_ready:
                return False
            try:
                return await coro_fn()
            except Exception as error:
                logger.warning("Motor operation failed: %s", error)
                self.sig_motion_error.emit(str(error))
                return False

    async def _run_servo_drag_locked(self, motor_id, coro_fn):
        lock = self._servo_drag_locks.get(motor_id)
        if lock is None:
            lock = asyncio.Lock()
            self._servo_drag_locks[motor_id] = lock
        async with lock:
            return await self._run_motion_control_locked(coro_fn)

    def _start_servo_drag(self, motor_id, value):
        if not self._manual_allowed or self._teaching_active or self._feedback_after is not None:
            return
        if self._dance_dialog is not None or self._stop_state is not False:
            return
        if self.current_mode != MODE_POSITION or not self.device or not self._motion_ready or self._targets_pending:
            return
        if motor_id in self._servo_drag_blocked_until_release:
            return
        if motor_id < len(self._collision_active) and self._collision_active[motor_id]:
            return
        token = self._next_servo_drag_token()
        self._servo_drag_tokens[motor_id] = token
        was_idle = not self._active_servo_drags
        self._active_servo_drags.add(motor_id)
        if was_idle:
            self._begin_servo_drag_control_priority()
        self._update_finger_collision_state()
        self._update_collision_ui_timer()
        self._servo_drag_starting.add(motor_id)
        self._servo_drag_latest_targets[motor_id] = value
        self._servo_drag_started_at[motor_id] = time.monotonic()
        self._servo_drag_stall_counts.pop(motor_id, None)
        self._servo_drag_first_stall_at.pop(motor_id, None)
        self._servo_drag_first_stall_seq.pop(motor_id, None)
        p = self._get_servo_drag_params()
        device = self.device
        slave_id = self.slave_id
        self._run_servo_drag_async(
            motor_id,
            lambda: self._start_servo_drag_task(device, slave_id, motor_id, value, p, token),
        )

    async def _start_servo_drag_task(self, device, slave_id, motor_id, value, params, token):
        try:
            if self.device is not device or self._stop_state is not False:
                raise RuntimeError(tr("compact_control_disabled"))
            if self.joint_count != REVO3_ULTRA_JOINT_COUNT and not getattr(device, "is_mock", False):
                from .sdk_adapter import require_ready_for_compact_control
                value = await require_ready_for_compact_control(device.hand, motor_id)
            if (self.device is not device or self._stop_state is not False or not self._motion_ready
                    or not self._is_servo_drag_token_current(motor_id, token)):
                raise RuntimeError(tr("compact_control_disabled"))
            await self._await_servo_drag_sdk(
                f"start M{motor_id:02d}",
                lambda: device.start_servo_drag(
                    slave_id,
                    motor_id,
                    value,
                    params["kp"],
                    params["kd"],
                    params["vel_cap"],
                    params["interval_ms"],
                    params["idle_timeout_ms"],
                    params["filter_mode"],
                    params["omega"],
                ),
            )
        except asyncio.TimeoutError:
            print(f"[ServoDrag] start M{motor_id:02d} timed out; clearing local drag state")
            self.sig_servo_drag_inactive.emit(motor_id, token)
            return
        except Exception as e:
            if not self._is_servo_drag_token_current(motor_id, token):
                raise
            if "collision protection is active" in str(e):
                self._block_servo_drag_until_release(motor_id)
            was_last_drag = len(self._active_servo_drags) == 1 and motor_id in self._active_servo_drags
            self._active_servo_drags.discard(motor_id)
            self._servo_drag_starting.discard(motor_id)
            self._servo_drag_latest_targets.pop(motor_id, None)
            self._clear_servo_drag_timing(motor_id)
            self._servo_drag_tokens.pop(motor_id, None)
            self._servo_drag_pending_stop.pop(motor_id, None)
            if was_last_drag:
                self._maybe_end_servo_drag_control_priority()
            self.sig_collision_active_fetched.emit(device, list(self._collision_active))
            if self.device is device:
                self.sig_motion_error.emit(str(e))
            raise

        if not self._is_servo_drag_token_current(motor_id, token):
            try:
                await self._call_cancel_servo_drag(device, slave_id, motor_id)
            except asyncio.TimeoutError:
                print(f"[ServoDrag] stale cancel M{motor_id:02d} timed out")
            return

        latest = self._servo_drag_latest_targets.get(motor_id, value)
        self._servo_drag_starting.discard(motor_id)
        pending_stop = self._servo_drag_pending_stop.get(motor_id)
        if pending_stop is not None:
            self._active_servo_drags.discard(motor_id)
            await self._stop_servo_drag_task(
                device, slave_id, motor_id, pending_stop, token
            )
            self.sig_collision_active_fetched.emit(device, list(self._collision_active))
            return
        if motor_id not in self._active_servo_drags:
            try:
                await self._await_servo_drag_sdk(
                    f"stop inactive M{motor_id:02d}",
                    lambda: device.stop_servo_drag(slave_id, motor_id, latest),
                )
            except asyncio.TimeoutError:
                print(f"[ServoDrag] inactive stop M{motor_id:02d} timed out; clearing local drag state")
            if self._is_servo_drag_token_current(motor_id, token):
                self._servo_drag_latest_targets.pop(motor_id, None)
                self._clear_servo_drag_timing(motor_id)
                self._servo_drag_tokens.pop(motor_id, None)
                self._servo_drag_pending_stop.pop(motor_id, None)
            return
        if latest != value:
            # Sync call; no await needed, writes directly to the shared cache.
            if not self._try_update_servo_drag(device, slave_id, motor_id, latest, token):
                return
        # No timer needed; SDK worker handles timing.

    def _try_update_servo_drag(self, device, slave_id, motor_id, value, token):
        if (self.device is not device or self._stop_state is not False
                or not self._is_servo_drag_token_current(motor_id, token)):
            return False
        try:
            device.update_servo_drag(slave_id, motor_id, value)
            self.drag_updates.tick()
            return True
        except Exception as e:
            msg = str(e)
            if "servo_drag is not active" in msg or "not active" in msg:
                print(f"[ServoDrag] update M{motor_id:02d} ignored because SDK stream is inactive")
            else:
                print(f"[ServoDrag] update M{motor_id:02d} failed: {e}")
            self.sig_servo_drag_inactive.emit(motor_id, token)
            return False

    def _update_servo_drag_target(self, motor_id, value):
        """Direct sync write to the SDK shared cache."""
        if self.current_mode != MODE_POSITION or not self.device or self._stop_state is not False:
            return
        if motor_id in self._servo_drag_blocked_until_release:
            return
        if motor_id < len(self._collision_active) and self._collision_active[motor_id]:
            self._handle_servo_drag_inactive(motor_id)
            return
        if motor_id not in self._active_servo_drags:
            return
        self._servo_drag_latest_targets[motor_id] = value
        if motor_id in self._servo_drag_starting:
            return
        self._try_update_servo_drag(self.device, self.slave_id, motor_id, value, self._servo_drag_tokens.get(motor_id))

    def _stop_servo_drag(self, motor_id, value):
        if self.current_mode != MODE_POSITION or not self.device:
            return
        if motor_id not in self._active_servo_drags:
            return
        final_value = value
        self._servo_drag_latest_targets[motor_id] = final_value
        self._servo_drag_pending_stop[motor_id] = final_value
        self._active_servo_drags.discard(motor_id)
        self._update_finger_collision_state()
        self._update_collision_ui_timer()
        token = self._servo_drag_tokens.get(motor_id)
        if motor_id in self._servo_drag_starting:
            return
        device = self.device
        slave_id = self.slave_id
        self._run_servo_drag_async(
            motor_id,
            lambda: self._stop_servo_drag_task(device, slave_id, motor_id, final_value, token),
        )

    def _cancel_servo_drag_locally(self, motor_id, restore_control_priority=True):
        if motor_id not in self._active_servo_drags and motor_id not in self._servo_drag_starting:
            return
        token = self._servo_drag_tokens.get(motor_id)
        was_last_drag = len(self._active_servo_drags) == 1 and motor_id in self._active_servo_drags
        self._active_servo_drags.discard(motor_id)
        self._servo_drag_starting.discard(motor_id)
        self._servo_drag_latest_targets.pop(motor_id, None)
        self._clear_servo_drag_timing(motor_id)
        self._servo_drag_tokens.pop(motor_id, None)
        self._servo_drag_pending_stop.pop(motor_id, None)
        if was_last_drag and restore_control_priority:
            self._end_servo_drag_control_priority()
        self._update_finger_collision_state()
        self._update_collision_ui_timer()
        if self.device and token is not None:
            device = self.device
            slave_id = self.slave_id
            self._run_servo_drag_async(
                motor_id,
                lambda: self._cancel_servo_drag_task(device, slave_id, motor_id, token),
            )

    def _block_servo_drag_until_release(self, motor_id):
        self._servo_drag_blocked_until_release.add(motor_id)

    def _release_servo_drag_block(self, motor_id):
        self._servo_drag_blocked_until_release.discard(motor_id)

    def _accept_servo_drag_inactive(self, motor_id, token):
        if self._is_servo_drag_token_current(motor_id, token):
            self._handle_servo_drag_inactive(motor_id)

    def _handle_servo_drag_inactive(self, motor_id):
        if motor_id not in self._active_servo_drags and motor_id not in self._servo_drag_starting:
            self._poll_collision_state(force=True)
            return
        self._block_servo_drag_until_release(motor_id)
        self._cancel_servo_drag_locally(motor_id)
        self._poll_collision_state(force=True)

    def _handle_servo_drag_stopped(self, motor_id, token):
        if not self._is_servo_drag_token_current(motor_id, token):
            return
        self._servo_drag_starting.discard(motor_id)
        self._servo_drag_latest_targets.pop(motor_id, None)
        self._clear_servo_drag_timing(motor_id)
        self._servo_drag_tokens.pop(motor_id, None)
        self._servo_drag_pending_stop.pop(motor_id, None)
        self._update_finger_collision_state()
        self._update_collision_ui_timer()
        self._poll_collision_state(force=True)
        self._maybe_end_servo_drag_control_priority()

    async def _stop_servo_drag_task(self, device, slave_id, motor_id, value, token):
        current_token = self._servo_drag_tokens.get(motor_id)
        if current_token != token:
            return
        try:
            await self._await_servo_drag_sdk(
                f"stop M{motor_id:02d}",
                lambda: device.stop_servo_drag(slave_id, motor_id, value),
            )
        except Exception as error:
            logger.warning("Servo stop failed for J%s: %s", motor_id, error)
            try:
                await self._call_cancel_servo_drag(device, slave_id, motor_id)
            except Exception as cancel_error:
                logger.warning("Servo cancellation failed for J%s: %s", motor_id, cancel_error)
                self.sig_drag_failure.emit(device, f"{tr('stop_unknown')} J{motor_id}: {cancel_error}")
        finally:
            self.sig_servo_drag_stopped.emit(motor_id, token)

    async def _cancel_servo_drag_task(self, device, slave_id, motor_id, token):
        try:
            await self._call_cancel_servo_drag(device, slave_id, motor_id)
        except Exception as error:
            detail = str(error) or type(error).__name__
            logger.warning("Servo cancellation failed for J%s: %s", motor_id, detail)
            self.sig_drag_failure.emit(device, f"{tr('stop_unknown')} J{motor_id}: {detail}")

    async def _call_cancel_servo_drag(self, device, slave_id, motor_id):
        cancel_fn = getattr(device, "cancel_servo_drag", None) or getattr(device, "cancel_drag", None)
        if not callable(cancel_fn):
            raise RuntimeError('Servo cancellation unavailable')
        await self._await_servo_drag_sdk(
            f"cancel M{motor_id:02d}",
            lambda: cancel_fn(slave_id, motor_id),
        )

    def _stop_all_servo_drags(self):
        for motor_id in list(self._active_servo_drags):
            target = 0.0
            for group in self.finger_groups.values():
                if motor_id in group.motor_sliders:
                    target = group.motor_sliders[motor_id].spin.value()
                    break
            self._stop_servo_drag(motor_id, target)
        self._active_servo_drags.clear()
        self._servo_drag_starting.clear()
        self._servo_drag_blocked_until_release.clear()
        self._servo_drag_stall_counts.clear()
        self._servo_drag_started_at.clear()
        self._servo_drag_first_stall_at.clear()
        self._servo_drag_first_stall_seq.clear()
        self._update_finger_collision_state()
        self._update_collision_ui_timer()

    def _begin_servo_drag_control_priority(self):
        if self._servo_drag_priority_active:
            return
        self._servo_drag_priority_active = True
        motor_freq = None
        if threading.current_thread() is not threading.main_thread():
            self.sig_control_priority.emit(True, motor_freq or 0)
            return
        if self.shared_data and hasattr(self.shared_data, "begin_control_priority"):
            if motor_freq is not None:
                self.shared_data.begin_control_priority(motor_freq=motor_freq)
            else:
                self.shared_data.begin_control_priority()

    def _end_servo_drag_control_priority(self):
        if not self._servo_drag_priority_active:
            return
        self._servo_drag_priority_active = False
        if threading.current_thread() is not threading.main_thread():
            self.sig_control_priority.emit(False, 0)
            return
        if self.shared_data and hasattr(self.shared_data, "end_control_priority"):
            self.shared_data.end_control_priority()

    def _maybe_end_servo_drag_control_priority(self):
        if self._servo_drag_has_control_work():
            return
        self._end_servo_drag_control_priority()

    def _set_servo_drag_control_priority(self, enabled, motor_freq=0):
        if enabled:
            if self.shared_data and hasattr(self.shared_data, "begin_control_priority"):
                if motor_freq > 0:
                    self.shared_data.begin_control_priority(motor_freq=motor_freq)
                else:
                    self.shared_data.begin_control_priority()
        else:
            if self.shared_data and hasattr(self.shared_data, "end_control_priority"):
                self.shared_data.end_control_priority()

    async def _send_motor_command(self, device, slave_id, mode, motor_id, value):
        if self.device is not device or self.slave_id != slave_id or self.current_mode != mode:
            return
        try:
            if self._servo_drag_blocks_direct_command():
                logger.debug(
                    "[Motor] Dropping queued direct command for M%02d while Servo Drag owns control",
                    motor_id,
                )
                return
            if mode == MODE_POSITION:
                return await device.set_joint_position(slave_id, motor_id, value)
            elif mode == MODE_CURRENT:
                return await device.set_joint_current(slave_id, motor_id, value)
            elif mode == MODE_IMPEDANCE:
                # ControlMode.Impedance=4, param = coefficient × 100
                return await device.single_joint_control(slave_id, motor_id, 4, round(value * 100))
            elif mode == MODE_DAMPING:
                # ControlMode.Damping=5, param = coefficient × 100
                return await device.single_joint_control(slave_id, motor_id, 5, round(value * 100))
        except Exception as e:
            print(f"[Motor] Send command failed (motor {motor_id}): {e}")
            if self.device is device:
                self.sig_motion_error.emit(str(e))
            return False

    def _on_mit_value_changed(self, motor_id, params):
        device = self.device
        if not device or not self._motion_ready:
            return
        slave_id = self.slave_id
        self._run_direct_motion_async(
            lambda: self._send_mit_command(device, slave_id, motor_id, params), live_joint=motor_id
        )

    async def _send_mit_command(self, device, slave_id, motor_id, params):
        if self.device is not device or self.slave_id != slave_id or self.current_mode != MODE_MIT:
            return
        try:
            return await device.set_joint_mit(
                slave_id, motor_id,
                params['position'], params['velocity'], params['current'],
                params['kp'], params['kd']
            )
        except Exception as e:
            print(f"[Motor] MIT command failed (motor {motor_id}): {e}")
            if self.device is device:
                self.sig_motion_error.emit(str(e))
            return False

    def _on_mit_apply_all_gains(self):
        kp = self.mit_global_kp.value()
        kd = self.mit_global_kd.value()
        for group in self.mit_groups.values():
            for row in group.motor_rows.values():
                row.set_gains_silent(kp, kd)

    # ========================================================================
    # Status updates from SharedDataManager (non-blocking buffer reads)
    # ========================================================================

    def _track_trajectory(self, device, handle):
        if self.device is device:
            self._trajectories.append(handle)

    def _poll_trajectories(self):
        # The SDK owns the transport during a trajectory. Poll local state only.
        for handle in self._trajectories.copy():
            state = handle.state
            if state in (sdk.OperationState.Pending, sdk.OperationState.Running):
                continue
            self._trajectories.remove(handle)
            if state in (sdk.OperationState.Failed, sdk.OperationState.Indeterminate):
                self.sig_motion_error.emit(f"{state}: {handle.error or '-'}")
        return bool(self._trajectories)

    def _update_status_from_shared(self):
        """Update motor status from shared data manager (non-blocking read)"""
        if self._trajectories and self._poll_trajectories():
            self.fps_badge.setText(tr("trajectory_feedback_paused"))
            return
        if not self.shared_data or not self.isVisible():
            return

        try:
            if hasattr(self, "fps_badge") and self.fps_badge is not None:
                motor_fps = self.shared_data.get_motor_fps() if self.shared_data else 0.0
                if motor_fps > 0:
                    fps_text = f"FPS: {motor_fps:.1f}"
                else:
                    fps_text = "FPS: --"
                if self.fps_badge.text() != fps_text:
                    self.fps_badge.setText(fps_text)

            status = self.shared_data.get_latest_revo3_motor()
            if not status:
                return
            if self._feedback_after is not None:
                if self.shared_data.get_latest_revo3_motor_sequence() <= self._feedback_after:
                    return
                self._feedback_after = None
                self._request_position_targets()
            elif self._targets_pending:
                self._initialize_position_targets(status.positions_deg)
            if self._last_motor_online == 0:
                return
            status_sequence = (
                self.shared_data.get_latest_revo3_motor_sequence()
                if hasattr(self.shared_data, "get_latest_revo3_motor_sequence")
                else 0
            )
            is_new_sample = status_sequence != self._last_motor_status_sequence
            if is_new_sample:
                self._last_motor_status_sequence = status_sequence
                self._last_motor_status_sample_time = time.monotonic()

            # Choose values based on mode
            if self.current_mode == MODE_POSITION:
                values = status.positions_deg
            elif self.current_mode == MODE_CURRENT:
                values = status.currents_ma
            elif self.current_mode == MODE_MIT:
                values = status.positions_deg  # Show position as primary status for MIT
            elif self.current_mode == MODE_TRAJECTORY:
                values = status.positions_deg
            else:
                values = []

            # Update motor slider groups in modes with position or current feedback.
            if self.current_mode in (MODE_POSITION, MODE_CURRENT, MODE_TRAJECTORY):
                for group in self.finger_groups.values():
                    for mid in group.motor_ids:
                        if mid < len(values):
                            group.update_motor_status(mid, values[mid])

            # Update MIT groups
            elif self.current_mode == MODE_MIT:
                for group in self.mit_groups.values():
                    for mid in group.motor_ids:
                        if mid < len(values):
                            group.update_motor_status(mid, values[mid])

            self._poll_collision_state()

        except Exception as e:
            print(f"[Motor] Update status failed: {e}")

    # ========================================================================
    # Device management
    # ========================================================================

    def set_device(self, device, slave_id, device_info=None, shared_data=None):
        """Set device for Revo3 motor control. Uses SharedDataManager for status polling."""
        self._feedback_after = None
        self._manual_allowed = True
        self._trajectories.clear()
        self.teaching_mode_button.show_state(None)
        self.shared_data = shared_data
        self._device = device
        self._slave_id = slave_id
        self._device_info = device_info
        self._teaching_active = False
        self._collision_enabled = False
        self._collision_poll_in_flight = False
        self.collision_enable_cb.setEnabled(True)
        self.collision_enable_cb.setChecked(False)
        self._update_collision_widgets_enabled()
        self._configure_joint_layout(getattr(device, "joint_layout", None))
        motion = getattr(getattr(device, "hand", None), "motion", None)
        self.preset_btn.setEnabled(hasattr(sdk, "Gesture") and callable(getattr(motion, "gesture_positions_deg", None)))
        has_touch = device_has_touch_hardware(device, device_info)
        for panel in (self.info_panel, self.mit_info_panel):
            panel.lbl_touch_layout.setVisible(has_touch)
        self.dance_btn.setEnabled(self._supports_gesture_dance())
        compact = self.joint_count != REVO3_ULTRA_JOINT_COUNT
        self._motion_epoch += 1
        self._stop_request = None
        self._show_stop_state(None)
        self._motion_ready = False
        for group in (*self.finger_groups.values(), *self.mit_groups.values()):
            group.setEnabled(False)
        self.diag_consecutive_failures = 0
        if device and shared_data:
            self.update_timer.start()
            self._update_collision_ui_timer()
            # Populate FW/SN from device_info into info panels
            if device_info:
                fw = getattr(device_info, 'firmware_version', '') or ''
                sn = getattr(device_info, 'serial_number', '') or ''
                model = getattr(device_info, 'model', None)
                sku = getattr(device_info, 'hand_side', None)
                touch_layout = touch_layout_display_name(device) if has_touch else "--"
                if compact:
                    sku = getattr(device_info, "product_code", None) or tr("connection_product_unknown")
                    is_touch = enum_display_name(model) in ("ProTouch", "BasicTouch")
                    feature = tr("connection_model_touch" if is_touch else "connection_model_basic")
                    model = f"{feature} · {self.joint_count} DOF"
                    if has_touch:
                        touch_layout = tr("compact_touch_unverified")
                for panel in [self.info_panel, self.mit_info_panel]:
                    panel.update_info(
                        fw=fw,
                        sn=sn,
                        model=model,
                        sku=sku,
                        touch_layout=touch_layout,
                    )
            # Initial diagnostics read + start periodic refresh
            QTimer.singleShot(500, self._on_read_diagnostics)
            self.diag_timer.start()

            # Sync hardware toggles via 2.0 DeviceConfig API
            epoch = self._motion_epoch

            async def fetch_toggles():
                if self.device is not device:
                    return
                try:
                    config = await device.get_config_snapshot()
                    self.sig_toggles_fetched.emit(device, (epoch, config))
                except Exception as e:
                    print(f"[Settings] Failed to sync toggles: {e}")
                    if self.device is device:
                        self.sig_motion_error.emit(str(e))

            run_async(fetch_toggles)
        else:
            self.update_timer.stop()
            self.diag_timer.stop()
            self.collision_ui_timer.stop()

    def _on_initial_config_fetched(self, device, config):
        if self.device is not device:
            return
        self.apply_joint_config(config)
        ac = config.power_on_auto_calibration_enabled
        ts = getattr(config, 'touch_screen_enabled', getattr(config, 'touch_screen', self.touch_screen_cb.isChecked()))
        bz = getattr(config, 'buzzer_enabled', getattr(config, 'buzzer', self.buzzer_cb.isChecked()))
        vib = getattr(config, 'vibration_enabled', getattr(config, 'vibration', self.vibration_cb.isChecked()))
        self.teaching_mode_button.show_state(teaching_mode_state(config))
        es = getattr(config, 'software_stop_enabled', getattr(config, 'software_estop', None))
        ub = getattr(config, 'use_broadcast_id', self.use_broadcast_id_cb.isChecked())
        self._update_toggles_ui(ac, ts, bz, vib, es, ub)

    def _reset_mit_inputs(self):
        for group in self.mit_groups.values():
            for row in group.motor_rows.values():
                for spin in (row.pos_spin, row.vel_spin, row.cur_spin, row.kp_spin, row.kd_spin):
                    with QSignalBlocker(spin):
                        spin.setValue(0)
                row.status_label.setText("--")

    def clear_device(self):
        self._feedback_after = None
        self._manual_allowed = True
        self._teaching_active = False
        self._trajectories.clear()
        self.teaching_mode_button.show_state(None)
        self._motion_epoch += 1
        self._stop_request = None
        self._show_stop_state(None)
        self._targets_pending = False
        self._reset_mit_inputs()
        self.stop_gesture_dance()
        self.preset_btn.setEnabled(False)
        self.dance_btn.setEnabled(False)
        for group in self.finger_groups.values():
            for slider in group.motor_sliders.values():
                slider.position_limits = None
                slider._traj_throttle_timer.stop()
                slider._traj_pending_value = None
                slider.status_label.setText("--")
        self._stop_all_servo_drags()
        # The connection teardown releases SDK control ownership. Do not carry
        # pending tokens or local priority state into the next connection.
        self._servo_drag_pending_stop.clear()
        self._servo_drag_tokens.clear()
        self._servo_drag_priority_active = False
        self.update_timer.stop()
        self.diag_timer.stop()
        self.collision_ui_timer.stop()
        if hasattr(self, "fps_badge") and self.fps_badge is not None:
            fps_text = "FPS: --"
            if self.fps_badge.text() != fps_text:
                self.fps_badge.setText(fps_text)
        self.diag_consecutive_failures = 0
        self._collision_active = [False] * self.joint_count
        self._servo_drag_stall_counts.clear()
        self._servo_drag_started_at.clear()
        self._servo_drag_first_stall_at.clear()
        self._servo_drag_first_stall_seq.clear()
        self._last_motor_online = None
        self._last_motor_temps = []
        self._last_motor_fault_codes = []
        self._last_finger_state_signature = None
        self._last_finger_state_log_signature = None
        self._last_finger_state_log_time = 0.0
        self._last_motor_status_sequence = 0
        self._last_motor_status_sample_time = 0.0
        self._last_motor_fault_debug_signature = None
        self._last_motor_fault_debug_log_time = 0.0
        self._update_collision_status_label()
        self._update_finger_collision_state()
        self.shared_data = None
        self._device = None
        # Clear all info panels
        for panel in [self.info_panel, self.mit_info_panel]:
            panel.clear_info()

    def _update_toggles_ui(self, ac, ts, bz, vib, es, ub):
        self.auto_calib_cb.blockSignals(True)
        self.touch_screen_cb.blockSignals(True)
        self.buzzer_cb.blockSignals(True)
        self.vibration_cb.blockSignals(True)
        self.software_e_stop_cb.blockSignals(True)
        self.use_broadcast_id_cb.blockSignals(True)

        self.auto_calib_cb.setChecked(ac)
        self.touch_screen_cb.setChecked(ts)
        self.buzzer_cb.setChecked(bz)
        self.vibration_cb.setChecked(vib)
        self._show_stop_state(es)
        self.use_broadcast_id_cb.setChecked(ub)

        self.auto_calib_cb.blockSignals(False)
        self.touch_screen_cb.blockSignals(False)
        self.buzzer_cb.blockSignals(False)
        self.vibration_cb.blockSignals(False)
        self.software_e_stop_cb.blockSignals(False)
        self.use_broadcast_id_cb.blockSignals(False)

    # ========================================================================
    # Global actions
    # ========================================================================

    def _position_targets_allowed(self, targets):
        items = targets.items() if isinstance(targets, dict) else enumerate(targets)
        limits_by_joint = {
            joint: slider.position_limits
            for group in self.finger_groups.values()
            for joint, slider in group.motor_sliders.items()
        }
        for joint, target in items:
            limits = limits_by_joint.get(joint)
            if limits is None:
                self.sig_motion_error.emit(tr("compact_feedback_required"))
                return False
            lo, hi = limits
            if not (lo <= target <= hi):
                self.sig_motion_error.emit(
                    tr("position_target_rejected").format(
                        joint=joint, target=target, minimum=lo, maximum=hi
                    )
                )
                logger.warning(
                    "[Motor] Position target blocked: J%d target %s° outside [%s°, %s°]",
                    joint, target, lo, hi,
                )
                return False
        return True

    def _on_finger_action(self, finger_name, action):
        """Handle per-finger Open/Close button click."""
        if (self.current_mode != MODE_POSITION or not self.device
                or self.joint_count != REVO3_ULTRA_JOINT_COUNT):
            return
        group = self.finger_groups.get(finger_name)
        if not group:
            return
        device, slave_id = self.device, self.slave_id
        finger_targets = {}
        for mid in group.motor_sliders:
            target = get_motor_open_position(mid) if action == "open" else get_motor_close_position(mid)
            finger_targets[mid] = target
        if not self._position_targets_allowed(finger_targets):
            return
        for mid, target in finger_targets.items():
            group.motor_sliders[mid].set_value_silent(target)
        joints = sorted(finger_targets)
        values = [finger_targets[joint] for joint in joints]
        if joints[0] == 16:
            self._run_direct_motion_async(lambda: device.thumb_control(slave_id, 0, values))
        else:
            finger = 4 - joints[0] // 4
            self._run_direct_motion_async(lambda: device.finger_control(slave_id, finger, 0, values))

    def _move_all_to_ratio(self, ratio):
        """Move all motors to a specific ratio of their max position (0.0=open, 1.0=close)"""
        if (not self.device or self.joint_count != REVO3_ULTRA_JOINT_COUNT
                or self.current_mode not in (MODE_POSITION, MODE_TRAJECTORY)):
            return

        device, slave_id = self.device, self.slave_id
        targets = [0.0] * get_revo3_motor_count()
        for name, group in self.finger_groups.items():
            for mid, slider in group.motor_sliders.items():
                open_pos = get_motor_open_position(mid)
                close_pos = get_motor_close_position(mid)
                targets[mid] = open_pos + (close_pos - open_pos) * ratio
        if not self._position_targets_allowed(targets):
            return
        for group in self.finger_groups.values():
            for mid, slider in group.motor_sliders.items():
                slider.set_value_silent(targets[mid])

        if self.current_mode == MODE_POSITION:
            self._run_direct_motion_async(
                lambda: device.set_all_motor_positions(slave_id, targets)
            )
        elif self.current_mode == MODE_TRAJECTORY:
            p = self._get_traj_params()
            if p['speed'] > 0:
                self._run_direct_motion_async(
                    lambda: device.move_hand_with_speed_and_gains(
                        slave_id, targets, p['speed'], p['dt'], p['kp'], p['kd']
                    )
                )
            else:
                self._run_direct_motion_async(
                    lambda: device.move_hand_with_gains(
                        slave_id, targets, p['T'], p['dt'], p['kp'], p['kd']
                    )
                )

    def _open_all(self):
        """Open hand: flexion joints → 0°, abduction/rotation → neutral (0°)"""
        print("[MotorControlPanel] 'Open All' (全部张开) clicked")
        self._move_all_to_ratio(0.0)

    def _close_all(self):
        """Close hand: flexion joints → max, abduction/rotation → neutral (0°)"""
        print("[MotorControlPanel] 'Close All' (全部闭合) clicked")
        self._move_all_to_ratio(1.0)

    def _default_gesture(self):
        """Invoke hardware default gesture via reset_default_gesture"""
        print("[MotorControlPanel] 'Default Gesture' clicked")
        if not self.device:
            return
        device, slave_id = self.device, self.slave_id
        self._run_direct_motion_async(
            lambda: device.reset_finger_defaults(slave_id)
        )

    def _zero_all(self):
        """All controls -> 0"""
        device = self.device
        if not device:
            return
        if self._dance_dialog is not None:
            logger.info("Ignoring Zero All while the gesture dance owns motion control")
            return
        if not self._motion_ready:
            self.sig_motion_error.emit(tr("compact_feedback_required"))
            return
        slave_id = self.slave_id
        mode = self.current_mode
        logger.info("Zero All requested in GUI mode %s", mode)

        def guarded(coro_factory):
            async def run():
                if self.device is not device or self.slave_id != slave_id or self.current_mode != mode:
                    return
                return await coro_factory()
            return run

        if mode in (MODE_POSITION, MODE_CURRENT, MODE_IMPEDANCE, MODE_DAMPING, MODE_TRAJECTORY):
            targets = [0.0] * self.joint_count
            if mode in (MODE_POSITION, MODE_TRAJECTORY) and not self._position_targets_allowed(targets):
                return
            if mode in (MODE_POSITION, MODE_TRAJECTORY) and self.joint_count != REVO3_ULTRA_JOINT_COUNT:
                if any(not slider.position_limits or not slider.position_limits[0] <= 0.0 <= slider.position_limits[1]
                       for group in self.finger_groups.values() for slider in group.motor_sliders.values()):
                    self.sig_motion_error.emit(tr("compact_zero_outside_limits"))
                    return
            for group in self.finger_groups.values():
                for slider in group.motor_sliders.values():
                    slider.set_value_silent(0.0)

            if mode == MODE_POSITION:
                self._run_direct_motion_async(
                    guarded(lambda: device.set_all_motor_positions(slave_id, targets))
                )
            elif mode == MODE_CURRENT:
                self._run_direct_motion_async(
                    guarded(lambda: device.set_all_motor_currents(slave_id, targets))
                )
            elif mode in (MODE_IMPEDANCE, MODE_DAMPING):
                mode_val = 4 if mode == MODE_IMPEDANCE else 5
                params = [0] * self.joint_count
                self._run_direct_motion_async(
                    guarded(lambda: device.multi_joint_control(slave_id, mode_val, params))
                )
            elif mode == MODE_TRAJECTORY:
                p = self._get_traj_params()
                if p['speed'] > 0:
                    self._run_direct_motion_async(
                        guarded(lambda: device.move_hand_with_speed_and_gains(
                            slave_id, targets, p['speed'], p['dt'], p['kp'], p['kd'],
                        ))
                    )
                else:
                    self._run_direct_motion_async(
                        guarded(lambda: device.move_hand_with_gains(
                            slave_id, targets, p['T'], p['dt'], p['kp'], p['kd'],
                        ))
                    )

        elif mode == MODE_MIT:
            targets = [0.0] * self.joint_count
            if not self._position_targets_allowed(targets):
                return
            if self.joint_count != REVO3_ULTRA_JOINT_COUNT:
                if any(
                    not row.pos_spin.minimum() <= 0.0 <= row.pos_spin.maximum()
                    for group in self.mit_groups.values()
                    for row in group.motor_rows.values()
                ):
                    self.sig_motion_error.emit(tr("compact_zero_outside_limits"))
                    return
            for group in self.mit_groups.values():
                group.zero_all()
            # Send batch zeroes
            self._run_direct_motion_async(
                guarded(lambda: device.set_all_mit_params(
                    slave_id, targets, targets, targets, targets, targets
                ))
            )

    # ========================================================================
    # Trajectory Execution
    # ========================================================================

    def _get_traj_params(self):
        """Helper to get global trajectory params"""
        return {
            'T': self.spin_T.value() / 1000.0,
            'speed': self.spin_speed.value(),
            'dt': self.spin_dt.value() / 1000.0,
            'kp': self.spin_kp.value(),
            'kd': self.spin_kd.value()
        }

    def _on_run_motor_trajectory(self, motor_id, target):
        device = self.device
        if not device or self.current_mode != MODE_TRAJECTORY:
            return
        slave_id = self.slave_id
        p = self._get_traj_params()

        async def run_trajectory():
            if self.device is not device or self.slave_id != slave_id or self.current_mode != MODE_TRAJECTORY:
                return
            return await move_joint(slave_id, motor_id, target, amount, p['dt'], p['kp'], p['kd'])

        if p['speed'] > 0:
            move_joint = device.move_joint_with_speed_and_gains
            amount = p['speed']
        else:
            move_joint = device.move_joint_with_gains
            amount = p['T']
        self._run_direct_motion_async(run_trajectory, live_joint=motor_id)

    def _on_run_finger_trajectory(self, finger_name, targets_dict):
        device, slave_id = self.device, self.slave_id
        if not device or self.current_mode != MODE_TRAJECTORY or not self._motion_ready:
            return
        if self.joint_count == 13:
            # This layout presents a single group containing every joint.
            self._on_run_all()
            return
        group = self.finger_groups.get(finger_name)
        if not group or set(targets_dict) != set(group.motor_ids):
            return
        if not self._position_targets_allowed(targets_dict):
            return
        joints = sorted(group.motor_ids)
        width = 3 if self.joint_count == 16 else 4
        finger = 4 - joints[0] // width
        if finger == 0 and self.joint_count == 16:
            self.sig_motion_error.emit(tr("compact_thumb_trajectory_unverified"))
            return
        targets = [targets_dict[joint] for joint in joints]
        p = self._get_traj_params()
        if p["speed"] > 0:
            move, amount = device.move_finger_with_speed_and_gains, p["speed"]
        else:
            move, amount = device.move_finger_with_gains, p["T"]
        self._run_direct_motion_async(
            lambda: move(slave_id, finger or None, targets, amount, p["dt"], p["kp"], p["kd"])
        )

    def _load_gesture(self, name):
        """Populate trajectory inputs without sending a command."""
        if not self.device or self.current_mode != MODE_TRAJECTORY or self._dance_dialog is not None:
            return
        if not self._motion_ready:
            self.sig_motion_error.emit(tr("compact_feedback_required"))
            return
        try:
            targets = self.device.hand.motion.gesture_positions_deg(getattr(sdk.Gesture, name))
        except Exception as error:
            self.sig_motion_error.emit(str(error))
            return
        if len(targets) != self.joint_count or not self._position_targets_allowed(targets):
            return
        self._targets_pending = False
        for group in self.finger_groups.values():
            for joint, slider in group.motor_sliders.items():
                slider.set_value_silent(targets[joint])

    def _on_run_all(self):
        device = self.device
        if not device or self.current_mode != MODE_TRAJECTORY:
            return
        if not self._motion_ready or self._targets_pending:
            self.sig_motion_error.emit(tr("compact_feedback_required"))
            return
        slave_id = self.slave_id
        p = self._get_traj_params()
        targets = [0.0] * self.joint_count
        for group in self.finger_groups.values():
            for mid, slider in group.motor_sliders.items():
                targets[mid] = slider.spin.value()

        async def run_all():
            if self.device is not device or self.slave_id != slave_id or self.current_mode != MODE_TRAJECTORY:
                return
            if p['speed'] > 0:
                return await device.move_hand_with_speed_and_gains(
                    slave_id, targets, p['speed'], p['dt'], p['kp'], p['kd']
                )
            else:
                return await device.move_hand_with_gains(
                    slave_id, targets, p['T'], p['dt'], p['kp'], p['kd']
                )

        self._run_direct_motion_async(run_all)
