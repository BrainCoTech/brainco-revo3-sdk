"""GUI-only adapter from the existing panels to the public object API."""

import asyncio
import math
from dataclasses import dataclass
from types import SimpleNamespace

try:
    from common_imports import logger, sdk
    from utils import enum_name
except ImportError:
    from ..common_imports import logger, sdk
    from ..utils import enum_name


TOUCH_VALUE_MODE_ADC = 0
TOUCH_VALUE_MODE_FORCE = 2
INDEPENDENT_VISION_ONLY = ("UV5", "UV6")


def open_gui_servo(motion, source, **options):
    acquire = getattr(motion, "acquire_control", None)
    if callable(acquire):
        return acquire(source, **options)
    return motion.open_servo(**options)


def group_joints(joint_count, finger):
    starts = {13: (0, 2, 4, 6, 9), 16: (0, 3, 6, 9, 12), 21: (0, 4, 8, 12, 16)}
    if joint_count not in starts:
        raise ValueError("Unavailable or unsupported joint layout")
    offsets = starts[joint_count]
    if finger is None:
        return range(offsets[-1], joint_count)
    if not 1 <= int(finger) <= 4:
        raise ValueError("Finger index must be in 1..4")
    index = 4 - int(finger)
    return range(offsets[index], offsets[index + 1])

def device_has_touch_hardware(device, device_info):
    """Check hardware identity independently of touch streaming support."""
    if device is None:
        return False
    if getattr(device_info, "product_code", None) in ("UB1", "UD1", "PB1", "DB1"):
        return False
    model = getattr(device_info, "model", None)
    model_name = str(getattr(model, "name", model) or "")
    return model_name.endswith("Touch") or bool(getattr(device, "supports_touch", False))


def teaching_mode_state(config):
    available = getattr(config, "teaching_mode_available", None)
    enabled = getattr(config, "teaching_mode_enabled", getattr(config, "teaching_mode", None))
    # A legacy false value may be a placeholder for missing readback.
    return enabled if available or (available is None and enabled) else None


def teaching_mode_blocks_motion(config):
    state = teaching_mode_state(config)
    if state is None:
        logger.warning("Teaching mode status unavailable. Confirm teaching mode is off before motion.")
    return bool(state)


async def require_ready_for_compact_control(hand, joint):
    mode = enum_name(await hand.motion.get_control_mode())
    if mode != "Mit":
        raise RuntimeError("Joint drag requires MIT control mode")
    config = await hand.config.snapshot()
    if config.software_stop_enabled or teaching_mode_blocks_motion(config):
        raise RuntimeError("Software stop or teaching mode is active")
    health = await hand.health.snapshot()
    safety = enum_name(health.safety_state)
    if health.system_state or health.error_code or health.faulted_motor_count or safety in ("Faulted", "RecoveryRequired"):
        raise RuntimeError("Device health reports an active fault")
    positions = await hand.state.positions_deg()
    count = hand.joint_layout.joint_count
    low, high = config.joint_min_position_deg, config.joint_max_position_deg
    if any(len(values) != count for values in (positions, low, high)):
        raise RuntimeError("Position feedback and limits do not match the joint layout")
    position = positions[joint]
    if not math.isfinite(position) or not low[joint] <= position <= high[joint]:
        raise RuntimeError(f"J{joint} feedback falls outside its configured limits")
    return position


def touch_value_mode_options(has_pressure_array_touch: bool, has_array_5000_touch: bool):
    """Return public TouchValueMode values supported by the active layout."""
    options = [("ADC", TOUCH_VALUE_MODE_ADC)]
    if has_pressure_array_touch or has_array_5000_touch:
        options.append(("Force", TOUCH_VALUE_MODE_FORCE))
    return options


# Public module order, including the five fingertip slots absent on UV hands.
REGION_OFFSETS = (0, 1, 4, 10, 13, 18, 21, 26, 29, 34, 37, 42)


def map_touch_metadata_by_public_module_id(
    layout, layout_prefix: str, values, default, size: int = 11
):
    """Map public-ID-ordered metadata onto sparse public touch module IDs."""
    modules = sorted(
        (
            module
            for module in list(getattr(layout, "modules", []) or [])
            if str(getattr(module, "layout_id", "") or "").startswith(
                layout_prefix
            )
        ),
        key=lambda module: int(getattr(module, "module_id", -1)),
    )
    values = list(values or [])
    if len(values) == size:
        selected_values = []
        for module in modules:
            module_id = int(getattr(module, "module_id", -1))
            if not 0 <= module_id < len(values):
                raise RuntimeError(
                    f"{layout_prefix} public module ID {module_id} is out of range"
                )
            selected_values.append(values[module_id])
    elif len(values) == len(modules):
        selected_values = values
    else:
        raise RuntimeError(
            f"{layout_prefix} metadata returned {len(values)} values "
            f"for {len(modules)} modules"
        )
    mapped = [default for _ in range(size)]
    for module, value in zip(modules, selected_values):
        module_id = int(getattr(module, "module_id", -1))
        if not 0 <= module_id < len(mapped):
            raise RuntimeError(
                f"{layout_prefix} public module ID {module_id} is out of range"
            )
        mapped[module_id] = value
    return mapped


def _has_touch_layout_prefix(layout, prefix: str) -> bool:
    return any(
        str(getattr(module, "layout_id", "")).startswith(prefix)
        for module in list(getattr(layout, "modules", []) or [])
    )


