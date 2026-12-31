"""Inspect configuration and optionally start calibration or maintenance operations."""

import argparse
import sys
from pathlib import Path
import math
import asyncio

from bc_revo3_sdk import main_mod as sdk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from servo_example import teaching_mode_status


async def wait_for_operation(name: str, handle, timeout: float) -> None:
    state = await handle.wait(timeout=timeout)
    print(f"{name}: id={handle.id}, state={state}")
    if handle.error:
        error = handle.error
        print(
            f"{name} error: code={error.code}, "
            f"effect={error.operation_effect}, recovery={error.recovery_requirement}, "
            f"message={error.message}"
        )


async def run(args: argparse.Namespace) -> None:
    manager = sdk.Manager()
    hand = None
    try:
        hand = await manager.connect_auto(port=args.port, slave_id=args.slave_id)

        # A later touch read failure does not discard successful motor reads.
        for refresh in (hand.refresh_device_info, hand.refresh_firmware_info):
            try:
                await refresh()
            except sdk.SdkError as error:
                print(f"Metadata refresh incomplete: {error}")
        info = hand.device_info
        print(f"Motor serial numbers: {info.motor_serial_numbers if info else []}")
        print(f"Motor firmware versions: {hand.firmware_info.motor_firmware_versions}")

        device_config = await hand.config.snapshot()
        teaching = teaching_mode_status(device_config)
        runtime = hand.config.runtime_options
        statistics = hand.statistics
        print(
            "DeviceConfig: "
            f"slave_id={device_config.slave_id}, "
            f"rs485_baudrate={device_config.rs485_baudrate}, "
            f"canfd_baudrate={device_config.canfd_baudrate}, "
            f"buzzer_enabled={device_config.buzzer_enabled}, "
            f"vibration_enabled={device_config.vibration_enabled}, "
            f"touch_screen_enabled={device_config.touch_screen_enabled}, "
            f"teaching_mode_enabled={teaching if teaching is not None else 'unavailable'}, "
            f"software_stop_enabled={device_config.software_stop_enabled}, "
            f"use_broadcast_id={device_config.use_broadcast_id}, "
            "power_on_auto_calibration_enabled="
            f"{device_config.power_on_auto_calibration_enabled}, "
            f"auto_clear_motor_faults_enabled={device_config.auto_clear_motor_faults_enabled}, "
        )
        print(f"Joint protection currents (mA): {device_config.joint_protect_current_ma}")

        print(f"Joint position minimums (deg): {device_config.joint_min_position_deg}")
        print(f"Joint position maximums (deg): {device_config.joint_max_position_deg}")
        print(f"Joint speed minimums (rpm): {device_config.joint_min_speed_rpm}")
        print(f"Joint speed maximums (rpm): {device_config.joint_max_speed_rpm}")
        print(
            "RuntimeOptions: "
            f"state_subscription_period_ms={runtime.state_subscription_period_ms}, "
            f"servo_command_timeout_ms={runtime.servo_command_timeout_ms}"
        )
        print(
            "RuntimeStatistics: "
            f"state_reads={statistics.state_reads}, "
            f"touch_reads={statistics.touch_reads}, "
            f"commands_sent={statistics.commands_sent}"
        )

        if args.new_slave_id is not None:
            if not args.run:
                print(f"Read-only: would set slave ID to {args.new_slave_id}; add --run to write")
                return
            serial_number = info.serial_number if info else None
            try:
                await hand.config.set_slave_id(args.new_slave_id)
            finally:
                # Release the invalidated transport even when the write result is uncertain.
                await manager.close()
                hand = None
            manager = sdk.Manager()
            hand = await manager.connect_auto(
                port=args.port, slave_id=args.new_slave_id, broadcast=False
            )
            actual_config = await hand.config.snapshot()
            if actual_config.slave_id != args.new_slave_id:
                raise RuntimeError("Rediscovered device has an unexpected slave ID")
            actual_info = hand.device_info
            if serial_number and (not actual_info or actual_info.serial_number != serial_number):
                raise RuntimeError("Rediscovered device has an unexpected serial number")
            print(f"New Manager connected; verified slave ID: {actual_config.slave_id}")
            return

        if args.calibrate:
            await hand.calibration.calibrate_joints()
            print("calibration command sent")
        if args.reboot:
            await wait_for_operation("reboot", hand.maintenance.reboot(), args.timeout)
    finally:
        try:
            if hand is not None:
                await hand.close()
        finally:
            await manager.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", nargs="?", choices=["inspect", "set-id", "calibrate", "reboot"])
    parser.add_argument("--port")
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--calibrate", action="store_true")
    parser.add_argument("--reboot", action="store_true")
    parser.add_argument("--new-slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--run", action="store_true", help="Execute the operation. Isolate the hand before changing ID.")
    args = parser.parse_args()
    if args.slave_id is not None and not 1 <= args.slave_id <= 255:
        parser.error("Invalid slave ID")
    if not math.isfinite(args.timeout) or not 0 < args.timeout <= 2147483:
        parser.error("Invalid operation timeout")
    if args.action and (args.calibrate or args.reboot):
        parser.error("Choose one action")
    if args.action == "set-id" and args.new_slave_id is None:
        parser.error("set-id requires --new-slave-id ID")
    if args.action not in (None, "set-id") and args.new_slave_id is not None:
        parser.error("Only set-id accepts --new-slave-id")
    args.calibrate |= args.action == "calibrate"
    args.reboot |= args.action == "reboot"
    if args.calibrate and args.reboot:
        parser.error("Choose one action")
    if (args.calibrate or args.reboot) and not args.run:
        parser.error("Calibration and reboot require --run")
    if args.new_slave_id is not None:
        if not 1 <= args.new_slave_id <= 247:
            parser.error("--new-slave-id must be in 1..247")
        if args.calibrate or args.reboot:
            parser.error("Do not combine an ID change with calibration or reboot")
    return args


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
