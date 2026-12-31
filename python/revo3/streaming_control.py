"""Open a Motion streaming-control session and hold the current joint positions."""

import argparse
import asyncio
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from servo_example import add_protocol_option, checked_positions, discovery_protocol, schedule, validate

from bc_revo3_sdk import main_mod as sdk


async def run(args: argparse.Namespace) -> None:
    validate(args)
    manager = sdk.Manager()
    hand = None
    session = None
    try:
        hand = await manager.connect_auto(
            port=args.port, slave_id=args.slave_id, protocol=discovery_protocol(args)
        )
        target = await checked_positions(hand, args.joint, args.offset_deg)
        initial = target[args.joint]
        session = hand.motion.open_servo(command_timeout_ms=100)
        async for phase in schedule(args.duration, args.rate):
            target[args.joint] = initial + args.offset_deg * (1 - math.cos(math.tau * phase)) / 2
            await session.send_position(target)
        if args.offset_deg:
            target[args.joint] = initial
            await session.send_position(target)
        print(f"Servo session state before close: {session.state}")
    finally:
        if session is not None:
            session.close()
        if hand is not None:
            await hand.close()
        await manager.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--port")
    add_protocol_option(parser)
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--joint", type=int, default=1)
    parser.add_argument("--offset-deg", type=float, default=0.0, help="Optional excursion from the initial position")
    parser.add_argument("--duration", type=float, default=1.0)
    parser.add_argument("--rate", type=float, default=50.0)
    parser.add_argument("--run", action="store_true", required=True,
                        help="Send Servo commands after checking the workspace and independent stop path")
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
