#!/usr/bin/env python3
"""Run an explicitly enabled finger trajectory and, on 21-axis hands, thumb motion."""

import argparse
import asyncio
import math
import os
import sys

from bc_revo3_sdk import main_mod as sdk

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from servo_example import teaching_mode_blocks_motion
from common_init import close_revo3, connect_modbus_revo3, logger


def format_angles(angles):
    return "[" + ", ".join(f"{value:.2f} deg" for value in angles) + "]"


async def run_compact_index_finger(hand, joint_count):
    start = 6 if joint_count == 13 else 9
    joints = slice(start, start + 3)
    state = await hand.state.snapshot()
    config = await hand.config.snapshot()
    health = await hand.health.snapshot()
    mode = await hand.motion.get_control_mode()
    if (teaching_mode_blocks_motion(config) or config.software_stop_enabled or health.system_state
            or health.error_code or health.faulted_motor_count
            or mode != sdk.HandControlMode.Mit):
        raise RuntimeError("Device health or control flags prevent motion")
    baseline = list(state.positions_deg[joints])
    low = config.joint_min_position_deg[joints]
    high = config.joint_max_position_deg[joints]
    if any(len(values) != 3 for values in (baseline, low, high)) or any(
        not all(map(math.isfinite, (minimum, current, maximum))) or not minimum <= current <= maximum
        for minimum, current, maximum in zip(low, baseline, high)
    ):
        raise RuntimeError("Index finger feedback and position limits are required")
    targets = baseline.copy()
    for offset, (minimum, current, maximum) in enumerate(zip(low, baseline, high)):
        if offset == 0:
            continue
        if maximum - current >= 2.0 or current - minimum >= 2.0:
            targets[offset] += 2.0 if maximum - current >= 2.0 else -2.0
            break
    else:
        raise RuntimeError("No index finger joint has 2 degrees of available travel")
    for positions in (targets, baseline):
        motion = await hand.motion.move_finger(1, positions, 2.0, kp=1.0, kd=0.1, dt=0.05)
        outcome = await motion.wait(timeout=5.0)
        if outcome != sdk.OperationState.Succeeded:
            if outcome in (sdk.OperationState.Pending, sdk.OperationState.Running):
                motion.cancel()
            raise RuntimeError(f"Index finger motion ended in {outcome}: {motion.error}")
        feedback = await hand.state.positions_deg()
        logger.info("Index finger J%d–J%d: target %s, feedback %s", start, start + 2, format_angles(positions), format_angles(feedback[joints]))


async def main(port_name=None):
    logger.info("Connecting to a Revo3 hand over Modbus...")
    manager, hand = await connect_modbus_revo3(port_name=port_name)
    logger.info("Connected to Revo3")

    try:
        layout = hand.joint_layout
        if layout is not None and layout.joint_count in (13, 16):
            await run_compact_index_finger(hand, layout.joint_count)
            return
        if layout is None or layout.joint_count != 21:
            raise RuntimeError("This example requires a 13-, 16-, or 21-joint layout")
        config = await hand.config.snapshot()
        health = await hand.health.snapshot()
        if (teaching_mode_blocks_motion(config) or config.software_stop_enabled or health.system_state
                or health.error_code or health.faulted_motor_count):
            raise RuntimeError("Device health or control flags prevent motion")
        thumb_targets = [30.0, 0.0, 0.0, 0.0, 0.0]
        finger_targets = [0.0, 45.0, 45.0, 0.0]
        for joint, target in enumerate(finger_targets + thumb_targets, start=12):
            low = config.joint_min_position_deg[joint]
            high = config.joint_max_position_deg[joint]
            if not (math.isfinite(low) and math.isfinite(high) and low <= 0 <= target <= high):
                raise RuntimeError(f"Target outside configured limits for J{joint}")
        status = await hand.state.snapshot()
        logger.info(
            "Initial thumb positions [Flex, MCP, IP, Abd, Rotation]: %s",
            format_angles(status.positions_deg[16:21]),
        )

        duration = 2.0
        dt = 0.01
        logger.info("Moving thumb to %s over %.1f seconds", thumb_targets, duration)
        motion = await hand.motion.move_thumb(thumb_targets, duration, dt=dt)
        await motion.wait(timeout=duration + 2.0)

        await asyncio.sleep(0.1)
        status = await hand.state.snapshot()
        logger.info("Current thumb positions: %s", format_angles(status.positions_deg[16:21]))

        logger.info("Returning thumb to zero")
        motion = await hand.motion.move_thumb([0.0] * 5, duration, dt=dt)
        await motion.wait(timeout=duration + 2.0)

        finger_id = 1
        logger.info("Moving finger %d to %s", finger_id, finger_targets)
        motion = await hand.motion.move_finger(
            finger_id,
            finger_targets,
            duration,
            dt=dt,
        )
        await motion.wait(timeout=duration + 2.0)

        await asyncio.sleep(0.1)
        status = await hand.state.snapshot()
        logger.info(
            "Current finger positions [Abd, MCP, PIP, DIP]: %s",
            format_angles(status.positions_deg[12:16]),
        )

        logger.info("Returning finger %d to zero", finger_id)
        motion = await hand.motion.move_finger(
            finger_id,
            [0.0] * 4,
            duration,
            dt=dt,
        )
        await motion.wait(timeout=duration + 2.0)
    finally:
        await close_revo3(manager, hand)
        logger.info("Modbus connection closed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--port", "-p")
    parser.add_argument(
        "--move", "--run",
        action="store_true",
        help="Acknowledge that this example sends motion commands",
    )
    args = parser.parse_args()
    if not args.move:
        parser.print_help()
        print("\nNo connection opened and no motion command sent. Pass --move to run.")
        raise SystemExit(0)
    asyncio.run(main(args.port))
