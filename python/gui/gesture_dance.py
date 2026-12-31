"""Run one layout-specific dance over the GUI's existing connection."""

import asyncio
import math
import time

from .sdk_adapter import teaching_mode_blocks_motion

try:
    from ..revo3 import demo_motion
except ImportError:
    from revo3 import demo_motion


COMPACT_FINGERS = ((10, 11), (7, 8), (4, 5), (1, 2))
COMPACT_AMPLITUDES = (60.0, 36.0)
COMPACT_EXCURSIONS = dict(sorted(
    (joint, angle) for finger in COMPACT_FINGERS for joint, angle in zip(finger, COMPACT_AMPLITUDES)
))
COMPACT_AXES = tuple(COMPACT_EXCURSIONS)
COMPACT_PERIOD = 0.10
COMPACT_FEEDBACK_PERIOD = 0.24
COMPACT_TRACKING_MARGIN_DEG = 3.0
COMPACT_CURRENT_RECHECK_DELAY = 0.04
DANCE_APPLICATION_SPEED_RPM = 15.0


def compact_blend(ratio):
    ratio = min(1.0, max(0.0, ratio))
    return ratio**3 * (10.0 + ratio * (-15.0 + 6.0 * ratio))


def compact_dance_samples():
    """Yield the stage and relative flexion for index through pinky at each tick."""
    open_hand = (0.0, 0.0, 0.0, 0.0)
    current = open_hand
    # Each pose specifies the transition and hold lengths in 100 ms ticks.
    for stage, target, transition, hold in (
        ("gesture_dance_half_fist", (1.0, 1.0, 1.0, 1.0), 8, 5),
        ("gesture_dance_victory", (0.0, 0.0, 1.0, 1.0), 8, 6),
        ("gesture_dance_wave", open_hand, 8, 2),
    ):
        for tick in range(1, transition + hold + 1):
            blend = compact_blend(tick / transition)
            yield stage, tuple(start + (end - start) * blend for start, end in zip(current, target))
        current = target

    wave_width = 16
    finger_delay = 4
    for tick in range(1, wave_width + 3 * finger_delay + 1):
        yield "gesture_dance_wave", tuple(
            compact_blend(1.0 - abs(2.0 * (tick - index * finger_delay) / wave_width - 1.0))
            for index in range(len(COMPACT_FINGERS))
        )
    for _ in range(7):
        yield "gesture_dance_return", open_hand


async def check_compact_currents(hand, currents, current_limits):
    def check(values, allow_transient):
        if len(values) != len(current_limits):
            raise RuntimeError(f"Expected {len(current_limits)} current readings, got {len(values)}")
        needs_recheck = False
        for joint, (current, limit) in enumerate(zip(values, current_limits)):
            if abs(current) <= limit:
                continue
            tolerance = min(0.05 * limit, 20.0) if allow_transient else 0.0
            if not abs(current) <= limit + tolerance:
                raise RuntimeError(f"J{joint} current {current:g} mA is outside ±{limit:g} mA")
            needs_recheck = True
        return needs_recheck

    if check(currents, allow_transient=True):
        await asyncio.sleep(COMPACT_CURRENT_RECHECK_DELAY)
        check((await hand.state.snapshot()).currents_ma, allow_transient=False)


async def settle_compact_dance(hand, sdk, driven, travel_bounds, current_limits, return_pose=None):
    positions = await hand.state.positions_deg()
    check_compact_positions(positions, travel_bounds)
    if return_pose is not None and any(abs(positions[j] - return_pose[j]) > 3.0 for j in driven):
        raise RuntimeError("Dance return position was not confirmed")
    for joint in sorted(driven):
        await hand.motion.set_joint_mit(joint, positions[joint], 0.0, 0.0, 0.0, 0.0)

    settled_at = None
    for _ in range(6):
        await asyncio.sleep(0.10)
        await demo_motion.check_health(hand, sdk)
        motors = await hand.state.snapshot()
        positions = list(motors.positions_deg)
        velocities = motors.velocities_rpm
        check_compact_positions(positions, travel_bounds)
        if len(velocities) != 16 or not all(math.isfinite(velocity) for velocity in velocities):
            raise RuntimeError("Invalid velocity feedback while stopping the dance")
        await check_compact_currents(hand, motors.currents_ma, current_limits)
        if return_pose is not None and any(abs(positions[j] - return_pose[j]) > 3.0 for j in driven):
            raise RuntimeError("Dance return position was not maintained while settling")
        if all(abs(velocity) <= 1.0 for velocity in velocities):
            if settled_at is not None and all(abs(value - first) <= 0.5 for value, first in zip(positions, settled_at)):
                return
            settled_at = positions
        else:
            settled_at = None
    raise RuntimeError("Joint motion did not settle after clearing the dance targets")


def check_compact_positions(positions, travel_bounds):
    if len(positions) != len(travel_bounds):
        raise RuntimeError(f"Expected {len(travel_bounds)} position readings, got {len(positions)}")
    for joint, (position, (lower, upper)) in enumerate(zip(positions, travel_bounds)):
        if not lower <= position <= upper:
            raise RuntimeError(
                f"Unexpected joint movement during the dance: J{joint} at {position:g} deg, "
                f"expected [{lower:g}, {upper:g}] deg"
            )


async def confirm_compact_software_stop(hand):
    await hand.motion.software_stop()
    if not (await hand.config.snapshot()).software_stop_enabled:
        raise RuntimeError("The device reported software stop disabled")


