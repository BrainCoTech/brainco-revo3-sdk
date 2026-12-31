"""Revo3-only mock device for GUI debugging."""

import math
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
import sys

sys.path.insert(0, str(Path(__file__).parent.parent))
from common_imports import sdk
from .sdk_adapter import group_joints


REVO3_ULTRA_JOINT_COUNT = 21
# Runtime counts observed on the validated array_5000_* fixture, not protocol capacities.
ARRAY_5000_TOUCH_POINT_COUNTS = [53, 56, 22, 21, 27, 21, 27, 21, 27, 21, 27]

# MockDeviceInfo reports a right hand, so force-mode mock points use the
# documented right-hand per-point ranges. The SDK exposes the values in mN.
ARRAY_5000_FORCE_LIMITS_RAW = [
    226, 63, 113, 236, 141, 236, 141, 236, 141, 236, 141,
]

PRESSURE_ARRAY_FORCE_LIMIT_MN = 20000.0
PRESSURE_ARRAY_ADC_MAX = 4096.0


def _sdk_attr(enum_name: str, fallback):
    if sdk is None:
        return fallback
    enum = getattr(sdk, enum_name, None)
    return enum if enum is not None else fallback


def _sdk_enum_member(enum_name: str, names, fallback):
    enum_type = _sdk_attr(enum_name, None)
    if enum_type is None:
        return fallback
    for name in names:
        member = getattr(enum_type, name, None)
        if member is not None:
            return member
    return fallback


def mock_model(mock_type):
    kind = (mock_type or "ut1").lower().replace("_", "-")
    if sdk is None:
        return 21
    if kind in ("ub1", "ud1"):
        return sdk.Revo3Model.Ultra
    if kind in ("uv1", "uv2", "uv3", "uv4", "uv5", "uv6"):
        return sdk.Revo3Model.UltraVisionTouch
    if kind == "pb1":
        return sdk.Revo3Model.Pro
    if kind in ("ut1", "ut2", "uf1", "uf2", "uf3"):
        return sdk.Revo3Model.UltraTouch
    if kind == "pt1":
        return sdk.Revo3Model.ProTouch
    if kind == "db1":
        return sdk.Revo3Model.Basic
    if kind == "dt1":
        return sdk.Revo3Model.BasicTouch
    return sdk.Revo3Model.UltraTouch


@dataclass
class MockDeviceInfo:
    model: object
    hand_side: object
    serial_number: str
    firmware_version: str
    hardware_revision: str
    product_code: str | None = None

class MockRevo3SystemStatus:
    def __init__(self, tick: float = 0.0):
        self.system_state = 0
        self.error_code = 0
        self.current_ma = int(1200 + 120 * math.sin(tick))
        self.voltage_v = 24.0 + 0.4 * math.sin(tick * 0.4)
        self.power_w = 29.0 + 2.0 * math.sin(tick * 0.7)
        self.temperature_c = int(34 + 2 * math.sin(tick * 0.2))


class MockRevo3MotorStatusData:
    def __init__(self, positions=None, velocities=None, currents=None):
        self.positions = list(positions or [0.0] * REVO3_ULTRA_JOINT_COUNT)[:REVO3_ULTRA_JOINT_COUNT]
        self.velocities = list(velocities or [0.0] * REVO3_ULTRA_JOINT_COUNT)[:REVO3_ULTRA_JOINT_COUNT]
        self.currents = list(currents or [0.0] * REVO3_ULTRA_JOINT_COUNT)[:REVO3_ULTRA_JOINT_COUNT]
        self.positions_deg = self.positions
        self.velocities_rpm = self.velocities
        self.currents_ma = self.currents
        self.speeds = self.velocities

        count = len(self.positions)
        self.operating_states = [0] * count
        self.fault_codes = [0] * count
        self.temperatures = [34.0] * count


