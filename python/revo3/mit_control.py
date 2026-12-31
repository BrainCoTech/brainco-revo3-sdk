"""Run a quintic MIT plan through the Revo3 2.0 Manager API."""

import argparse
import asyncio
import math
import time

from bc_revo3_sdk import main_mod as sdk

DEG_PER_SECOND_PER_RPM = 6.0
FULL_HAND_JOINTS = (1, 5, 9, 13, 16, 20)
MIN_RANGE_FRACTION = 0.05
MAX_RANGE_FRACTION = 0.95
DEFAULT_INITIAL_POSITION_TOLERANCE_DEG = 0.1
QUINTIC_PEAK_RATE_FACTOR = 1.875


def quintic_sample(start: float, target: float, duration: float, elapsed: float) -> tuple[float, float]:
    ratio = min(max(elapsed / duration, 0.0), 1.0)
    blend = 10.0 * ratio**3 - 15.0 * ratio**4 + 6.0 * ratio**5
    blend_rate = (30.0 * ratio**2 - 60.0 * ratio**3 + 30.0 * ratio**4) / duration
    distance = target - start
    return start + distance * blend, distance * blend_rate / DEG_PER_SECOND_PER_RPM


async def send_zero_gains(session, positions: list[float]) -> None:
    zeros = [0.0] * len(positions)
    await session.send_mit(positions, zeros, zeros, zeros, zeros)


async def run_segment(
    hand,
    session,
    start_positions: list[float],
    target_positions: list[float],
    args: argparse.Namespace,
) -> int:
    period = 1.0 / args.frequency
    started_at = time.perf_counter()
    cycle = 0
    joint_count = len(start_positions)
    while True:
        elapsed = min(time.perf_counter() - started_at, args.duration)
        positions = start_positions.copy()
        velocities = [0.0] * joint_count
        for joint in args.joints:
            positions[joint], velocities[joint] = quintic_sample(
                start_positions[joint], target_positions[joint], args.duration, elapsed
            )

        kp = [args.kp] * joint_count
        kd = [args.kd] * joint_count
        feedforward_current_ma = [0.0] * joint_count
        await session.send_mit(positions, velocities, kp, kd, feedforward_current_ma)
        cycle += 1

        if cycle % max(args.frequency, 1) == 0 or elapsed >= args.duration:
            state = await hand.state.snapshot()
            observed = " ".join(
                f"J{joint}={state.positions_deg[joint]:.2f} degree"
                for joint in args.joints
            )
            print(f"cycle={cycle} {observed}")
        if elapsed >= args.duration:
            return cycle

        next_tick = started_at + cycle * period
        await asyncio.sleep(max(0.0, next_tick - time.perf_counter()))


