"""Inspect touch configuration and optionally test read modes or tare."""

import argparse
import asyncio
import sys
from pathlib import Path

from bc_revo3_sdk import main_mod as sdk

if __package__ and "." in __package__:
    from ..utils import enum_name, validate_count_interval
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from utils import enum_name, validate_count_interval

if __package__:
    from .touch_common import supports_read_mode, supports_value_mode
else:
    from touch_common import supports_read_mode, supports_value_mode


def parse_args():
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Inspect touch configuration (read-only by default)")
    parser.add_argument("--protocol", choices=["canfd", "modbus", "rs485", "auto"], default="auto")
    parser.add_argument("--port", default=None, help="Port name (e.g. brainco:0 or /dev/ttyUSB0)")
    parser.add_argument("--slave-id", type=lambda x: int(x, 0), default=None, help="Slave ID (e.g. 0x7F or 127)")
    parser.add_argument("--count", type=int, default=5, help="Number of telemetry frames to read")
    parser.add_argument("--interval", type=float, default=0.1, help="Polling interval in seconds")
    parser.add_argument("--test-tare", action="store_true", help="Tare all applicable modules with sensors unloaded, then read a frame")
    parser.add_argument(
        "--test-modes",
        action="store_true",
        help="Test PointArray and the legacy secondary-calibrated summary mode",
    )
    args = parser.parse_args()
    validate_count_interval(parser, args.count, args.interval)
    return args


async def report_frame(touch, label):
    frame = await touch.snapshot()
    valid = sum(m.sample_state == sdk.TouchSampleState.Valid for m in frame.modules)
    print(f"{label}: {valid}/{len(frame.modules)} valid modules")


async def check_config(touch, args):
    layout = touch.layout
    if not layout or not layout.modules:
        raise RuntimeError("No tactile modules detected")
    print(f"Touch modules: {len(layout.modules)}")
    # Check mode support before any write, including a combined tare request.
    print(f"Enabled mask: 0x{await touch.enabled_mask():04x}")
    for module in layout.modules:
        if supports_value_mode(module):
            value = await touch.value_mode(module.module_id)
            print(f"Module {module.module_id} value mode: {enum_name(value)}")
    if args.test_modes or supports_read_mode(layout.modules):
        original = await touch.read_mode()
        print(f"Read mode: {enum_name(original)}")
    for index in range(args.count):
        await report_frame(touch, f"Frame {index + 1}")
        if index + 1 < args.count:
            await asyncio.sleep(args.interval)

    if args.test_tare:
        await touch.tare()
        await asyncio.sleep(0.1)
        await report_frame(touch, "Post-tare")
    if args.test_modes:
        mode = sdk.TouchReadMode
        alternate = mode.LegacyForceSummary if original == mode.PointArray else mode.PointArray
        async def restore():
            await touch.set_read_mode(original)
            await asyncio.sleep(0.05)
            if await touch.read_mode() != original:
                raise RuntimeError("Mode restore readback mismatch")
            print(f"Restored {enum_name(original)}")

        try:
            await touch.set_read_mode(alternate)
            await asyncio.sleep(0.05)
            if await touch.read_mode() != alternate:
                raise RuntimeError("Mode readback mismatch")
            await report_frame(touch, enum_name(alternate))
        except (Exception, asyncio.CancelledError):
            try:
                await restore()
            except (Exception, asyncio.CancelledError) as error:
                print(f"Warning: could not restore read mode: {error}", file=sys.stderr)
            raise
        else:
            await restore()


async def run(args):
    protocol = {"auto": sdk.ProtocolType.Auto, "canfd": sdk.ProtocolType.CanFd,
                "rs485": sdk.ProtocolType.Modbus, "modbus": sdk.ProtocolType.Modbus}[args.protocol]
    manager = sdk.Manager()
    try:
        hand = await manager.connect_auto(
            port=args.port,
            protocol=protocol,
            slave_id=args.slave_id,
        )
        await check_config(hand.touch, args)
    finally:
        await manager.close()


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