class MockRevo3TouchData:
    def __init__(
        self,
        tick: float = 0.0,
        read_mode: int = 0,
        is_mx: bool = False,
        array_5000_modes=None,
        pressure_array_value_mode: int = 2,
        matrix_counts=None,
    ):
        module_sizes = matrix_counts
        if module_sizes is None:
            module_sizes = ARRAY_5000_TOUCH_POINT_COUNTS if is_mx else [36, 31, 57, 21, 52, 21, 52, 21, 52, 21, 52]
        array_5000_modes = list(array_5000_modes or [2] * 11)

        force_summary_val = int(
            _sdk_enum_member(
                "TouchReadMode",
                ("LegacyForceSummary", "ForceSummary"),
                1,
            )
        )
        
        if int(read_mode) == force_summary_val:
            self.summary_values = [
                int(PRESSURE_ARRAY_FORCE_LIMIT_MN * (0.08 + 0.72 * abs(math.sin(tick + i * 0.31))))
                for i in range(42)
            ]
            self.modules = [[0] * size for size in module_sizes]
        else:
            self.summary_values = [int(120 + 80 * abs(math.sin(tick + i * 0.31))) for i in range(42)]
            self.modules = []
            for module_index, size in enumerate(module_sizes):
                # Calculate the limit from the module layout and data type.
                if is_mx:
                    is_force = array_5000_modes[module_index] == 2
                    limit_raw = ARRAY_5000_FORCE_LIMITS_RAW[module_index] * 10 if is_force else 255.0
                else:
                    limit_raw = (
                        PRESSURE_ARRAY_FORCE_LIMIT_MN
                        if int(pressure_array_value_mode) == 2
                        else PRESSURE_ARRAY_ADC_MAX
                    )

                if is_mx:
                    # array_5000_* mode: fill every point reported by the public layout.
                    p_size = module_sizes[module_index]
                    active_part = []
                    for i in range(p_size):
                        # High quality randomized wave using double frequency sines to simulate vibration/jitter
                        base_ratio = 0.35 + 0.25 * math.sin(tick * 0.6 + module_index * 1.3)
                        grid_noise = 0.08 * math.sin(tick * 4.7 + i * 2.9) + 0.04 * math.cos(tick * 9.3 - i * 4.3)
                        ratio = max(0.01, min(0.78, base_ratio + grid_noise))
                        active_part.append(int(limit_raw * ratio))
                    inactive_part = [0] * (size - p_size)
                    self.modules.append(active_part + inactive_part)
                else:
                    pts_val = []
                    for i in range(size):
                        base_ratio = 0.35 + 0.25 * math.sin(tick * 0.6 + module_index * 1.3)
                        grid_noise = 0.08 * math.sin(tick * 4.7 + i * 2.9) + 0.04 * math.cos(tick * 9.3 - i * 4.3)
                        ratio = max(0.01, min(0.78, base_ratio + grid_noise))
                        pts_val.append(int(limit_raw * ratio))
                    self.modules.append(pts_val)


