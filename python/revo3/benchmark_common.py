"""Time Servo writes, state reads and optional touch snapshots."""

from array import array
from collections import Counter
from contextlib import contextmanager
import argparse
import asyncio
import csv
from functools import partial
import json
import math
import sys
from pathlib import Path
import time

from bc_revo3_sdk import main_mod as sdk

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from utils import enum_name
from servo_example import checked_positions


class Recording:
    """Keep raw clock readings and one feedback vector per completed cycle."""

    def __init__(self, samples, read_state):
        self.stride = 4 + (21 if read_state else 0)
        self.data = array("d", [0]) * (samples * self.stride)
        self.count = 0
        self.joints = 0
        self.target = None
        self.start = 0.0
        self.stream = None

    def prepare(self, joints, target):
        self.joints = joints
        self.target = target
        header = ["timestamp_s", "write_ms", "read_ms", "touch_ms", "total_ms"]
        for i in range(joints):
            header.extend((f"target_{i}_deg", f"feedback_{i}_deg"))
        csv.writer(self.stream).writerow(header)
        self.stream.flush()

    def capture(self, before, written, read, end, positions):
        offset = self.count * self.stride
        data = self.data
        data[offset] = before
        data[offset + 1] = written
        data[offset + 2] = read
        data[offset + 3] = end
        if positions is not None:
            for i in range(self.joints):
                data[offset + 4 + i] = positions[i]
        self.count += 1

    def export(self, stream):
        writer = csv.writer(stream)
        for offset in range(0, self.count * self.stride, self.stride):
            before, written, read, end = self.data[offset:offset + 4]
            timestamp = read if self.stride > 4 else end
            row = [timestamp - self.start, (written - before) * 1000, (read - written) * 1000,
                   (end - read) * 1000, (end - before) * 1000]
            for i in range(self.joints):
                row.extend((self.target[i] if self.target is not None else None,
                            self.data[offset + 4 + i] if self.stride > 4 else None))
            writer.writerow(row)


@contextmanager
def recording_session(args, control):
    if not args.csv:
        yield None
        return
    read_state = not (args.write_only if control else args.touch_only)
    recording = Recording(args.samples, read_state)
    with open(args.csv, "x", newline="", encoding="utf-8") as stream:
        recording.stream = stream
        try:
            yield recording
        finally:
            recording.export(stream)


def parse_touch_modules(value):
    fields = value.split(",")
    if any(not field.isascii() or not field.isdecimal() for field in fields):
        raise argparse.ArgumentTypeError("Expected comma-separated decimal module IDs")
    ids = [int(field) for field in fields]
    if max(ids) > 255 or len(set(ids)) != len(ids):
        raise argparse.ArgumentTypeError("Use distinct module IDs in 0..255")
    return ids


async def benchmark(hand, args, *, control=True, recording=None, times=None):
    read_state = not (args.write_only if control else args.touch_only)
    layout = hand.joint_layout
    if not layout or layout.joint_count not in (13, 16, 21):
        raise RuntimeError("Unsupported joint layout")
    modules = {}
    selection = getattr(args, "touch_modules", None)
    mit = control and getattr(args, "control", "position") == "mit"
    if args.touch:
        touch = hand.touch
        if not touch.layout:
            raise RuntimeError("Touch data unavailable")
        available = {m.module_id for m in touch.layout.modules}
        if selection and not set(selection) <= available:
            raise ValueError("Selected module is outside the detected layout")
        modules = {key: Counter() for key in (selection or sorted(available))}
        snapshot = partial(touch.snapshot, module_indices=selection) if selection else touch.snapshot
        if not (await snapshot()).modules:
            raise RuntimeError("Touch data unavailable")
    target = None
    if not control:
        if read_state:
            await hand.state.snapshot()
    else:
        target = await checked_positions(hand, initial_tolerance_deg=0.1 if mit else 0.0)
    if mit:
        if await hand.motion.get_control_mode() != sdk.HandControlMode.Mit:
            raise RuntimeError("MIT benchmark requires MIT mode")
        zeros = [0.0] * layout.joint_count
    if recording is not None:
        recording.prepare(layout.joint_count, target)
    if times is None:
        times = array("d", [0]) * args.samples
    n = 0
    period = 1 / args.rate if args.rate else None
    slot = overruns = 0
    writes = reads = touch_reads = misses = errors = 0
    write_time = read_time = touch_time = 0.0
    state = hand.state
    servo = hand.motion.open_servo(command_timeout_ms=args.command_timeout_ms) if control else None
    try:
        start = time.perf_counter()
        if recording is not None:
            recording.start = start
        for _ in range(args.samples):
            before = time.perf_counter()
            try:
                written = before
                if control:
                    if mit:
                        await servo.send_mit(target, zeros, zeros, zeros, zeros)
                    else:
                        await servo.send_position(target)
                    written = time.perf_counter()
                    writes += 1
                read = written
                if read_state:
                    frame = await state.snapshot()
                    read = time.perf_counter()
                    reads += 1
                    positions = frame.positions_deg
                    if len(positions) != layout.joint_count:
                        raise ValueError("Unexpected position count")
                if args.touch:
                    samples = (await snapshot()).modules
                    if not samples:
                        raise RuntimeError("Empty touch frame")
                    touch_reads += 1
                end = time.perf_counter()
            except Exception as error:
                print(error, file=sys.stderr)
                errors += 1
                if control or errors >= 3:
                    break
                if period is not None:
                    slot = max(slot + 1, math.floor((time.perf_counter() - start) * args.rate))
                    await asyncio.sleep(max(0, start + slot / args.rate - time.perf_counter()))
                continue
            if not args.touch:
                end = read
            times[n] = (end - before) * 1000
            n += 1
            write_time += written - before
            read_time += read - written
            if args.touch:
                touch_time += end - read
                states = {m.module_id: enum_name(m.sample_state) for m in samples}
                if not selection:
                    for key in states:
                        modules.setdefault(key, Counter())
                for key, counts in modules.items():
                    counts[states.get(key, "Missing")] += 1
            if recording is not None:
                recording.capture(before, written, read, end, positions if read_state else None)
            if period is not None:
                slot += 1
                deadline = start + slot / args.rate
                overruns += end - before > period
                if end > deadline:
                    misses += 1
                    # Drop elapsed slots instead of replaying overdue commands.
                    slot = math.floor((end - start) * args.rate)
                else:
                    await asyncio.sleep(max(0, deadline - time.perf_counter()))
        elapsed = time.perf_counter() - start
    finally:
        if servo is not None:
            servo.close()

    times = sorted(times[:n])
    result = dict(sdk=sdk.get_sdk_version(), firmware=hand.firmware_info.controller_firmware_version,
                  protocol=args.protocol, joints=layout.joint_count, requested=args.samples, successful=n,
                  errors=errors, elapsed_s=elapsed, cycles_per_s=n / elapsed, deadline_misses=misses,
                  command_timeout_ms=args.command_timeout_ms, io_overruns=overruns,
                  touch_modules={str(k): dict(v) for k, v in modules.items()},
                  writes=writes, reads=reads, touch_reads=touch_reads, rate_hz=args.rate, touch=args.touch)
    if control:
        result["control"] = "mit" if mit else "position"
    if selection:
        result["touch_module_ids"] = selection
    if not control:
        result["calls_per_s"] = result["cycles_per_s"]
        del result["command_timeout_ms"]
    if n:
        result.update(mean_ms=sum(times) / n, p95_ms=times[math.ceil(n * .95) - 1],
                      p99_ms=times[math.ceil(n * .99) - 1], mean_write_ms=1000 * write_time / n,
                      mean_read_ms=1000 * read_time / n, mean_touch_ms=1000 * touch_time / n)
    return result


