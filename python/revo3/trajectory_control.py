#!/usr/bin/env python3
"""Revo3 hand trajectory example."""

import asyncio
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common_init import cleanup_session, parse_args_and_init
from common_imports import sdk


async def main():
    parser = argparse.ArgumentParser(add_help=True, description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--move", "--run",
        action="store_true",
        help="Acknowledge that this example sends motion commands",
    )
    if not {"--move", "--run"}.intersection(sys.argv[1:]):
        parser.print_help()
        print("\nNo connection opened and no motion command sent. Pass --move to run.")
        return 0

    ctx, _, _ = await parse_args_and_init(sys.argv, parser, strict=True)
    if ctx is None:
        return 1

    try:
        hand = ctx.hand
        layout = hand.joint_layout
        if layout is None:
            raise RuntimeError("Joint layout is unavailable")
        joint_count = layout.joint_count

        print("=== Revo3 Python Hand Trajectory Demo ===")
        if joint_count not in (13, 16, 21):
            raise RuntimeError("Unsupported joint layout")
        config = await hand.config.snapshot()
        minimums = config.joint_min_position_deg
        maximums = config.joint_max_position_deg
        if joint_count != 21:
            initial = list(await hand.state.positions_deg())
            if any(len(values) != joint_count for values in (initial, minimums, maximums)):
                raise RuntimeError(f"Expected {joint_count} joint positions and limits")
            if any(not low <= value <= high for low, value, high in zip(minimums, initial, maximums)):
                raise RuntimeError("Current posture falls outside the configured limits")
            joint = 1
            target = min(initial[joint] + 5.0, maximums[joint])
            if target == initial[joint]:
                target = max(initial[joint] - 5.0, minimums[joint])
            if target == initial[joint]:
                raise RuntimeError(f"J{joint} has no available travel")
            print(f"J{joint}: {initial[joint]:.2f} -> {target:.2f} deg, then restore the starting posture")
            await wait_for_motion(await hand.motion.move_joint(joint, target, duration=1.5, dt=0.01), 3.0)
            await wait_for_motion(await hand.motion.move_to(initial, duration=1.5, dt=0.01), 3.0)
            return 0

        targets = [0.0] * joint_count
        for joint in (2, 6, 10, 14, 18):
            targets[joint] = 45.0
        if len(minimums) != joint_count or len(maximums) != joint_count:
            raise RuntimeError(f"Expected {joint_count} joint limits")
        for joint, target in enumerate(targets):
            peak = 30.0 if joint == 3 else target
            if not minimums[joint] <= 0.0 <= peak <= maximums[joint]:
                raise RuntimeError(f"Target outside configured limits for J{joint}")

        print("Single joint: J3 -> 30 deg over 1.5 s")
        motion = await hand.motion.move_joint(3, 30.0, duration=1.5, dt=0.01)
        await wait_for_motion(motion, 3.0)

        print("Single joint: J3 -> 0 deg at 25 rpm")
        motion = await hand.motion.move_joint(3, 0.0, speed=25.0, dt=0.01)
        await wait_for_motion(motion, 5.0)

        print("Full hand: J2/J6/J10/J14/J18 -> 45 deg with custom gains")
        motion = await hand.motion.move_to(targets, duration=2.0, kp=5.0, kd=0.5, dt=0.01)
        await wait_for_motion(motion, 4.0)

        print("Full hand: all joints -> 0 deg at 25 rpm")
        motion = await hand.motion.move_to([0.0] * joint_count, speed=25.0, dt=0.01)
        await wait_for_motion(motion, 8.0)
        return 0
    finally:
        await cleanup_session(ctx)


async def wait_for_motion(motion, timeout):
    state = await motion.wait(timeout=timeout)
    if state != sdk.OperationState.Succeeded:
        if motion.error is not None:
            raise motion.error
        raise RuntimeError(f"Motion ended in {state}")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
