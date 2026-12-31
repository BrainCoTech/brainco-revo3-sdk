"""Read shared background streams. Use --run --submit for continuous position submissions."""

import argparse
import asyncio
import sys
from contextlib import AsyncExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from servo_example import add_protocol_option, checked_positions, discovery_protocol, schedule

from bc_revo3_sdk import main_mod as sdk


async def report(topic, subscription):
    for _ in range(1 if topic in ("health", "touch") else 3):
        await asyncio.wait_for(subscription.next(), timeout=3.0)
    frame = subscription.latest()
    if frame is None:
        raise RuntimeError(f"{topic} has no cached sample")
    values = frame if isinstance(frame, list) else type(frame).__name__
    print(f"{topic}: {values}, {subscription.stats()}")


async def drain_submissions(session):
    # The producer has stopped. Count all outcomes, including targets replaced before dispatch.
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 1.0
    while loop.time() < deadline:
        stats = session.submission_stats()
        if stats["failed"]:
            raise RuntimeError(f"Background position transfer failed: {stats}")
        if stats["completed"] + stats["replaced"] == stats["submitted"]:
            return stats
        if session.state != sdk.ServoSessionState.Active:
            raise RuntimeError(f"Servo session ended with pending submissions: {session.state}, {stats}")
        await asyncio.sleep(0.005)
    raise TimeoutError(f"Timed out draining submissions: {session.submission_stats()}")


async def send_pose(hand, feedback, *, submit):
    positions = await checked_positions(hand)
    session = hand.motion.acquire_control("background_streams")
    try:
        if submit:
            hand.motion.set_control_rate_hz(50)
        print(f"Active control: {hand.motion.control_status()}")
        if not submit:
            await session.send_position(positions)
            print("Position transport complete")
            return

        # Submit faster than the dispatch limit so newer targets can replace pending ones.
        async for _ in schedule(duration=1.0, rate=100):
            session.submit_position(positions)
        stats = await drain_submissions(session)
        print(f"Submission statistics: {stats}")
        print(f"Background feedback: {feedback.stats()}")
    finally:
        session.close()


async def run(args):
    async with AsyncExitStack() as stack:
        manager = sdk.Manager()
        stack.push_async_callback(manager.close)
        hand = await manager.connect_auto(
            port=args.port, slave_id=args.slave_id, protocol=discovery_protocol(args)
        )
        stack.push_async_callback(hand.close)
        print(f"Local control: {hand.motion.control_status()}")

        if args.joint_field:
            joint_sub = hand.state.start_joint_stream(field=args.joint_field, period=0.02)
            stack.callback(joint_sub.close)
            feedback = joint_sub
        else:
            state_sub = hand.state.start_stream(period=0.02)
            stack.callback(state_sub.close)
            feedback = state_sub
        health_sub = hand.health.start_stream(period=1.0)
        stack.callback(health_sub.close)
        await report(args.joint_field or "state", feedback)
        await report("health", health_sub)
        if args.touch or args.touch_module:
            touch_sub = (hand.touch.start_stream(period=0.05, module_indices=args.touch_module)
                         if args.touch_module else hand.touch.start_stream(period=0.05))
            stack.callback(touch_sub.close)
            await report("touch", touch_sub)
        if args.run:
            await asyncio.wait_for(send_pose(hand, feedback, submit=args.submit), timeout=5.0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--port")
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    add_protocol_option(parser)
    parser.add_argument(
        "--joint-field", choices=("positions_deg", "velocities_rpm", "currents_ma"),
        help="Poll a single joint field instead of full hand state",
    )
    touch = parser.add_mutually_exclusive_group()
    touch.add_argument("--touch", action="store_true", help="Read all main-link touch modules")
    touch.add_argument("--touch-module", type=int, action="append", metavar="ID",
                       help="Read a module_id from the touch layout. Repeat to select more.")
    parser.add_argument("--run", action="store_true", help="Send the current pose; may change hand support")
    parser.add_argument("--submit", action="store_true",
                        help="With --run, submit the current pose for 1 s at 100 Hz, capped at 50 Hz on the bus")
    args = parser.parse_args()
    if args.submit and not args.run:
        parser.error("--submit requires --run")
    asyncio.run(run(args))
