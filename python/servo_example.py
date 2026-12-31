"""Shared checks and absolute scheduling for the Servo examples."""

import asyncio
import math
import sys

from bc_revo3_sdk import main_mod as sdk


def teaching_mode_status(config):
    # Older SDKs cannot distinguish a disabled mode from missing readback.
    available = getattr(config, "teaching_mode_available", None)
    if available or (available is None and config.teaching_mode_enabled):
        return config.teaching_mode_enabled
    return None


def teaching_mode_blocks_motion(config):
    status = teaching_mode_status(config)
    if status is None:
        print("Teaching mode status unavailable. Confirm manually that teaching mode is off before motion.",
              file=sys.stderr)
    return status is True


def add_protocol_option(parser):
    parser.add_argument(
        "--protocol", choices=("auto", "modbus", "canfd"), default="auto",
        help="Limit discovery to the selected transport",
    )


def discovery_protocol(args):
    return {
        "auto": sdk.ProtocolType.Auto,
        "modbus": sdk.ProtocolType.Modbus,
        "canfd": sdk.ProtocolType.CanFd,
    }[args.protocol]


async def checked_positions(hand, joint=0, offset=0.0, *, single_joint=False, symmetric=False,
                            initial_tolerance_deg=0.0):
    layout = hand.joint_layout
    if not layout or not 0 <= joint < layout.joint_count:
        raise ValueError("Joint outside detected layout")
    config = await hand.config.snapshot()
    health = await hand.health.snapshot()
    if (config.software_stop_enabled or teaching_mode_blocks_motion(config) or health.system_state
            or health.error_code or health.faulted_motor_count
            or health.safety_state in (sdk.SafetyState.RecoveryRequired, sdk.SafetyState.Faulted)):
        raise RuntimeError("Check stop, teaching and fault flags")
    positions = list((await hand.state.snapshot()).positions_deg)
    if len(positions) != layout.joint_count:
        raise ValueError("Unexpected position count")
    checked_joints = (joint,) if single_joint else range(layout.joint_count)
    for i in checked_joints:
        value = positions[i]
        low, high = config.joint_min_position_deg[i], config.joint_max_position_deg[i]
        if (initial_tolerance_deg and all(map(math.isfinite, (value, low, high))) and low < high
                and not low <= value <= high):
            bounded = min(high, max(low, value))
            if abs(value - bounded) <= initial_tolerance_deg:
                print(f"J{i}: initial feedback {value} deg, using limit {bounded} deg", file=sys.stderr)
                positions[i] = value = bounded
        target = value + offset if i == joint else value
        opposite = value - offset if symmetric and i == joint else value
        if not (all(map(math.isfinite, (low, high, value, target, opposite)))
                and low <= value <= high and low <= target <= high and low <= opposite <= high):
            raise ValueError(f"J{i} outside configured limits")
    return positions


async def schedule(duration, rate):
    loop = asyncio.get_running_loop()
    start = loop.time()
    slot = 0
    while True:
        elapsed = loop.time() - start
        if elapsed >= duration:
            break
        yield elapsed / duration
        slot = max(slot + 1, math.ceil((loop.time() - start) * rate))
        await asyncio.sleep(max(0, start + min(duration, slot / rate) - loop.time()))


def validate(args):
    if not args.run:
        raise ValueError("Check workspace and stop path before passing --run")
    if args.slave_id is not None and not 1 <= args.slave_id <= 255:
        raise ValueError("Invalid slave ID")
    if not (math.isfinite(args.duration) and args.duration > 0 and
            math.isfinite(args.rate) and args.rate > 10):
        raise ValueError("Use positive duration and a period below the 100 ms Servo timeout")