async def run_compact_dance(hand, sdk, stop_requested, on_stage=None):
    config = await hand.config.snapshot()
    if config.software_stop_enabled or teaching_mode_blocks_motion(config):
        raise RuntimeError("Resolve software stop or teaching mode before starting the dance")
    await demo_motion.check_health(hand, sdk)
    initial_state = await hand.state.snapshot()
    initial = list(initial_state.positions_deg)
    low = config.joint_min_position_deg
    high = config.joint_max_position_deg
    if any(len(values) != 16 for values in (initial, low, high)):
        raise RuntimeError("Expected 16 position feedback and limit values")
    current_limits = config.joint_protect_current_ma
    if len(current_limits) != 16:
        raise RuntimeError("Expected 16 joint protection currents")
    for joint, limit in enumerate(current_limits):
        if not math.isfinite(limit) or limit < 0.0:
            raise RuntimeError(f"J{joint} reported an invalid protection current: {limit:g} mA")
    if not all(math.isfinite(position) for position in initial):
        raise RuntimeError("Dance position feedback is invalid")
    travel_bounds = []
    for joint, position in enumerate(initial):
        amplitude = COMPACT_EXCURSIONS.get(joint, 0.0)
        if not all(math.isfinite(value) for value in (low[joint], high[joint])) or not (
            low[joint] <= position <= position + amplitude <= high[joint]
        ):
            raise RuntimeError(f"J{joint} lacks clearance within its configured position limits")
        margin = COMPACT_TRACKING_MARGIN_DEG if amplitude else 2.0
        travel_bounds.append((max(low[joint], position - margin), min(high[joint], position + amplitude + margin)))
    await check_compact_currents(hand, initial_state.currents_ma, current_limits)

    changed = False
    driven = set()
    previous = initial.copy()
    previous_stage = None
    samples = list(compact_dance_samples())
    last_tick = len(samples) - 1
    next_feedback_at = time.monotonic()
    try:
        for tick, (stage, flexion) in enumerate(samples):
            demo_motion.require_motion_continues(stop_requested)
            started = time.monotonic()
            if stage != previous_stage and on_stage is not None:
                on_stage(stage)
            previous_stage = stage
            targets = {
                joint: initial[joint] + COMPACT_EXCURSIONS[joint] * scale
                for finger, scale in zip(COMPACT_FINGERS, flexion) for joint in finger
            }
            for joint in COMPACT_AXES:
                target = targets[joint]
                if abs(target - previous[joint]) < 0.05 and not (tick == last_tick and target != previous[joint]):
                    continue
                demo_motion.require_motion_continues(stop_requested)
                kp, kd = (2.0, 0.15) if joint == 1 else (2.5, 0.15) if joint == 8 else (1.0, 0.1)
                try:
                    await hand.motion.set_joint_mit(joint, target, 0.0, kp, kd, 0.0)
                except sdk.SdkError as error:
                    changed |= error.operation_effect != sdk.OperationEffect.NotApplied
                    raise
                except BaseException:
                    changed = True
                    raise
                changed = True
                driven.add(joint)
                previous[joint] = target
            feedback_started = time.monotonic()
            if feedback_started >= next_feedback_at or tick == last_tick:
                next_feedback_at = feedback_started + COMPACT_FEEDBACK_PERIOD
                await demo_motion.check_health(hand, sdk)
                motors = await hand.state.snapshot()
                check_compact_positions(motors.positions_deg, travel_bounds)
                await check_compact_currents(hand, motors.currents_ma, current_limits)
            await asyncio.sleep(max(0.0, COMPACT_PERIOD - (time.monotonic() - started)))

        demo_motion.require_motion_continues(stop_requested)
        await asyncio.wait_for(
            settle_compact_dance(hand, sdk, driven, travel_bounds, current_limits, return_pose=initial),
            timeout=1.5,
        )
    except BaseException as error:
        controlled_stop_error = None
        if changed and isinstance(error, InterruptedError) and stop_requested is not None and stop_requested():
            try:
                await asyncio.wait_for(
                    settle_compact_dance(hand, sdk, driven, travel_bounds, current_limits), timeout=1.5,
                )
            except BaseException as stop_error:
                controlled_stop_error = stop_error
            else:
                raise
        if changed:
            try:
                await asyncio.wait_for(confirm_compact_software_stop(hand), timeout=3.0)
            except Exception as stop_confirm_error:
                raise RuntimeError(
                    f"Software stop not confirmed: {str(stop_confirm_error) or type(stop_confirm_error).__name__}. "
                    "Use the independent stop path."
                ) from stop_confirm_error
        if controlled_stop_error is not None:
            if isinstance(controlled_stop_error, asyncio.CancelledError):
                raise controlled_stop_error
            raise RuntimeError(f"Controlled stop failed; software stop applied: {controlled_stop_error}") from controlled_stop_error
        raise


def supports_gesture_dance(hand, sdk):
    layout = getattr(hand, "joint_layout", None)
    info = getattr(hand, "device_info", None)
    if sdk is None or layout is None or info is None:
        return False
    return layout.joint_count == 21 or (
        layout.joint_count == 16 and info.product_code == "PB1" and info.hand_side == sdk.HandSide.Right
    )


async def run_gesture_dance(hand, sdk, stop_requested, on_stage=None):
    if not supports_gesture_dance(hand, sdk):
        raise RuntimeError("Gesture dance requires a 21-axis hand or a right-hand PB1")
    demo_motion.require_motion_continues(stop_requested)
    if await hand.motion.get_control_mode() != sdk.HandControlMode.Mit:
        raise RuntimeError("Gesture dance requires the hand to be in MIT control mode")
    if hand.joint_layout.joint_count == 16:
        await run_compact_dance(hand, sdk, stop_requested, on_stage)
        return
    args = demo_motion.parser_for("dance").parse_args([])
    args.speed_limit_rpm = DANCE_APPLICATION_SPEED_RPM
    await demo_motion.run_on_hand(hand, args, None, sdk, stop_requested)
