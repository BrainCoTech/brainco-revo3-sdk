"""Inspect control state, handle conflicts and reconnect without resuming motion."""

import argparse
import asyncio

from bc_revo3_sdk import main_mod as sdk


async def inspect(hand):
    config = await hand.config.snapshot()
    health = await hand.health.snapshot()
    frame = await hand.state.snapshot()
    print(f"SN={hand.device_info.serial_number} stopped={config.software_stop_enabled} "
          f"safety={health.safety_state} error={health.error_code} "
          f"faults={health.faulted_motor_count} positions_deg={list(frame.positions_deg)}")
    return config.software_stop_enabled


async def initial_serial(args):
    manager = sdk.Manager()
    try:
        hand = await manager.connect_auto(port=args.port, slave_id=args.slave_id)
        serial = hand.device_info.serial_number
        await hand.close()
        if not serial:
            raise RuntimeError("Cannot verify identity without SN")
        return serial
    finally:
        await manager.close()


async def run(args):
    if args.action == "reconnect":
        serial = await initial_serial(args)
        await asyncio.sleep(0.3)
    manager = sdk.Manager()
    try:
        hand = await manager.connect_auto(port=args.port, slave_id=args.slave_id)
        if args.action == "stop":
            await hand.motion.software_stop()
        elif args.action == "clear":
            await hand.motion.clear_software_stop()
        elif args.action == "reconnect":
            if hand.device_info.serial_number != serial:
                raise RuntimeError("Unexpected hand after reconnection")
        elif args.action == "conflict":
            owner = hand.motion.open_servo()
            try:
                try:
                    second = hand.motion.open_servo()
                except sdk.SdkError as exc:
                    if exc.code != sdk.SdkErrorCode.ControlConflict:
                        raise
                    print("ControlConflict: release the existing owner before opening another session")
                else:
                    second.close()
                    raise RuntimeError("Expected a control conflict")
            finally:
                owner.close()
        stopped = await inspect(hand)
        if args.action in ("stop", "clear") and stopped != (args.action == "stop"):
            raise RuntimeError("Stop readback mismatch")
        await hand.close()
    except sdk.SdkError as exc:
        print(f"effect={exc.operation_effect} recovery={exc.recovery_requirement}. "
              "Check the connection and state before retrying. No automatic write retry.")
        raise
    finally:
        await manager.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--action", choices=["inspect", "stop", "clear", "conflict", "reconnect"],
                        default="inspect")
    parser.add_argument("--run", action="store_true")
    options = parser.parse_args()
    if options.action not in ("inspect", "reconnect") and not options.run:
        parser.error("Check the target and workspace before passing --run")
    if options.slave_id is not None and not 1 <= options.slave_id <= 255:
        parser.error("Invalid slave ID")
    asyncio.run(run(options))