async def main(args, control):
    times = array("d", [0]) * args.samples
    with recording_session(args, control) as recording:
        manager = sdk.Manager()
        try:
            protocol = sdk.ProtocolType.Modbus if args.protocol == "rs485" else sdk.ProtocolType.CanFd
            hand = await manager.connect_auto(port=args.port, protocol=protocol, slave_id=args.slave_id)
            try:
                result = await benchmark(hand, args, control=control, recording=recording, times=times)
            finally:
                await hand.close()
        finally:
            await manager.close()
    print(json.dumps(result, indent=2))
    return int(bool(result["errors"]))


def cli(control):
    parser = argparse.ArgumentParser(allow_abbrev=False, description=(
        "Hold the starting posture and measure Servo I/O." if control else
        "Time read-only state and touch snapshots."))
    parser.add_argument("--protocol", required=True, choices=["rs485", "canfd"])
    parser.add_argument("--port", required=True)
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--samples", type=int, default=100 if control else 500)
    parser.add_argument("--rate", type=float, default=50 if control else 0, help="Target Hz, 0 for unpaced I/O")
    parser.add_argument("--csv", help="Buffer samples in memory and export to a new file after disconnect")
    parser.add_argument("--touch-modules", type=parse_touch_modules,
                        help="Read only these comma-separated module IDs, e.g. 1,3,5,7,9")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--touch", action="store_true", help="Read touch after state")
    if control:
        parser.add_argument("--control", choices=("position", "mit"), default="position",
                            help="Position hold or zero-gain MIT at the initial posture")
        mode.add_argument("--write-only", action="store_true", help="Skip state reads after preflight")
        parser.add_argument("--command-timeout-ms", type=int, default=100)
        parser.add_argument("--run", action="store_true", required=True,
                            help="Send real hold commands after checking the workspace and stop path")
    else:
        mode.add_argument("--touch-only", action="store_true", help="Read touch instead of state")
        parser.set_defaults(command_timeout_ms=None)
    options = parser.parse_args()
    if control and options.write_only and options.touch_modules:
        parser.error("--touch-modules conflicts with --write-only")
    if options.touch_modules or (not control and options.touch_only):
        options.touch = True
    if options.slave_id is not None and not 1 <= options.slave_id <= 255:
        parser.error("Invalid slave ID")
    if not 1 <= options.samples <= 2147483647 or not math.isfinite(options.rate) or options.rate < 0:
        parser.error("Use positive samples and a non-negative finite rate")
    if control:
        if not 1 <= options.command_timeout_ms <= 2147483647:
            parser.error("Invalid command timeout")
        if options.rate and 1000 / options.rate >= options.command_timeout_ms:
            parser.error("The target period must be shorter than the command timeout")
    return asyncio.run(main(options, control))