def _to_sdk_enum(enum_cls_name, val, int_map=None):
    if val is None:
        return None
    if sdk is not None and hasattr(sdk, enum_cls_name):
        enum_cls = getattr(sdk, enum_cls_name)
        if isinstance(val, enum_cls):
            return val
        if isinstance(val, int):
            if int_map and val in int_map:
                attr = int_map[val]
                if hasattr(enum_cls, attr):
                    return getattr(enum_cls, attr)
            try:
                return enum_cls(val)
            except Exception:
                pass
    return val


@dataclass
class GuiDeviceInfo:
    model: object
    hand_side: object
    serial_number: str
    firmware_version: str
    hardware_revision: str
    product_code: str | None = None

class GuiHandAdapter:
    """Preserve panel behavior while keeping the SDK boundary on Manager/Hand."""

    def __init__(self, manager, hand, detected=None):
        self.manager = manager
        self.hand = hand
        self.detected = detected
        self.is_mock = False
        self._servo = None
        self._control_epoch = 0
        count = self.joint_count or 21
        self._positions = [0.0] * count
        self._velocities = [0.0] * count
        self._currents = [0.0] * count
        self._kp = [0.0] * count
        self._kd = [0.0] * count
        self._feedforward_currents = [0.0] * count
        self._servo_filter_mode = 0
        self._servo_damping_omega = 25.0
        self._servo_lpf_alpha = 1.0
        self._active_servo_drag_joints = set()
        self._starting_servo_drag_joints = set()

    @property
    def joint_layout(self):
        return getattr(self.hand, "joint_layout", None)

    @property
    def joint_count(self):
        layout = self.joint_layout
        return None if layout is None else layout.joint_count

    @classmethod
    async def connect(cls, sdk, detected, model=None):
        manager = sdk.Manager()
        try:
            if model is None:
                hand = await manager.connect(detected)
            else:
                hand = await manager.connect(detected, model=model)
        except (Exception, asyncio.CancelledError):
            try:
                await asyncio.wait_for(manager.close(), timeout=0.5)
            except (Exception, asyncio.CancelledError):
                pass
            raise
        return cls(manager, hand, detected)

    @classmethod
    async def connect_auto(cls, sdk, **kwargs):
        manager = sdk.Manager()
        try:
            hand = await manager.connect_auto(**kwargs)
        except Exception:
            await manager.close()
            raise
        return cls(manager, hand)

    async def close(self):
        self._control_epoch += 1
        self._close_servo()
        try:
            for joint_index in list(self._active_servo_drag_joints):
                try:
                    await self.cancel_servo_drag(None, joint_index)
                except Exception as error:
                    logger.warning("Failed to cancel drag on J%s: %s", joint_index, error)
            await self.hand.close()
        finally:
            await self.manager.close()

    @property
    def supports_touch(self):
        """Whether the hand exposes touch data through the register API."""
        info = getattr(self.hand, "device_info", None)
        if getattr(info, "product_code", None) in INDEPENDENT_VISION_ONLY:
            return False
        touch = getattr(self.hand, "touch", None)
        if getattr(touch, "layout", None) is not None:
            return True
        model = getattr(info, "model", None)
        model_name = str(getattr(model, "name", model) or "")
        return "Touch" in model_name

    async def initialize_touch_metadata(self):
        """Return the SDK-resolved touch layout for GUI capability checks.

        Recognized product codes determine the SDK touch topology; legacy or
        unknown variants use metadata detection. Runtime point counts describe
        array sizes. The GUI consumes this layout instead of identifying the
        product again. An explicit layout override is reflected here as well.
        """
        touch = getattr(self.hand, "touch", None)
        if touch is None or not self.supports_touch:
            return None
        layout = getattr(touch, "layout", None)
        if layout is not None:
            return layout
        point_counts = getattr(touch, "point_counts", None)
        if not callable(point_counts):
            return None
        try:
            await point_counts()
        except Exception as error:
            logger.warning("Failed to initialize touch layout metadata: %s", error)
        return getattr(touch, "layout", None)

    @property
    def supports_touch_layout_override(self):
        info = getattr(self.hand, "device_info", None)
        if getattr(info, "product_code", None) in INDEPENDENT_VISION_ONLY:
            return False
        model = getattr(info, "model", None)
        if sdk is not None and hasattr(sdk, "Revo3Model"):
            return model in (sdk.Revo3Model.UltraTouch, sdk.Revo3Model.UltraVisionTouch)
        return "UltraTouch" in str(model) or "UltraVisionTouch" in str(model)

    async def get_device_info(self, _slave_id=None):
        info = self.hand.device_info
        if info is None:
            raise RuntimeError("Device identity is unavailable")
        firmware = self.hand.firmware_info
        return GuiDeviceInfo(
            model=info.model,
            hand_side=info.hand_side,
            serial_number=info.serial_number,
            firmware_version=firmware.controller_firmware_version or "",
            hardware_revision=info.hardware_revision,
            product_code=getattr(info, "product_code", None),
        )

    async def get_touch_layout(self, _slave_id=None):
        return await self.initialize_touch_metadata()

    async def set_touch_layout(self, _slave_id, product_code, modules):
        return await self.hand.touch.set_layout(product_code, modules)

    def subscribe_touch(self, period=None):
        if hasattr(self.hand.touch, "start_stream"):
            return self.hand.touch.start_stream(period=period)
        return self.hand.touch.subscribe(period=period)

    @property
    def touch_layout(self):
        return getattr(getattr(self.hand, "touch", None), "layout", None)

    async def get_hardware_revision(self, _slave_id=None):
        return (await self.get_device_info()).hardware_revision

    async def get_motor_status_data(self, _slave_id=None):
        snapshot = await self.hand.state.snapshot()
        self._positions = list(snapshot.positions_deg)
        self._velocities = list(snapshot.velocities_rpm)
        self._currents = list(snapshot.currents_ma)
        return snapshot

    async def get_all_joint_positions(self, _slave_id=None):
        return list((await self.get_motor_status_data()).positions_deg)

    async def get_all_joint_velocities(self, _slave_id=None):
        return list((await self.get_motor_status_data()).velocities_rpm)

    async def get_all_joint_currents(self, _slave_id=None):
        return list((await self.get_motor_status_data()).currents_ma)

    async def get_all_joint_operating_states(self, _slave_id=None):
        return list((await self.get_motor_status_data()).operating_states)

    async def get_motor_temperature(self, slave_id, motor_id):
        return (await self.get_all_motor_module_temperatures(slave_id))[int(motor_id)]

    async def get_motor_sn(self, slave_id, motor_id):
        return (await self.get_all_motor_sns(slave_id))[int(motor_id)]

    async def get_all_joint_fault_codes(self, _slave_id=None):
        return list((await self.hand.health.snapshot()).motor_fault_codes)

    async def get_all_motor_module_temperatures(self, _slave_id=None):
        return await self.hand.health.motor_module_temperatures_c()

    async def get_motor_online_mask(self, _slave_id=None):
        return await self.hand.health.motor_online_mask()

    async def get_all_motor_sns(self, _slave_id=None):
        info = await self.hand.refresh_device_info()
        return list(info.motor_serial_numbers) if info is not None else []

    async def get_motor_fw_versions(self, _slave_id=None):
        firmware = await self.hand.refresh_firmware_info()
        return list(firmware.motor_firmware_versions)

    async def refresh_firmware_versions(self, _slave_id=None):
        return await self.hand.refresh_firmware_info()

    async def get_system_status(self, _slave_id=None):
        return await self.hand.health.snapshot()

    async def get_system_current(self, slave_id=None):
        return (await self.get_system_status(slave_id)).current_ma

    async def get_system_voltage(self, slave_id=None):
        return (await self.get_system_status(slave_id)).voltage_v

    async def get_system_power(self, slave_id=None):
        return (await self.get_system_status(slave_id)).power_w

    async def get_system_temperature(self, slave_id=None):
        return (await self.get_system_status(slave_id)).temperature_c

    async def _servo_session(self):
        if self._servo is not None:
            state_str = str(getattr(self._servo, "state", ""))
            if state_str != "Active" and "Active" not in state_str:
                self._servo = None
        if self._servo is None:
            try:
                self._servo = open_gui_servo(self.hand.motion, "gui.manual")
            except Exception as e:
                if "not ready" in str(e):
                    await asyncio.sleep(0.1)
                    self._servo = open_gui_servo(self.hand.motion, "gui.manual")
                else:
                    raise
        return self._servo

    def _close_servo(self):
        if self._servo is not None:
            try:
                self._servo.close()
            except Exception:
                pass
            self._servo = None

    async def _refresh_control_state(self):
        snapshot = await self.get_motor_status_data()
        self._positions = list(snapshot.positions_deg)
        self._velocities = list(snapshot.velocities_rpm)
        self._currents = list(snapshot.currents_ma)

    async def _send_servo_action(self, action_fn):
        epoch = self._control_epoch
        if self._servo_drag_controls_hand():
            return False
        try:
            session = await self._servo_session()
            if epoch != self._control_epoch or self._servo_drag_controls_hand():
                self._close_servo()
                return False
            return await action_fn(session)
        except Exception as e:
            if self._servo_drag_controls_hand():
                return False
            err_msg = str(e)
            if "closed" in err_msg or "expired" in err_msg or "not ready" in err_msg:
                self._servo = None
                await asyncio.sleep(0.1)
                if epoch != self._control_epoch or self._servo_drag_controls_hand():
                    return False
                session = await self._servo_session()
                if epoch != self._control_epoch or self._servo_drag_controls_hand():
                    self._close_servo()
                    return False
                return await action_fn(session)
            raise

    def _servo_drag_controls_hand(self):
        return bool(
            self._starting_servo_drag_joints
            or self._active_servo_drag_joints
        )

    async def set_joint_position(self, _slave_id, motor_id, value):
        if self._servo_drag_controls_hand():
            return False
        self._close_servo()
        return await self.hand.motion.set_joint_position(int(motor_id), float(value))

    async def set_all_motor_positions(self, _slave_id, values):
        self._positions = list(values)
        await self._send_servo_action(lambda s: s.send_position(self._positions))

    async def set_joint_velocity(self, _slave_id, motor_id, value):
        self._velocities[int(motor_id)] = float(value)
        await self._send_servo_action(lambda s: s.send_velocity(self._velocities))

    async def set_all_motor_velocities(self, _slave_id, values):
        self._velocities = list(values)
        await self._send_servo_action(lambda s: s.send_velocity(self._velocities))

    async def set_joint_current(self, _slave_id, motor_id, value):
        if self._servo_drag_controls_hand():
            return False
        self._close_servo()
        return await self.hand.motion.set_joint_current(int(motor_id), float(value))

    async def set_all_motor_currents(self, _slave_id, values):
        self._currents = list(values)
        await self._send_servo_action(lambda s: s.send_current(self._currents))

    async def set_joint_mit(
        self, _slave_id, motor_id, position, velocity, feedforward_current, kp, kd
    ):
        if self._servo_drag_controls_hand():
            return False
        self._close_servo()
        return await self.hand.motion.set_joint_mit(
            int(motor_id), position, velocity, kp, kd, feedforward_current
        )

    async def set_all_mit_params(
        self, _slave_id, kp, kd, positions, velocities, feedforward_currents
    ):
        self._kp, self._kd = list(kp), list(kd)
        self._positions, self._velocities, self._feedforward_currents = (
            list(positions),
            list(velocities),
            list(feedforward_currents),
        )
        await self._send_servo_action(
            lambda s: s.send_mit(
                self._positions,
                self._velocities,
                self._kp,
                self._kd,
                self._feedforward_currents,
            )
        )

    async def set_all_mit_params_without_retry(self, *args):
        await self.set_all_mit_params(*args)

    async def joint_mit_control(self, *args):
        await self.set_joint_mit(*args)

    async def hand_mit_control(
        self, slave_id, kp, kd, positions, velocities, feedforward_currents
    ):
        await self.set_all_mit_params(
            slave_id, kp, kd, positions, velocities, feedforward_currents
        )

    async def _group_mit_control(self, finger, params):
        if len(params) != len(group_joints(self.joint_count, finger)) * 5:
            raise ValueError("MIT parameters must match the selected joint group")
        if self._servo_drag_controls_hand():
            return False
        self._close_servo()
        kp, kd, positions, velocities, currents = (params[i::5] for i in range(5))
        if finger is None:
            return await self.hand.motion.set_thumb_mit(positions, velocities, kp, kd, currents)
        return await self.hand.motion.set_finger_mit(int(finger), positions, velocities, kp, kd, currents)

    async def finger_mit_control(self, slave_id, finger, params):
        return await self._group_mit_control(finger, params)

    async def thumb_mit_control(self, slave_id, params):
        return await self._group_mit_control(None, params)

    async def set_joint_mit_params(
        self, slave_id, joint, kp, kd, position, velocity, feedforward_current
    ):
        await self.set_joint_mit(
            slave_id, joint, position, velocity, feedforward_current, kp, kd
        )

    async def set_all_mit_kp(self, _slave_id, values):
        self._kp = list(values)

    async def set_all_mit_kd(self, _slave_id, values):
        self._kd = list(values)

    async def set_all_mit_positions(self, _slave_id, values):
        self._positions = list(values)

    async def set_all_mit_velocities(self, _slave_id, values):
        self._velocities = list(values)

    async def set_all_mit_currents(self, _slave_id, values):
        self._feedforward_currents = list(values)

    async def start_servo_drag(
        self,
        _slave_id,
        motor_id,
        target_position,
        kp=2.0,
        kd=0.25,
        vel_cap_rpm=60.0,
        interval_ms=15,
        idle_timeout_ms=300,
        filter_mode=0,
        omega=35.0,
    ):
        motor_id = int(motor_id)
        self._starting_servo_drag_joints.add(motor_id)
        try:
            self._close_servo()
            filter_mode = _to_sdk_enum(
                "ServoFilterMode",
                filter_mode,
                {
                    0: "Disabled",
                    1: "FirstOrderLpf",
                    2: "SecondOrderCriticallyDamped",
                },
            )
            result = await self.hand.motion.start_servo_drag(
                motor_id,
                float(target_position),
                float(kp),
                float(kd),
                float(vel_cap_rpm),
                int(interval_ms),
                int(idle_timeout_ms),
                filter_mode,
                float(omega),
            )
            self._active_servo_drag_joints.add(motor_id)
            return result
        finally:
            self._starting_servo_drag_joints.discard(motor_id)

    def update_servo_drag(self, _slave_id, motor_id, target_position):
        return self.hand.motion.update_servo_drag(int(motor_id), float(target_position))

    async def stop_servo_drag(self, _slave_id, motor_id, final_position):
        try:
            return await self.hand.motion.stop_servo_drag(int(motor_id), float(final_position))
        finally:
            self._active_servo_drag_joints.discard(int(motor_id))

    async def cancel_servo_drag(self, _slave_id, motor_id):
        try:
            return await self.hand.motion.cancel_servo_drag(int(motor_id))
        finally:
            self._active_servo_drag_joints.discard(int(motor_id))

    async def revo3_cancel_servo_drag(self, slave_id, motor_id):
        return await self.cancel_servo_drag(slave_id, motor_id)

    async def single_joint_control(self, slave_id, motor_id, mode, value):
        if int(mode) not in (4, 5):
            return await self.set_joint_position(slave_id, motor_id, value)
        gain = value / 100.0
        kp, kd = (gain, 0.0) if int(mode) == 4 else (0.0, gain)
        position = 0.0
        if kp or self.joint_count in (13, 16):
            positions = await self._gain_positions()
            if positions is None:
                return False
            position = positions[int(motor_id)]
        return await self.set_joint_mit(slave_id, motor_id, position, 0.0, 0.0, kp, kd)

    async def _gain_positions(self):
        epoch = self._control_epoch
        positions = await self.hand.state.positions_deg()
        if epoch != self._control_epoch or self._servo_drag_controls_hand():
            return None
        if len(positions) != self.joint_count or not all(math.isfinite(value) for value in positions):
            raise RuntimeError("Position feedback does not match the joint layout")
        return positions

    async def multi_joint_control(self, slave_id, mode, values):
        if int(mode) not in (4, 5):
            return await self.set_all_motor_positions(slave_id, values)
        gains = [float(value) / 100.0 for value in values]
        zeros = [0.0] * (self.joint_count or 21)
        kp, kd = (gains, zeros) if int(mode) == 4 else (zeros, gains)
        positions = zeros
        if any(kp) or self.joint_count in (13, 16):
            positions = await self._gain_positions()
            if positions is None:
                return False
        return await self.set_all_mit_params(slave_id, kp, kd, positions, zeros, zeros)

    async def _group_control(self, slave_id, finger, mode, values):
        joints = group_joints(self.joint_count, finger)
        if len(values) != len(joints):
            raise ValueError("Values must match the selected joint group")
        if self._servo_drag_controls_hand():
            return False
        if int(mode) in (0, 2):
            self._close_servo()
            motion = self.hand.motion
            if finger is None:
                send = motion.set_thumb_position if int(mode) == 0 else motion.set_thumb_current
                return await send(values)
            send = motion.set_finger_position if int(mode) == 0 else motion.set_finger_current
            return await send(int(finger), values)
        for joint, value in zip(joints, values):
            if int(mode) == 1:
                await self.set_joint_velocity(slave_id, joint, value)
            else:
                await self.single_joint_control(slave_id, joint, mode, value)

    async def finger_control(self, slave_id, finger, mode, values):
        return await self._group_control(slave_id, finger, mode, values)

    async def thumb_control(self, slave_id, mode, values):
        return await self._group_control(slave_id, None, mode, values)

    async def servo_joint_with_gains(self, slave_id, joint, position, velocity, kp, kd):
        await self._refresh_control_state()
        self._positions[int(joint)] = float(position)
        self._velocities[int(joint)] = float(velocity)
        await (await self._servo_session()).send_impedance(
            self._positions, self._velocities, kp, kd
        )

    async def _wait_motion(self, handle, timeout):
        return await handle.wait(timeout=max(float(timeout), 0.1) + 5.0)

    async def move_joint_with_gains(self, _slave_id, joint, target, duration, dt, kp, kd):
        self._close_servo()
        return await self.hand.motion.move_joint(joint, target, duration=duration, kp=kp, kd=kd, dt=dt)

    async def move_joint_with_gains_wait(self, *args):
        handle = await self.move_joint_with_gains(*args)
        return await self._wait_motion(handle, args[3])

    async def move_joint_with_speed_and_gains(self, _slave_id, joint, target, speed, dt, kp, kd):
        self._close_servo()
        return await self.hand.motion.move_joint(joint, target, speed=speed, kp=kp, kd=kd, dt=dt)

    async def move_joint_with_speed_and_gains_wait(self, *args):
        handle = await self.move_joint_with_speed_and_gains(*args)
        return await self._wait_motion(handle, 10.0)

    async def move_hand_with_gains(self, _slave_id, targets, duration, dt, kp, kd):
        self._close_servo()
        return await self.hand.motion.move_to(targets, duration=duration, kp=kp, kd=kd, dt=dt)

    async def move_hand_with_gains_wait(self, *args):
        handle = await self.move_hand_with_gains(*args)
        return await self._wait_motion(handle, args[2])

    async def move_hand_with_speed_and_gains(self, _slave_id, targets, speed, dt, kp, kd):
        self._close_servo()
        return await self.hand.motion.move_to(targets, speed=speed, kp=kp, kd=kd, dt=dt)

    async def move_hand_with_speed_and_gains_wait(self, *args):
        handle = await self.move_hand_with_speed_and_gains(*args)
        return await self._wait_motion(handle, 10.0)

    async def move_hand_wait(self, slave_id, targets, duration, dt):
        return await self.move_hand_with_gains_wait(slave_id, targets, duration, dt, None, None)

    async def move_hand_with_speed_wait(self, _slave_id, targets, speed, dt):
        self._close_servo()
        handle = await self.hand.motion.move_to(targets, speed=speed, dt=dt)
        return await self._wait_motion(handle, 10.0)

    async def move_joint(self, _slave_id, joint, target, duration, dt):
        self._close_servo()
        return await self.hand.motion.move_joint(joint, target, duration=duration, dt=dt)

    async def move_joint_wait(self, *args):
        handle = await self.move_joint(*args)
        return await self._wait_motion(handle, args[3])

    async def move_joint_with_speed_wait(self, _slave_id, joint, target, speed, dt):
        self._close_servo()
        handle = await self.hand.motion.move_joint(joint, target, speed=speed, dt=dt)
        return await self._wait_motion(handle, 10.0)

    async def move_finger_wait(self, _slave_id, finger, targets, duration, dt):
        self._close_servo()
        handle = await self.hand.motion.move_finger(int(finger), targets, duration, dt=dt)
        return await self._wait_motion(handle, duration)

    async def move_finger_with_gains(
        self, _slave_id, finger, targets, duration, dt, kp, kd
    ):
        self._close_servo()
        if finger is None:
            return await self.hand.motion.move_thumb(targets, duration, kp=kp, kd=kd, dt=dt)
        return await self.hand.motion.move_finger(
            int(finger), targets, duration, kp=kp, kd=kd, dt=dt
        )

    async def move_finger_with_speed_and_gains(self, slave_id, finger, targets, speed, dt, kp, kd):
        joints = group_joints(self.joint_count, finger)
        if len(targets) != len(joints):
            raise ValueError("Targets must match the selected joint group")
        if not all(math.isfinite(target) for target in targets):
            raise ValueError("Finger targets must be finite")
        if not all(math.isfinite(value) and value > 0 for value in (speed, dt)):
            raise ValueError("Speed and period must be finite and positive")
        self._close_servo()
        epoch = self._control_epoch
        positions = await self.hand.state.positions_deg()
        if epoch != self._control_epoch or self._servo_drag_controls_hand():
            return False
        if len(positions) != self.joint_count or not all(math.isfinite(positions[j]) for j in joints):
            raise RuntimeError("Finger position feedback does not match the joint layout")
        travel = max(abs(target - positions[j]) for target, j in zip(targets, joints))
        duration = max(0.05, dt, travel / (speed * 6.0))
        return await self.move_finger_with_gains(slave_id, finger, targets, duration, dt, kp, kd)

    async def move_finger_with_joint_gains_wait(
        self, _slave_id, finger, targets, duration, dt, kp, kd
    ):
        handle = await self.move_finger_with_gains(_slave_id, finger, targets, duration, dt, kp, kd)
        return await self._wait_motion(handle, duration)

    async def move_thumb_wait(self, _slave_id, targets, duration, dt):
        self._close_servo()
        handle = await self.hand.motion.move_thumb(targets, duration, dt=dt)
        return await self._wait_motion(handle, duration)

    async def move_thumb_with_joint_gains_wait(
        self, _slave_id, targets, duration, dt, kp, kd
    ):
        self._close_servo()
        handle = await self.hand.motion.move_thumb(targets, duration, kp=kp, kd=kd, dt=dt)
        return await self._wait_motion(handle, duration)

    async def teach_joint(self, _slave_id, joint, dt, duration):
        self._close_servo()
        return await self.hand.motion.teach_joint(joint, duration, dt=dt)

    async def teach_hand(self, _slave_id, dt, duration):
        self._close_servo()
        return await self.hand.motion.teach_hand(duration, dt=dt)

    async def replay_joint(self, _slave_id, joint, positions, dt, kp, kd):
        return await self.hand.motion.replay_joint(joint, positions, dt=dt, kp=kp, kd=kd)

    async def replay_hand(self, _slave_id, trajectory, dt, kp, kd):
        return await self.hand.motion.replay_hand(trajectory, dt=dt, kp=kp, kd=kd)

    async def servo_hand(self, slave_id, positions, velocities):
        await (await self._servo_session()).send_impedance(positions, velocities, 1.0, 0.1)

    async def servo_hand_with_gains(self, slave_id, positions, velocities, kp, kd):
        await (await self._servo_session()).send_impedance(positions, velocities, kp, kd)

    async def set_servo_filter_mode(self, mode):
        self._servo_filter_mode = mode

    async def get_servo_filter_mode(self):
        return self._servo_filter_mode

    async def set_servo_damping_omega(self, omega):
        self._servo_damping_omega = float(omega)

    async def get_servo_damping_omega(self):
        return self._servo_damping_omega

    async def get_servo_lpf_alpha(self):
        return self._servo_lpf_alpha

    async def clear_motor_faults(self, _slave_id=None):
        return await self.hand.health.clear_motor_faults()

    async def get_all_collision_active(self, _slave_id=None):
        return await self.hand.experimental_collision.active_joints()

    async def is_collision_active(self, slave_id, joint):
        return bool((await self.get_all_collision_active(slave_id))[int(joint)])

    async def set_collision_protection_config(self, _slave_id, config):
        collision_config = sdk.ExperimentalCollisionConfig(
            enable=config["enable"],
            source=getattr(sdk.CollisionDetectionSource, config["source"]),
            position_error_threshold_deg=config["position_error_threshold_deg"],
            current_threshold_ma=config["current_threshold_ma"],
            debounce_time_ms=config["debounce_time_ms"],
            max_cached_status_age_ms=config["max_cached_status_age_ms"],
            strategy=getattr(
                sdk.CollisionProtectionStrategy, config["strategy"]
            ),
            auto_clear_time_ms=config["auto_clear_time_ms"],
        )
        return await self.hand.experimental_collision.configure(collision_config)

    async def reset_collision_state(self, _slave_id=None):
        return await self.hand.experimental_collision.reset()

    async def set_teaching_mode(self, _slave_id, enabled):
        self._close_servo()
        return await self.hand.motion.set_zero_force_enabled(bool(enabled))

    def reset_control_inputs(self):
        self._control_epoch += 1
        self._close_servo()
        count = self.joint_count or 21
        self._positions = [0.0] * count
        self._velocities = [0.0] * count
        self._currents = [0.0] * count
        self._kp = [0.0] * count
        self._kd = [0.0] * count
        self._feedforward_currents = [0.0] * count

    async def set_software_e_stop(self, _slave_id, enabled):
        self.reset_control_inputs()
        if enabled:
            operation = self.hand.motion.software_stop()
        elif hasattr(self.hand.motion, "clear_software_stop"):
            operation = self.hand.motion.clear_software_stop()
        else:
            operation = self.hand.motion.recover_software_stop()
        return await operation

    async def manual_calibration(self, _slave_id=None):
        self._close_servo()
        return await self.hand.calibration.calibrate_joints()

    async def set_calibration_current(self, _slave_id, value):
        return await self.hand.calibration.set_current(value)

    async def reset_finger_defaults(self, _slave_id=None):
        return await self.hand.calibration.reset_finger_defaults()

    async def _config(self):
        return await self.hand.config.snapshot()

    async def get_config_snapshot(self, _slave_id=None):
        return await self._config()

    async def set_buzzer(self, _slave_id_or_enabled, enabled=None):
        if enabled is None:
            enabled = _slave_id_or_enabled
        return await self.hand.config.set_buzzer(bool(enabled))

    async def set_vibration(self, _slave_id_or_enabled, enabled=None):
        if enabled is None:
            enabled = _slave_id_or_enabled
        return await self.hand.config.set_vibration(bool(enabled))

    async def get_all_joint_protect_currents(self, _slave_id=None):
        return list((await self._config()).joint_protect_current_ma)

    async def set_joint_protect_current(self, _slave_id, joint, value):
        return await self.hand.config.set_joint_protect_current(joint, value)

    async def get_all_joint_position_limits(self, _slave_id=None):
        cfg = await self._config()
        return list(zip(cfg.joint_min_position_deg, cfg.joint_max_position_deg))

    async def set_power_on_auto_calibration(self, _slave_id, enabled):
        return await self.hand.config.set_power_on_auto_calibration(enabled)

    async def get_power_on_auto_calibration(self, _slave_id=None):
        return (await self._config()).power_on_auto_calibration_enabled

    async def get_auto_clear_motor_faults(self, _slave_id=None):
        return (await self._config()).auto_clear_motor_faults_enabled

    async def set_auto_clear_motor_faults(self, _slave_id, enabled):
        return await self.hand.config.set_auto_clear_motor_faults(bool(enabled))

    async def set_all_joint_protect_current(self, _slave_id, value):
        return await self.hand.config.set_all_joint_protect_current(value)

    async def get_touch_screen(self, _slave_id=None):
        return (await self._config()).touch_screen_enabled

    async def get_use_broadcast_id(self, _slave_id=None):
        return (await self._config()).use_broadcast_id

    async def get_software_e_stop(self, _slave_id=None):
        return (await self._config()).software_stop_enabled

    async def get_zero_position(self, _slave_id=None):
        return await self.hand.calibration.zero_positions()

    async def set_touch_screen(self, _slave_id, enabled):
        return await self.hand.config.set_touch_screen(enabled)

    async def set_use_broadcast_id(self, _slave_id, enabled):
        return await self.hand.config.set_use_broadcast_id(enabled)

    async def get_rs485_baudrate(self, _slave_id=None):
        return (await self._config()).rs485_baudrate

    async def get_canfd_baudrate(self, _slave_id=None):
        return (await self._config()).canfd_baudrate

    async def set_rs485_baudrate(self, _slave_id, baudrate):
        baudrate = _to_sdk_enum("Rs485Baudrate", baudrate)
        return await self.hand.config.set_rs485_baudrate(baudrate)

    async def set_canfd_baudrate(self, _slave_id, baudrate):
        baudrate = _to_sdk_enum("CanFdBaudrate", baudrate)
        return await self.hand.config.set_canfd_baudrate(baudrate)

    async def get_touch_read_mode(self, _slave_id=None):
        if not _has_touch_layout_prefix(self.touch_layout, "array_4000_"):
            return None
        return await self.hand.touch.read_mode()

    async def set_touch_read_mode(self, _slave_id, mode):
        if not _has_touch_layout_prefix(self.touch_layout, "array_4000_"):
            return None
        mode = _to_sdk_enum(
            "TouchReadMode",
            mode,
            {0: "PointArray", 1: "LegacyForceSummary"},
        )
        return await self.hand.touch.set_read_mode(mode)

    async def get_all_touch_modules_enabled(self, _slave_id=None):
        return await self.hand.touch.enabled_mask()

    async def set_all_touch_modules_enabled(self, _slave_id, mask):
        return await self.hand.touch.set_enabled_mask(mask)

    async def set_touch_module_enabled(self, _slave_id, module, enabled):
        return await self.hand.touch.set_module_enabled(module, enabled)

    async def get_touch_module_enabled(self, _slave_id, module):
        return await self.hand.touch.module_enabled(module)

    async def get_all_touch_data(self, _slave_id=None):
        return self.touch_frame_payload(await self.hand.touch.snapshot())

    @staticmethod
    def touch_frame_payload(frame):
        modules = getattr(frame, "modules", None)
        payload = GuiHandAdapter._touch_frame_payload_from_modules(modules)
        payload.timestamp = getattr(frame, "timestamp", None)
        return payload

    @staticmethod
    def _touch_frame_payload_from_modules(frame_modules):
        frame_modules = list(frame_modules or [])
        ft_modules_by_index = {}
        dense_modules = [[] for _ in range(11)]
        summary_values = []

        for module in sorted(frame_modules, key=lambda item: int(getattr(item, "module_id", 0))):
            module_id = int(getattr(module, "module_id", 0) or 0)
            layout_id = str(getattr(module, "layout_id", "") or "")
            sample_state = getattr(module, "sample_state", None)
            valid = sample_state is None or enum_name(sample_state) == "Valid"
            points = list(getattr(module, "points", []) or []) if valid else []
            regional_forces = list(getattr(module, "regional_forces_mn", []) or [])
            if valid and regional_forces and 0 <= module_id < 11:
                start, end = REGION_OFFSETS[module_id:module_id + 2]
                if len(regional_forces) == 42:
                    summary_values = regional_forces
                elif len(regional_forces) == end - start:
                    if not summary_values:
                        summary_values = [None] * 42
                    summary_values[start:end] = regional_forces
            if module_id >= len(dense_modules):
                dense_modules.extend([[] for _ in range(module_id + 1 - len(dense_modules))])
            dense_modules[module_id] = points

            force3d = getattr(module, "force3d", None)
            torque2d = getattr(module, "torque2d", None)
            resultant_force = getattr(module, "resultant_force_mn", None)
            is_fingertip_force_torque_module = layout_id.startswith("fingertip_force_torque")
            if (
                is_fingertip_force_torque_module
                or force3d is not None
                or torque2d is not None
                or resultant_force is not None
            ):
                resultant_force_mn = float(resultant_force or 0.0)
                region_index = int(getattr(module, "region_index", module_id) or 0)
                diagnostics = getattr(module, "diagnostics", None)
                ft_modules_by_index[module_id] = SimpleNamespace(
                    module_id=module_id,
                    region_index=region_index,
                    sample_state=sample_state,
                    valid=valid,
                    status=int(getattr(diagnostics, "module_status_raw", 0) or 0),
                    sensor_status=int(getattr(diagnostics, "sensor_fault_code_raw", 0) or 0),
                    fx=float(getattr(force3d, "x", 0.0) if force3d is not None else 0.0),
                    fy=float(getattr(force3d, "y", 0.0) if force3d is not None else 0.0),
                    fz=float(getattr(force3d, "z", 0.0) if force3d is not None else 0.0),
                    mx=float(getattr(torque2d, "x", 0.0) if torque2d is not None else 0.0),
                    my=float(getattr(torque2d, "y", 0.0) if torque2d is not None else 0.0),
                    resultant_force_mn=resultant_force_mn,
                    points=points,
                )

        ft_modules = [ft_modules_by_index[index] for index in sorted(ft_modules_by_index)]
        if not summary_values and ft_modules:
            summary_values = [None] * (ft_modules[-1].module_id + 1)
            for module in ft_modules:
                if module.valid:
                    summary_values[module.module_id] = module.resultant_force_mn

        return SimpleNamespace(
            summary_values=summary_values,
            modules=dense_modules,
            force_torque_modules=ft_modules,
            module_objects=frame_modules,
        )

    async def calibrate_touch_zero(self, _slave_id=None):
        return await self.hand.touch.tare()

    async def calibrate_touch_zero_single(self, _slave_id, module):
        return await self.hand.touch.tare(module)

    async def get_touch_module_serial_numbers(self, _slave_id=None):
        return await self.hand.read_touch_module_serial_numbers()

    async def get_touch_module_serial_number(self, slave_id, module):
        if isinstance(module, bool) or not isinstance(module, int) or not 0 <= module < 11:
            raise ValueError("Touch module ID must be an integer in 0..10")
        serials = await self.get_touch_module_serial_numbers(slave_id)
        return serials[module]

    async def restart_touch_modules(self, _slave_id=None):
        return await self.hand.touch.restart()

    async def restart_touch_module(self, _slave_id, module):
        return await self.hand.touch.restart(module)

    async def get_touch_module_point_counts(self, _slave_id=None):
        return await self.hand.touch.point_counts()

    async def get_touch_value_mode(self, _slave_id=None):
        return await self.hand.touch.value_mode()

    async def get_touch_module_value_mode(self, _slave_id, module):
        return await self.hand.touch.value_mode(module)

    async def set_touch_value_mode(self, _slave_id, mode):
        mode = _to_sdk_enum(
            "TouchValueMode",
            mode,
            {0: "Adc", 2: "Force"},
        )
        return await self.hand.touch.set_value_mode(mode)

    async def set_touch_module_value_mode(self, _slave_id, module, mode):
        mode = _to_sdk_enum(
            "TouchValueMode",
            mode,
            {0: "Adc", 2: "Force"},
        )
        return await self.hand.touch.set_value_mode(mode, module)

    async def get_touch_tare_status(self, _slave_id=None):
        return await self.hand.touch.tare_status()

    async def get_touch_module_tare_status(self, _slave_id, module):
        return await self.hand.touch.tare_status(module)

    async def get_touch_module_tare_statuses(self, _slave_id=None):
        modules = list(getattr(self.touch_layout, "modules", []) or [])
        module_ids = [
            int(getattr(module, "module_id", 0) or 0)
            for module in modules
            if str(getattr(module, "layout_id", "")).startswith("array_5000_")
        ]
        if not modules:
            module_ids = list(range(11))

        statuses = [None] * 11
        for module_id in module_ids:
            if module_id >= len(statuses):
                statuses.extend([None] * (module_id + 1 - len(statuses)))
            statuses[module_id] = await self.hand.touch.tare_status(module_id)
        return statuses

    async def set_touch_tare(self, _slave_id, command):
        if int(command) == 1:
            return await self.hand.touch.tare()
        if int(command) == 2:
            return await self.hand.touch.cancel_tare()
        raise ValueError("tare command must be 1 or 2")

    async def set_touch_module_tare(self, _slave_id, module, command):
        if int(command) == 1:
            return await self.hand.touch.tare(module)
        if int(command) == 2:
            return await self.hand.touch.cancel_tare(module)
        raise ValueError("tare command must be 1 or 2")

    async def reboot(self, _slave_id=None):
        self._close_servo()
        handle = self.hand.maintenance.reboot()
        return await handle.wait(timeout=10.0)

    async def factory_reset(self, _slave_id=None):
        self._close_servo()
        return await self.hand.maintenance.factory_reset()

    async def start_dfu(self, slave_id, path, wait_secs=5, on_state=None, on_progress=None):
        self._close_servo()
        if on_state:
            on_state(slave_id, 1)
        handle = self.hand.maintenance.update_firmware(path, wait_secs=wait_secs)
        # DFU transfers the full firmware image and the device reboots
        # afterwards; this routinely takes several minutes.
        state = await handle.wait(timeout=max(600.0, float(wait_secs)))
        if on_progress:
            on_progress(slave_id, 1.0)
        if on_state:
            on_state(slave_id, 4 if state == sdk.OperationState.Succeeded else 5)
        return state

    async def _start_target_dfu(self, slave_id, path, target, wait_secs=5):
        target = _to_sdk_enum("FirmwareTarget", target, {0: "MainFirmware", 1: "Image", 2: "MotorFirmware"})
        handle = self.hand.maintenance.update_firmware(path, target=target, wait_secs=wait_secs)
        return await handle.wait(timeout=max(30.0, float(wait_secs)))

    async def start_mcu_dfu(self, slave_id, path, wait_secs=5, *_callbacks):
        return await self._start_target_dfu(slave_id, path, 0, wait_secs)

    async def start_image_dfu(self, slave_id, path, wait_secs=5, *_callbacks):
        return await self._start_target_dfu(slave_id, path, 1, wait_secs)

    async def start_motor_dfu(self, slave_id, path, wait_secs=5, *_callbacks):
        return await self._start_target_dfu(slave_id, path, 2, wait_secs)

    def get_protocol_type(self):
        return getattr(self.detected, "protocol_type", None)
