"""Concurrent servo streaming control and state subscription demo."""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from servo_example import add_protocol_option, checked_positions, discovery_protocol, schedule, validate

from bc_revo3_sdk import main_mod as sdk


async def state_reader_task(hand: sdk.Hand, stop_event: asyncio.Event) -> None:
    """Read state subscription concurrently at 50Hz."""
    sub = hand.state.subscribe(period=0.02)
    count = 0
    try:
        while not stop_event.is_set():
            frame = await sub.next()
            count += 1
            print(
                f"[State #{count}] ts={frame.timestamp.sec}."
                f"{frame.timestamp.nsec:09d} J0={frame.positions_deg[0]:.2f} degree"
            )
    finally:
        sub.close()


async def control_loop_task(hand: sdk.Hand, stop_event: asyncio.Event, duration: float, rate: float) -> None:
    """Stream position targets concurrently at high frequency (100Hz)."""
    hold_positions = await checked_positions(hand)
    session = hand.motion.open_servo(command_timeout_ms=100)
    steps = 0
    try:
        async for _ in schedule(duration, rate):
            await session.send_position(hold_positions)
            steps += 1
        print(f"Control loop finished {steps} steps (requested {rate} Hz).")
    finally:
        session.close()
        stop_event.set()


async def run(args: argparse.Namespace) -> None:
    validate(args)
    manager = sdk.Manager()
    hand = None
    stop_event = asyncio.Event()
    try:
        hand = await manager.connect_auto(
            port=args.port, slave_id=args.slave_id, protocol=discovery_protocol(args)
        )
        tasks = [
            asyncio.create_task(state_reader_task(hand, stop_event)),
            asyncio.create_task(control_loop_task(hand, stop_event, args.duration, args.rate)),
        ]
        try:
            await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    finally:
        if hand is not None:
            await hand.close()
        await manager.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--port")
    add_protocol_option(parser)
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--duration", type=float, default=1.0)
    parser.add_argument("--rate", type=float, default=100.0)
    parser.add_argument("--run", action="store_true")
    return parser.parse_args()


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