async def run(args: argparse.Namespace) -> None:
    manager = sdk.Manager()
    hand = None
    session = None
    try:
        hand = await manager.connect_auto(port=args.port, slave_id=args.slave_id)
        layout = hand.joint_layout
        if layout is None:
            raise RuntimeError("Joint layout is unavailable")
        joint_count = layout.joint_count
        args.joints = ((args.joint,) if args.joint is not None
                       else FULL_HAND_JOINTS if joint_count == 21 else (1,))
        if any(not 0 <= joint < joint_count for joint in args.joints):
            raise RuntimeError(f"Joint index must be in 0..{joint_count - 1}")

        snapshot = await hand.state.snapshot()
        config = await hand.config.snapshot()
        speed_limit = getattr(args, "speed_limit_rpm", None)
        has_device_limits = getattr(config, "speed_limits_available", True)
        if not has_device_limits and (
            speed_limit is None or not 0.0 < speed_limit <= 327.67
        ):
            raise RuntimeError("Device speed limits unavailable. Supply an application limit with --speed-limit-rpm (0 < rpm <= 327.67).")
        initial_positions = list(snapshot.positions_deg)
        if len(initial_positions) != joint_count:
            raise RuntimeError(f"Expected {joint_count} initial joint positions")
        for joint in range(joint_count):
            minimum = config.joint_min_position_deg[joint]
            maximum = config.joint_max_position_deg[joint]
            if not (math.isfinite(minimum) and math.isfinite(maximum) and minimum < maximum):
                raise RuntimeError(
                    f"Invalid configured position limits for J{joint}: "
                    f"limits=[{minimum:.4f}, {maximum:.4f}] deg"
                )
            if not math.isfinite(initial_positions[joint]):
                raise RuntimeError(
                    f"Invalid initial feedback for J{joint}: "
                    f"initial={initial_positions[joint]} deg, "
                    f"limits=[{minimum:.4f}, {maximum:.4f}] deg"
                )
            if not minimum <= initial_positions[joint] <= maximum:
                below_minimum = initial_positions[joint] < minimum
                excess = (
                    minimum - initial_positions[joint]
                    if below_minimum
                    else initial_positions[joint] - maximum
                )
                message = (
                    f"Initial feedback for J{joint} is outside the configured position range: "
                    f"initial={initial_positions[joint]:.4f} deg, "
                    f"limits=[{minimum:.4f}, {maximum:.4f}] deg, "
                    f"{'below minimum' if below_minimum else 'above maximum'} by {excess:.4f} deg"
                )
                if excess > args.initial_position_tolerance_deg:
                    raise RuntimeError(message)
                print(
                    f"Warning: {message}; accepted with initial position tolerance "
                    f"{args.initial_position_tolerance_deg:.4f} deg. "
                    "The trajectory uses the nearest configured position limit.",
                    flush=True,
                )
                initial_positions[joint] = min(max(initial_positions[joint], minimum), maximum)
        target_positions = initial_positions.copy()
        for joint in args.joints:
            minimum = config.joint_min_position_deg[joint]
            maximum = config.joint_max_position_deg[joint]
            target_positions[joint] = minimum + args.range_fraction * (maximum - minimum)
            distance = target_positions[joint] - initial_positions[joint]
            minimum_speed = config.joint_min_speed_rpm[joint] if has_device_limits else -speed_limit
            maximum_speed = config.joint_max_speed_rpm[joint] if has_device_limits else speed_limit
            if not (math.isfinite(minimum_speed) and math.isfinite(maximum_speed)
                    and minimum_speed <= maximum_speed and maximum_speed > 0.0):
                raise RuntimeError(f"Invalid configured speed limits for joint {joint}")
            # Signed limits constrain both legs; nonnegative limits describe speed magnitudes.
            allowed_speed = (min(maximum_speed, abs(minimum_speed))
                             if minimum_speed < 0.0 else maximum_speed)
            peak_speed = (
                QUINTIC_PEAK_RATE_FACTOR
                * abs(distance)
                / args.duration
                / DEG_PER_SECOND_PER_RPM
            )
            if not (math.isfinite(allowed_speed) and allowed_speed > 0.0):
                raise RuntimeError(f"Invalid configured speed limit for joint {joint}")
            if peak_speed > allowed_speed:
                minimum_duration = (
                    QUINTIC_PEAK_RATE_FACTOR
                    * abs(distance)
                    / allowed_speed
                    / DEG_PER_SECOND_PER_RPM
                )
                raise RuntimeError(
                    f"Joint {joint} requires duration >= {minimum_duration:.3f}s "
                    f"for the configured {allowed_speed:.2f} rpm speed limit"
                )
            print(
                f"J{joint}: initial={initial_positions[joint]:.2f} degree, "
                f"target={target_positions[joint]:.2f} degree, "
                f"peak_velocity={peak_speed:.2f}/{allowed_speed:.2f} rpm"
            )

        last_positions = initial_positions.copy()
        timeout = args.command_timeout_ms
        if timeout is None:
            timeout = max(math.ceil(1000.0 / args.frequency), 100 if joint_count == 21 else 1000)
        session = hand.motion.open_servo(command_timeout_ms=timeout)
        started_at = time.perf_counter()
        command_count = 0
        for _ in range(args.repeat):
            command_count += await run_segment(
                hand, session, initial_positions, target_positions, args
            )
            last_positions = target_positions.copy()
            command_count += await run_segment(
                hand, session, target_positions, initial_positions, args
            )
            last_positions = initial_positions.copy()

        elapsed = time.perf_counter() - started_at
        print(
            f"MIT rate: {command_count / elapsed:.1f} Hz actual, "
            f"{args.frequency} Hz requested"
        )
    finally:
        if session is not None:
            try:
                await send_zero_gains(session, last_positions)
            except Exception as error:
                print(f"Failed to clear MIT gains: {error}")
            finally:
                session.close()
        if hand is not None:
            await hand.close()
        await manager.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(allow_abbrev=False, description="Run a repeating 2.0 MIT trajectory")
    parser.add_argument("--port")
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--joint", type=int, help="Control one joint instead of the example group")
    parser.add_argument(
        "--range-fraction",
        type=float,
        default=0.5,
        help="Target fraction within the configured position range (0.05 to 0.95)",
    )
    parser.add_argument("--duration", type=float, default=0.8, help="Seconds per segment")
    parser.add_argument("--speed-limit-rpm", type=float, help="Application speed limit when device limits are unavailable")
    parser.add_argument(
        "--initial-position-tolerance-deg",
        type=float,
        default=DEFAULT_INITIAL_POSITION_TOLERANCE_DEG,
        help=(
            "Allowed nonnegative initial position overrun in degrees (default: 0.1); "
            "the trajectory uses the nearest configured position limit"
        ),
    )
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--frequency", type=int, default=100)
    parser.add_argument("--command-timeout-ms", type=int,
                        help="Servo timeout in ms (default: 100 for 21 DOF, 1000 for 13/16 DOF)")
    parser.add_argument("--kp", type=float, default=3.0)
    parser.add_argument("--kd", type=float, default=0.3)
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if not args.run:
        parser.error("Pass --run after checking the work area and independent stop path")
    if not (
        (args.slave_id is None or 0 <= args.slave_id <= 247)
        and (args.joint is None or args.joint >= 0)
        and args.repeat > 0
        and 0 < args.frequency <= 10_000
        and (args.command_timeout_ms is None or args.command_timeout_ms >= math.ceil(1000.0 / args.frequency))
        and math.isfinite(args.range_fraction)
        and MIN_RANGE_FRACTION <= args.range_fraction <= MAX_RANGE_FRACTION
        and math.isfinite(args.duration)
        and args.duration > 0.0
        and (
            args.speed_limit_rpm is None
            or (math.isfinite(args.speed_limit_rpm) and 0.0 < args.speed_limit_rpm <= 327.67)
        )
        and math.isfinite(args.initial_position_tolerance_deg)
        and args.initial_position_tolerance_deg >= 0.0
        and math.isfinite(args.kp)
        and 0.0 <= args.kp <= 10.0
        and math.isfinite(args.kd)
        and 0.0 <= args.kd <= 10.0
    ):
        parser.error("invalid MIT plan configuration")
    return args


if __name__ == "__main__":
    try:
        asyncio.run(run(parse_args()))
    except sdk.SdkError as error:
        print(
            f"SDK error: code={error.code}, "
            f"effect={error.operation_effect}, message={error.message}"
        )
        if error.operation_effect == sdk.OperationEffect.Indeterminate:
            print("Command result is unknown; read state before deciding whether to retry")
        raise SystemExit(1) from error
    except (RuntimeError, ValueError) as error:
        print(f"Error: {error}")
        raise SystemExit(1) from error