class MockHand:
    """Small Hand-compatible mock for Revo3 GUI panels."""

    is_mock = True

    def __init__(self, mock_type=None):
        profile = (mock_type or "ut1").lower()
        self.mock_type = {
            "revo3-touch": "ut1", "ut1-451": "ut1",
            "ut2-323": "ut2", "ut2-dv2": "ut2",
        }.get(profile, profile)
        # Keep physical slots stable even when only the palm and pads are present.
        self.matrix_counts = [0] * 11
        if self.mock_type == "ut1":
            self.matrix_counts = [71 if profile == "ut1-451" else 36, 31, 57] + [21, 52] * 4
        elif self.mock_type == "ut2":
            self.matrix_counts = ARRAY_5000_TOUCH_POINT_COUNTS.copy()
            if profile == "ut2":
                self.matrix_counts[0] = 118
        elif self.mock_type in ("uv3", "uv4"):
            self.matrix_counts = [118, 0, 22] + [0, 27] * 4
        elif self.mock_type in ("uv1", "uv2", "uf2", "uf3"):
            self.matrix_counts = [71, 0, 57] + [0, 52] * 4
        self.force_tip_ids = {
            "uf1": range(5), "uf2": range(1, 11, 2), "uf3": range(1, 11, 2),
        }.get(self.mock_type, ())
        self.module_mask = sum(1 << i for i, n in enumerate(self.matrix_counts) if n or i in self.force_tip_ids)
        self.model = mock_model(self.mock_type)
        layout_id, self.joint_count = {
            "pb1": ("Revo3Pro16", 16), "pt1": ("Revo3Pro16", 16),
            "db1": ("Revo3Basic13", 13), "dt1": ("Revo3Basic13", 13),
        }.get(self.mock_type, ("Revo3Ultra21", REVO3_ULTRA_JOINT_COUNT))
        self.joint_layout = SimpleNamespace(layout_id=layout_id, joint_count=self.joint_count)
        self.supports_touch = self.mock_type in {
            "ut1", "ut2", "uf1", "uf2", "uf3", "uv1", "uv2", "uv3", "uv4"
        }
        self.has_array_5000_touch = self.mock_type in {"ut2", "uv3", "uv4"}
        self.is_fingertip_force_torque_touch = self.mock_type in {"uf1", "uf2", "uf3"}
        self.start_time = time.time()
        self.positions = [0.0] * self.joint_count
        self.velocities = [0.0] * self.joint_count
        self.currents = [0.0] * self.joint_count
        self.servo_drags = {}
        self.collision_config = None
        self.collision_active = [False] * self.joint_count
        self.flags = {
            "auto_calibration": True,
            "touch_screen": self.supports_touch,
            "buzzer": True,
            "vibration": True,
            "teaching_mode": False,
            "software_e_stop": False,
            "use_broadcast_id": False,
            "auto_clear_motor_faults": False,
            "touch_read_mode": 0,
            "touch_modules_enabled": self.module_mask,
        }
        self.joint_protect_currents = [500.0] * self.joint_count
        self.max_continuous_current = 500.0
        self.joint_position_limits = [(0.0, 100.0)] * self.joint_count
        if self.joint_count != REVO3_ULTRA_JOINT_COUNT:
            self.supports_touch = False

    def _device_info(self):
        hand = getattr(_sdk_attr("HandSide", None), "Right", 1)
        return MockDeviceInfo(
            model=self.model,
            hand_side=hand,
            serial_number=(
                f"BC{self.mock_type[:2].upper()}R{self.mock_type[2]}00000000000"
                if self.has_array_5000_touch
                else f"MOCK-{str(self.model).upper()}"
            ),
            firmware_version="mock-3.0.0",
            hardware_revision="mock-hw-1.0",
            product_code=self.mock_type.upper() if len(self.mock_type) == 3 else None,
        )

    def _status(self):
        t = time.time() - self.start_time
        positions = [p + math.sin(t + i * 0.2) * 0.15 for i, p in enumerate(self.positions)]
        velocities = [v + math.sin(t * 1.5 + i * 0.1) * 0.5 for i, v in enumerate(self.velocities)]
        currents = [c + 80.0 + 20.0 * math.sin(t + i * 0.33) for i, c in enumerate(self.currents)]
        status = MockRevo3MotorStatusData(positions, velocities, currents)
        status.temperatures = [34.0 + 2.0 * math.sin(t * 0.2 + i) for i in range(self.joint_count)]
        return status

    async def get_device_info(self, _slave_id):
        return self._device_info()

    @property
    def touch_layout(self):
        class MockTouchModule:
            def __init__(self, layout_id, module_id, point_count):
                self.layout_id = layout_id
                self.module_id = module_id
                self.point_count = point_count
        class MockTouchLayout:
            def __init__(self, modules):
                self.modules = modules

        modules = []
        family = "array_5000" if self.has_array_5000_touch else "array_4000"
        for i, count in enumerate(self.matrix_counts):
            if i in self.force_tip_ids:
                points = 48 if self.mock_type == "uf3" else 0
                layout_id = "fingertip_force_torque_48" if points else "fingertip_force_torque"
                modules.append(MockTouchModule(layout_id, i, points))
            elif count:
                if i == 0:
                    region = "palm"
                elif i <= 2 and not self.has_array_5000_touch:
                    region = "thumb_tip" if i == 1 else "thumb_pad"
                else:
                    region = "fingertip" if i % 2 else "finger_pad"
                modules.append(MockTouchModule(f"{family}_{region}_{count}", i, count))
        return MockTouchLayout(modules)

    async def get_touch_layout(self, _slave_id=None):
        return self.touch_layout

    async def get_hardware_revision(self, _slave_id):
        return "mock-hw-1.0"

    async def get_motor_online_mask(self, _slave_id):
        return (1 << self.joint_count) - 1

    async def get_all_motor_module_temperatures(self, _slave_id):
        return self._status().temperatures

    async def get_all_joint_fault_codes(self, _slave_id):
        return [0] * self.joint_count

    async def get_all_motor_sns(self, _slave_id):
        return [f"MOCK-M{i:02d}" for i in range(self.joint_count)]

    async def get_motor_fw_versions(self, _slave_id):
        return ["mock-1.0"] * self.joint_count

    async def get_system_status(self, _slave_id):
        return MockRevo3SystemStatus(time.time() - self.start_time)

    async def set_calibration_current(self, _slave_id, _value):
        return True

    async def manual_calibration(self, _slave_id):
        return True

    async def get_all_joint_protect_currents(self, _slave_id):
        return list(self.joint_protect_currents)

    async def set_joint_protect_current(self, _slave_id, motor_id, value):
        if not (101 <= value <= 600 and float(value).is_integer()):
            raise ValueError("Expected whole mA from 101 to 600")
        self.joint_protect_currents[int(motor_id)] = value
        if int(motor_id) in (self.joint_count - 2, self.joint_count - 1):
            self.joint_protect_currents[-2:] = [value, value]

    async def get_all_joint_position_limits(self, _slave_id):
        return list(self.joint_position_limits)

    async def set_joint_position(self, _slave_id, motor_id, value):
        self.positions[int(motor_id)] = float(value)

    async def finger_control(self, slave_id, finger, mode, values):
        if mode != 0:
            raise ValueError("Expected position control")
        await self.move_finger_with_gains(slave_id, finger, values)

    async def thumb_control(self, slave_id, mode, values):
        if mode != 0:
            raise ValueError("Expected position control")
        await self.move_finger_with_gains(slave_id, None, values)

    async def set_all_motor_positions(self, _slave_id, values):
        self.positions = self._pad(values)

    async def set_joint_velocity(self, _slave_id, motor_id, value):
        self.velocities[int(motor_id)] = float(value)

    async def set_all_motor_velocities(self, _slave_id, values):
        self.velocities = self._pad(values)

    async def set_joint_current(self, _slave_id, motor_id, value):
        self.currents[int(motor_id)] = float(value)

    async def set_all_motor_currents(self, _slave_id, values):
        self.currents = self._pad(values)

    async def set_joint_mit(self, _slave_id, motor_id, position, velocity=0.0, *_args):
        self.positions[int(motor_id)] = float(position)
        self.velocities[int(motor_id)] = float(velocity)

    async def start_servo_drag(self, _slave_id, motor_id, target_pos, *_args):
        motor_id = int(motor_id)
        self.servo_drags[motor_id] = float(target_pos)
        self.positions[motor_id] = float(target_pos)

    def update_servo_drag(self, _slave_id, motor_id, target_pos):
        motor_id = int(motor_id)
        if motor_id not in self.servo_drags:
            raise RuntimeError(f"servo_drag is not active for joint {motor_id}")
        self.servo_drags[motor_id] = float(target_pos)
        self.positions[motor_id] = float(target_pos)

    async def cancel_servo_drag(self, _slave_id, motor_id):
        self.servo_drags.pop(int(motor_id), None)

    async def stop_servo_drag(self, _slave_id, motor_id, final_pos):
        motor_id = int(motor_id)
        self.servo_drags.pop(motor_id, None)
        self.positions[motor_id] = float(final_pos)

    async def single_joint_control(self, _slave_id, motor_id, mode, value):
        if int(mode) in (0, 4, 5):
            self.positions[int(motor_id)] = float(value) / (100.0 if int(mode) in (4, 5) else 1.0)

    async def multi_joint_control(self, _slave_id, _mode, values):
        self.positions = self._pad(values)

    async def set_all_mit_params(
        self,
        _slave_id,
        _kp_values,
        _kd_values,
        positions,
        velocities,
        _feedforward_currents,
    ):
        self.positions = self._pad(positions)
        self.velocities = self._pad(velocities)

    def set_collision_protection_config(self, _slave_id, config):
        self.collision_config = config
        return True

    def get_collision_protection_config(self, _slave_id):
        return self.collision_config

    def is_collision_active(self, _slave_id, joint_id):
        return self.collision_active[int(joint_id)]

    def get_all_collision_active(self, _slave_id=None):
        return list(self.collision_active)

    def reset_collision_state(self, _slave_id):
        self.collision_active = [False] * self.joint_count
        return True

    async def get_config_snapshot(self, _slave_id=None):
        class _MockConfig:
            pass

        config = _MockConfig()
        config.power_on_auto_calibration_enabled = self.flags["auto_calibration"]
        config.touch_screen_enabled = self.flags["touch_screen"]
        config.buzzer_enabled = self.flags["buzzer"]
        config.vibration_enabled = self.flags["vibration"]
        config.teaching_mode_available = True
        config.teaching_mode_enabled = self.flags["teaching_mode"]
        config.software_stop_enabled = self.flags["software_e_stop"]
        config.use_broadcast_id = self.flags["use_broadcast_id"]
        config.auto_clear_motor_faults_enabled = self.flags[
            "auto_clear_motor_faults"
        ]
        config.speed_limits_available = False
        config.joint_protect_current_ma = list(self.joint_protect_currents)
        config.joint_min_position_deg = [
            limits[0] for limits in self.joint_position_limits
        ]
        config.joint_max_position_deg = [
            limits[1] for limits in self.joint_position_limits
        ]
        config.joint_min_speed_rpm = []
        config.joint_max_speed_rpm = []
        return config

    async def move_joint_with_gains(self, slave_id, motor_id, position, *_args):
        await self.set_joint_position(slave_id, motor_id, position)

    async def move_joint_with_gains_wait(self, slave_id, motor_id, position, *_args):
        await self.set_joint_position(slave_id, motor_id, position)

    async def move_joint_with_speed_and_gains(self, slave_id, motor_id, position, *_args):
        await self.set_joint_position(slave_id, motor_id, position)

    async def move_joint_with_speed_and_gains_wait(self, slave_id, motor_id, position, *_args):
        await self.set_joint_position(slave_id, motor_id, position)

    async def move_hand_with_gains(self, slave_id, positions, *_args):
        await self.set_all_motor_positions(slave_id, positions)

    async def move_finger_with_gains(self, slave_id, finger, positions, *_args):
        joints = group_joints(self.joint_count, finger)
        if len(positions) != len(joints):
            raise ValueError("Targets must match the selected joint group")
        for joint, position in zip(joints, positions):
            await self.set_joint_position(slave_id, joint, position)

    async def move_finger_with_speed_and_gains(self, slave_id, finger, positions, *_args):
        await self.move_finger_with_gains(slave_id, finger, positions)

    async def move_hand_with_gains_wait(self, slave_id, positions, *_args):
        await self.set_all_motor_positions(slave_id, positions)

    async def move_hand_with_speed_and_gains(self, slave_id, positions, *_args):
        await self.set_all_motor_positions(slave_id, positions)

    async def move_hand_with_speed_and_gains_wait(self, slave_id, positions, *_args):
        await self.set_all_motor_positions(slave_id, positions)

    async def clear_motor_faults(self, _slave_id):
        return True

    async def reset_finger_defaults(self, _slave_id):
        return True

    async def get_power_on_auto_calibration(self, _slave_id):
        return self.flags["auto_calibration"]

    async def set_power_on_auto_calibration(self, _slave_id, enabled):
        self.flags["auto_calibration"] = bool(enabled)

    async def get_touch_screen(self, _slave_id):
        return self.flags["touch_screen"]

    async def set_touch_screen(self, _slave_id, enabled):
        self.flags["touch_screen"] = bool(enabled)

    async def get_buzzer_switch(self, _slave_id):
        return self.flags["buzzer"]

    async def set_buzzer_switch(self, _slave_id, enabled):
        self.flags["buzzer"] = bool(enabled)

    async def set_buzzer(self, _slave_id, enabled):
        self.flags["buzzer"] = bool(enabled)

    async def get_vibration_switch(self, _slave_id):
        return self.flags["vibration"]

    async def set_vibration_switch(self, _slave_id, enabled):
        self.flags["vibration"] = bool(enabled)

    async def set_vibration(self, _slave_id, enabled):
        self.flags["vibration"] = bool(enabled)

    async def get_teaching_mode(self, _slave_id):
        return self.flags["teaching_mode"]

    async def set_teaching_mode(self, _slave_id, enabled):
        self.flags["teaching_mode"] = bool(enabled)

    async def get_software_e_stop(self, _slave_id):
        return self.flags["software_e_stop"]

    async def set_software_e_stop(self, _slave_id, enabled):
        self.flags["software_e_stop"] = bool(enabled)

    async def get_use_broadcast_id(self, _slave_id):
        return self.flags["use_broadcast_id"]

    async def set_use_broadcast_id(self, _slave_id, enabled):
        self.flags["use_broadcast_id"] = bool(enabled)

    async def set_auto_clear_motor_faults(self, _slave_id, enabled):
        self.flags["auto_clear_motor_faults"] = bool(enabled)

    async def set_all_joint_protect_current(self, _slave_id, value):
        if not (101 <= value <= 600 and float(value).is_integer()):
            raise ValueError("Expected whole mA from 101 to 600")
        self.max_continuous_current = float(value)
        self.joint_protect_currents = [float(value)] * self.joint_count

    async def get_all_touch_data(self, _slave_id):
        return self.touch_frame()

    def touch_frame(self):
        from .sdk_adapter import REGION_OFFSETS

        read_mode = self.flags.get("touch_read_mode", 0)
        global_mode = self.flags.get("touch_value_mode", 2)
        array_5000_modes = [
            self.flags.get(f"touch_value_mode_{module_id}", global_mode)
            for module_id in range(11)
        ]
        tick = time.time() - self.start_time
        frame = MockRevo3TouchData(
            tick,
            read_mode=read_mode,
            is_mx=self.has_array_5000_touch,
            array_5000_modes=array_5000_modes,
            pressure_array_value_mode=global_mode,
            matrix_counts=self.matrix_counts,
        )
        frame.force_torque_modules = []
        enabled = self.flags["touch_modules_enabled"]
        for mid in range(11):
            if not enabled & (1 << mid):
                frame.modules[mid] = []
                start, end = REGION_OFFSETS[mid:mid + 2]
                frame.summary_values[start:end] = [None] * (end - start)
        for finger, module_id in enumerate(self.force_tip_ids):
            if not enabled & (1 << module_id):
                continue
            phase = tick + finger
            fx, fy, fz = 80 * math.sin(phase), 80 * math.cos(phase), 250 + 100 * math.sin(phase)
            points = [int(128 + 100 * math.sin(phase + i)) for i in range(48)] if self.mock_type == "uf3" else []
            frame.modules[module_id] = points
            frame.force_torque_modules.append(SimpleNamespace(
                module_id=module_id, region_index=finger, status=1, sensor_status=0,
                fx=fx, fy=fy, fz=fz, mx=fy * 0.1, my=-fx * 0.1,
                resultant_force_mn=math.hypot(fx, fy, fz), points=points,
            ))
        if self.mock_type == "uf1":
            frame.summary_values = [None] * 5
            for module in frame.force_torque_modules:
                frame.summary_values[module.module_id] = module.resultant_force_mn
        elif self.mock_type in ("uv1", "uv2", "uf2", "uf3"):
            # Keep the summary indices aligned with the 42-region plots.
            for start in (1, 10, 18, 26, 34):
                frame.summary_values[start:start + 3] = [None] * 3
        elif not self.supports_touch or self.has_array_5000_touch:
            frame.summary_values = []
        return frame

    async def get_touch_read_mode(self, _slave_id):
        return self.flags.get("touch_read_mode", 0)

    async def set_touch_read_mode(self, _slave_id, read_mode):
        self.flags["touch_read_mode"] = int(read_mode)
        return True

    async def get_all_touch_modules_enabled(self, _slave_id):
        return self.flags.get("touch_modules_enabled", 0x7FF)

    async def set_all_touch_modules_enabled(self, _slave_id, enabled_mask):
        self.flags["touch_modules_enabled"] = int(enabled_mask) & self.module_mask
        return True

    async def get_touch_module_enabled(self, _slave_id, module_id):
        mask = self.flags.get("touch_modules_enabled", 0x7FF)
        return bool(mask & (1 << int(module_id)))

    async def set_touch_module_enabled(self, _slave_id, module_id, enabled):
        mask = self.flags.get("touch_modules_enabled", 0x7FF)
        if enabled:
            mask |= (1 << int(module_id))
        else:
            mask &= ~(1 << int(module_id))
        self.flags["touch_modules_enabled"] = mask & self.module_mask
        return True

    async def calibrate_touch_zero(self, _slave_id):
        self.flags["touch_tare_status"] = 1
        return True

    async def calibrate_touch_zero_single(self, _slave_id, module_id):
        # Mark as tared
        self.flags[f"touch_tare_status_{int(module_id)}"] = 1
        return True



    async def get_touch_module_serial_numbers(self, _slave_id):
        serials = [""] * 11
        if self.has_array_5000_touch:
            serials = [f"HD-MOCK-{i:02d}" for i in range(11)]
        if self.mock_type in ("uv1", "uv2", "uv3", "uv4", "uv5", "uv6"):
            serials[1::2] = [f"VT-MOCK-{i:02d}" for i in range(5)]
        return serials

    async def get_touch_module_serial_number(self, slave_id, module_id):
        if isinstance(module_id, bool) or not isinstance(module_id, int) or not 0 <= module_id < 11:
            raise ValueError("Touch module ID must be an integer in 0..10")
        serials = await self.get_touch_module_serial_numbers(slave_id)
        return serials[module_id]

    async def restart_touch_modules(self, _slave_id):
        return True

    async def restart_touch_module(self, _slave_id, module_id):
        self.flags[f"touch_tare_status_{int(module_id)}"] = 0
        return True

    async def get_touch_module_point_counts(self, _slave_id):
        return self.matrix_counts.copy()

    async def get_touch_value_mode(self, _slave_id):
        value = self.flags.get("touch_value_mode", 2)
        return value

    async def set_touch_value_mode(self, _slave_id, mode):
        self.flags["touch_value_mode"] = int(mode)
        for mid in range(11):
            self.flags.pop(f"touch_value_mode_{mid}", None)
        return True

    async def get_touch_module_value_mode(self, _slave_id, module_id):
        value = self.flags.get(f"touch_value_mode_{int(module_id)}", self.flags.get("touch_value_mode", 2))
        return value

    async def set_touch_module_value_mode(self, _slave_id, module_id, mode):
        self.flags[f"touch_value_mode_{int(module_id)}"] = int(mode)
        return True

    async def get_touch_tare_status(self, _slave_id):
        value = self.flags.get("touch_tare_status", 1)
        return value

    async def set_touch_tare(self, _slave_id, command):
        self.flags["touch_tare_status"] = 1 if int(command) == 1 else 0
        return True

    async def get_touch_module_tare_status(self, _slave_id, module_id):
        value = self.flags.get(f"touch_tare_status_{int(module_id)}", 1)
        return value

    async def get_touch_module_tare_statuses(self, _slave_id):
        return [await self.get_touch_module_tare_status(_slave_id, index) for index in range(11)]

    async def set_touch_module_tare(self, _slave_id, module_id, command):
        self.flags[f"touch_tare_status_{int(module_id)}"] = 1 if int(command) == 1 else 0
        return True

    async def reboot(self, _slave_id):
        return True

    async def start_dfu(
        self,
        slave_id,
        _firmware_path,
        _timeout=5,
        on_dfu_state=None,
        on_dfu_progress=None,
    ):
        if on_dfu_state:
            on_dfu_state(slave_id, 1)
        if on_dfu_progress:
            on_dfu_progress(slave_id, 1.0)
        if on_dfu_state:
            on_dfu_state(slave_id, 4)
        return True

    async def close(self):
        return True

    def get_protocol_type(self):
        if sdk is None:
            return None
        return sdk.ProtocolType.Modbus

    def _pad(self, values):
        padded = list(values or [])[:self.joint_count]
        padded.extend([0.0] * (self.joint_count - len(padded)))
        return [float(v) for v in padded]
