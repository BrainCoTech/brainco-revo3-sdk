"""Drive one joint with slider-like Servo drag updates."""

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
    try:
        hand = await manager.connect_auto(
            port=args.port, slave_id=args.slave_id, protocol=discovery_protocol(args)
        )
        initial = (await checked_positions(
            hand, args.joint, args.offset_deg, single_joint=True
        ))[args.joint]
        await hand.motion.start_servo_drag(args.joint, initial)
        try:
            async for phase in schedule(args.duration, args.rate):
                target = initial + args.offset_deg * (1 - math.cos(math.tau * phase)) / 2
                hand.motion.update_servo_drag(args.joint, target)
        except BaseException:
            await hand.motion.cancel_servo_drag(args.joint)
            raise
        if args.cancel:
            await hand.motion.cancel_servo_drag(args.joint)
        else:
            await hand.motion.stop_servo_drag(args.joint, initial)
    finally:
        await manager.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--port")
    add_protocol_option(parser)
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--joint", type=int, default=1)
    parser.add_argument("--offset-deg", type=float, default=0.0, help="Optional excursion from the initial position")
    parser.set_defaults(duration=1.0, rate=50.0)
    parser.add_argument("--cancel", action="store_true", help="Cancel without a final hold command")
    parser.add_argument("--run", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
