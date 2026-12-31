"""Record, validate or replay a joint or hand trajectory. Motion requires --run."""

import argparse
import sys
import asyncio
import json
import math
import re
from pathlib import Path

if __package__ and "." in __package__:
    from ..utils import enum_name
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from utils import enum_name

SCHEMA = "revo3.teach.v1"


def validate(data):
    if not isinstance(data, dict) or set(data) != {
        "schema", "product_code", "hand_side", "layout_id", "joint_count",
        "joint", "unit", "period_ms", "positions",
    }:
        raise ValueError("Expected a revo3.teach.v1 trajectory")
    if data["schema"] != SCHEMA or data["unit"] != "deg":
        raise ValueError("Wrong schema or position unit")
    if data["hand_side"] not in ("Left", "Right") or not all(
        re.fullmatch(r"[A-Za-z0-9_.-]+", data[k]) for k in ("product_code", "layout_id")
    ):
        raise ValueError("Missing or invalid device identity")
    count, joint = data["joint_count"], data["joint"]
    if not all(type(data[k]) is int for k in ("joint_count", "joint", "period_ms")):
        raise ValueError("Expected integer metadata")
    if count not in (13, 16, 21) or not -1 <= joint < count or not 1 <= data["period_ms"] <= 2147483647:
        raise ValueError("Invalid joint, layout or period")
    width = count if joint == -1 else 1
    if not isinstance(data["positions"], list) or not data["positions"]:
        raise ValueError("Empty trajectory")
    for row in data["positions"]:
        if not isinstance(row, list) or len(row) != width or not all(
            type(x) in (int, float) and math.isfinite(x) and abs(x) <= 3.40282347e38 for x in row
        ):
            raise ValueError("Invalid trajectory frame")
    return data


def load(path):
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate field")
        return dict(pairs)

    return validate(json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique))


def check_positions(data, config, current, tolerance):
    joint = data["joint"]
    indices = range(data["joint_count"]) if joint == -1 else [joint]
    for col, j in enumerate(indices):
        lo, hi = config.joint_min_position_deg[j], config.joint_max_position_deg[j]
        if not math.isfinite(lo) or not math.isfinite(hi) or any(
            not lo <= row[col] <= hi for row in data["positions"]
        ):
            raise ValueError(f"Trajectory exceeds J{j} limits")
        if not abs(current[j] - data["positions"][0][col]) <= tolerance:
            raise ValueError(f"J{j} is not at the recorded start. Check posture before replay.")


async def run(args, data):
    from bc_revo3_sdk import main_mod as sdk
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from servo_example import teaching_mode_blocks_motion

    manager = sdk.Manager()
    try:
        hand = await manager.connect_auto(port=args.port, slave_id=args.slave_id)
        try:
            info, layout = hand.device_info, hand.joint_layout
            if not info or not layout or not info.product_code:
                raise ValueError("Missing device identity")
            identity = dict(product_code=info.product_code, hand_side=enum_name(info.hand_side),
                            layout_id=layout.layout_id, joint_count=layout.joint_count)
            if data and any(data[k] != v for k, v in identity.items()):
                raise ValueError("Device, hand side or layout mismatch")
            if not data:
                joint = args.joint
                if joint is not None and not 0 <= joint < layout.joint_count:
                    raise ValueError("Joint outside layout")
                period = math.floor(1000 / args.frequency + 0.5)
                duration = math.floor(1000 * args.duration + 0.5)
                if not 1 <= period <= duration <= 2147483647:
                    raise ValueError("Use a positive period in ms no longer than duration")
                data = dict(identity, schema=SCHEMA, joint=-1 if joint is None else joint,
                            unit="deg", period_ms=period, positions=[[0] * (1 if joint is not None else layout.joint_count)])
                validate(data)
                print(f"Recording at {period} ms. Guide the hand manually.", flush=True)
                if joint is None:
                    rows = await hand.motion.teach_hand(duration / 1000, dt=period / 1000)
                else:
                    rows = [[x] for x in await hand.motion.teach_joint(joint, duration / 1000, dt=period / 1000)]
                data["positions"] = rows
                validate(data)
                with args.file.open("x", encoding="utf-8") as stream:
                    json.dump(data, stream, allow_nan=False)
                print(f"Saved {len(rows)} frames")
                return
            for _ in range(args.repeat):
                config = await hand.config.snapshot()
                health = await hand.health.snapshot()
                if (config.software_stop_enabled or teaching_mode_blocks_motion(config) or health.error_code
                        or health.system_state or health.faulted_motor_count
                        or health.safety_state in (sdk.SafetyState.Faulted, sdk.SafetyState.RecoveryRequired)):
                    raise RuntimeError("Check health, teaching mode and software stop before replay")
                check_positions(data, config, (await hand.state.snapshot()).positions_deg, args.start_tolerance_deg)
                kw = dict(dt=data["period_ms"] / 1000, kp=args.kp, kd=args.kd)
                if data["joint"] == -1:
                    await hand.motion.replay_hand(data["positions"], **kw)
                else:
                    await hand.motion.replay_joint(data["joint"], [r[0] for r in data["positions"]], **kw)
        finally:
            await hand.close()
    finally:
        await manager.close()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--slave-id", type=lambda x: int(x, 0))
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("record", "replay", "validate"):
        sub = actions.add_parser(name, allow_abbrev=False)
        sub.add_argument("file", type=Path)
        if name != "validate":
            sub.add_argument("--run", action="store_true", required=True,
                             help="Confirm workspace, motion and independent stop path")
        if name == "record":
            sub.add_argument("--joint", type=int)
            sub.add_argument("--duration", type=float, default=5)
            sub.add_argument("--frequency", type=float, default=100, help="Hz, rounded to a whole ms period")
        if name == "replay":
            sub.add_argument("--repeat", type=int, default=1)
            sub.add_argument("--kp", type=float, default=1)
            sub.add_argument("--kd", type=float, default=.1)
            sub.add_argument("--start-tolerance-deg", type=float, default=2)
    args = parser.parse_args()
    if args.slave_id is not None and not 1 <= args.slave_id <= 255:
        parser.error("Invalid slave ID")
    if args.action == "record":
        if args.file.exists() or not all(math.isfinite(v) and v > 0 for v in (args.duration, args.frequency)):
            parser.error("Use a new file and positive finite duration and frequency")
        data = None
    else:
        data = load(args.file)
        if args.action == "validate":
            print(f"Validated {len(data['positions'])} frames offline")
            return
        if args.repeat < 1 or not all(math.isfinite(v) and v >= 0 for v in (args.kp, args.kd, args.start_tolerance_deg)):
            parser.error("Use positive repeat and finite nonnegative gains and tolerance")
    asyncio.run(run(args, data))


if __name__ == "__main__":
    main()
