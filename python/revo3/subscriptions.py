"""Read or record concurrent State, Touch, and Health subscriptions."""

import argparse
import asyncio
import sys
import json
import math
from contextlib import AsyncExitStack
from pathlib import Path

from bc_revo3_sdk import main_mod as sdk

if __package__ and "." in __package__:
    from ..utils import enum_name, timestamp_record
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from utils import enum_name, timestamp_record


def state_record(frame) -> dict:
    return {
        "timestamp": timestamp_record(frame.timestamp, clock_name_only=True),
        "positions_deg": frame.positions_deg,
        "velocities_rpm": frame.velocities_rpm,
        "currents_ma": frame.currents_ma,
        "operating_states": frame.operating_states,
    }


def touch_record(frame) -> dict:
    modules = []
    for module in frame.modules:
        force = module.force3d
        torque = module.torque2d
        diagnostics = module.diagnostics
        modules.append({
            "layout_id": module.layout_id,
            "module_id": module.module_id,
            "region": enum_name(module.region),
            "region_index": module.region_index,
            "sample_state": enum_name(module.sample_state),
            "points": module.points,
            "regional_forces_mn": module.regional_forces_mn,
            "resultant_force_mn": module.resultant_force_mn,
            "force3d": {"x": force.x, "y": force.y, "z": force.z} if force else None,
            "torque2d": {"x": torque.x, "y": torque.y} if torque else None,
            "diagnostics": {
                "module_status_raw": diagnostics.module_status_raw,
                "sensor_fault_code_raw": diagnostics.sensor_fault_code_raw,
            } if diagnostics else None,
        })
    return {
        "timestamp": timestamp_record(frame.timestamp, clock_name_only=True),
        "sequence": frame.sequence,
        "modules": modules,
    }


def health_record(health) -> dict:
    return {
        "observed_at": timestamp_record(health.observed_at, clock_name_only=True),
        "safety_state": enum_name(health.safety_state),
        "system_state": health.system_state,
        "error_code": health.error_code,
        "faulted_motor_count": health.faulted_motor_count,
        "motor_fault_codes": health.motor_fault_codes,
        "current_ma": health.current_ma,
        "voltage_v": health.voltage_v,
        "power_w": health.power_w,
        "temperature_c": health.temperature_c,
    }


async def read_frames(topic, subscription, encode, args, output, counts) -> None:
    for index in range(1, args.count + 1):
        try:
            frame = await asyncio.wait_for(subscription.next(), timeout=args.timeout)
        except Exception as exc:
            raise RuntimeError(f"{topic} frame {index} read failed: {type(exc).__name__}: {exc}") from exc
        if output is not None:
            record = {"topic": topic, **encode(frame)}
            output.write(json.dumps(record, allow_nan=False) + "\n")
        elif topic == "state":
            stamp = frame.timestamp
            print(f"State timestamp={stamp.sec}.{stamp.nsec:09d} J0={frame.positions_deg[0]:.2f} deg")
        elif topic == "touch":
            print(f"Touch sequence={frame.sequence} modules={len(frame.modules)}")
        else:
            print(
                f"Health safety={frame.safety_state} system={frame.system_state} "
                f"error={frame.error_code} faulted_motors={frame.faulted_motor_count}"
            )
        counts[topic] = index
    if args.stream:
        print(f"{topic} stream: {subscription.stats()}")


async def run(args: argparse.Namespace) -> None:
    counts = {}
    try:
        async with AsyncExitStack() as stack:
            manager = sdk.Manager()
            stack.push_async_callback(manager.close)
            hand = await manager.connect_auto(port=args.port, slave_id=args.slave_id)
            stack.push_async_callback(hand.close)

            sources = {}
            if "state" in args.topics:
                sources["state"] = (hand.state, args.period, state_record)
            if "touch" in args.topics:
                if hand.touch.layout is None:
                    print("Skipping touch: no touch layout available for this connection.")
                else:
                    sources["touch"] = (hand.touch, args.period, touch_record)
            if "health" in args.topics:
                sources["health"] = (hand.health, args.health_period, health_record)
            if not sources:
                raise RuntimeError("No selected topics are available.")

            output = None
            if args.output is not None:
                output = stack.enter_context(args.output.open("x", encoding="utf-8", buffering=1))

            readers = []
            try:
                for topic, (source, period, encode) in sources.items():
                    subscription = (source.start_stream(period=period) if args.stream
                                    else source.subscribe(period=period))
                    stack.callback(subscription.close)
                    counts[topic] = 0
                    readers.append(asyncio.create_task(
                        read_frames(topic, subscription, encode, args, output, counts)
                    ))
                await asyncio.gather(*readers)
                if output is None:
                    statistics = hand.statistics
                    print(
                        f"RuntimeStatistics: state_reads={statistics.state_reads}, "
                        f"touch_reads={statistics.touch_reads}, "
                        f"failed_operations={statistics.failed_operations}"
                    )
            finally:
                for reader in readers:
                    reader.cancel()
                await asyncio.gather(*readers, return_exceptions=True)
    finally:
        if counts:
            print("Frames collected: " + ", ".join(f"{topic}={count}" for topic, count in counts.items()))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--stream", action="store_true", help="Use shared background polling and print stream statistics")
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument(
        "--topics", nargs="+", choices=("state", "touch", "health"),
        default=("state", "touch", "health"),
    )
    parser.add_argument("--output", type=Path, help="write JSONL to a new file")
    parser.add_argument("--period", type=float, default=0.02, help="state/touch period in seconds")
    parser.add_argument("--health-period", type=float, default=1.0, help="health period in seconds")
    parser.add_argument("--count", type=int, default=3, help="frames per active topic")
    parser.add_argument("--timeout", type=float, default=5.0, help="per-frame timeout in seconds")
    args = parser.parse_args()
    for name in ("period", "health_period", "timeout"):
        value = getattr(args, name)
        if not math.isfinite(value) or value <= 0:
            parser.error(f"--{name.replace('_', '-')} must be finite and positive")
    if args.count <= 0:
        parser.error("--count must be positive")
    return args


if __name__ == "__main__":
    try:
        asyncio.run(run(parse_args()))
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception as exc:
        raise SystemExit(str(exc)) from exc
