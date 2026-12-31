"""Analyze teach_replay JSON, benchmark CSV, or aligned time_s/target_deg/feedback_deg JSONL."""

import argparse
import csv
import json
import math
import re
import statistics
from pathlib import Path


def load(path):
    with path.open(encoding="utf-8-sig") as f:
        if path.suffix.lower() == ".csv":
            reader = csv.DictReader(f)
            groups = {}
            for name in reader.fieldnames or []:
                match = re.fullmatch(r"(target|feedback)_(\d+)_deg", name)
                if match:
                    groups.setdefault(match[1], {})[int(match[2])] = name
            rows = list(reader)
            times = [float(r["timestamp_s"]) for r in rows]
            axes = sorted(set().union(*groups.values()))
            streams = {}
            for key, fields in groups.items():
                if any(r[field] for r in rows for field in fields.values()):
                    streams[key] = [[float(r[fields[i]]) for i in axes] for r in rows]
            return times, axes, streams, True
        if path.suffix.lower() == ".jsonl":
            rows = [json.loads(line) for line in f if line.strip()]
            times = [r["time_s"] for r in rows]
            streams = {key: [r[key + "_deg"] for r in rows] for key in ("target", "feedback")}
            return times, list(range(len(rows[0]["target_deg"]))), streams, True
        data = json.load(f)
    positions = data["positions"]
    if data.get("schema") == "revo3.teach.v1":
        if data["unit"] != "deg":
            raise ValueError("Expected degrees")
        dt = data["period_ms"] / 1000
        axes = [data["joint"]] if data["joint"] >= 0 else list(range(data["joint_count"]))
    elif "period_seconds" in data:
        dt = data["period_seconds"]
        axes = list(range(len(positions[0])))
    else:
        raise ValueError("Expected a teaching recording")
    return [i * dt for i in range(len(positions))], axes, {"recorded": positions}, False


def analyze(times, axes, streams, measured):
    if not times or not axes or not streams or not all(math.isfinite(x) for x in times):
        raise ValueError("Expected nonempty samples with finite timestamps")
    intervals = [(b - a) * 1000 for a, b in zip(times, times[1:])]
    if any(dt <= 0 for dt in intervals):
        raise ValueError("Timestamps must increase")
    for rows in streams.values():
        if len(rows) != len(times) or any(len(row) != len(axes) or not all(map(math.isfinite, row)) for row in rows):
            raise ValueError("Expected one complete, finite position vector per sample")
    result = {"frames": len(times), "time_source": "measured" if measured else "nominal", "joints": {}}
    if intervals:
        result["period_ms"] = statistics.mean(intervals)
        if measured:
            result["period_std_ms"] = statistics.pstdev(intervals)
            result["rate_hz"] = 1000 / result["period_ms"]
    for col, joint in enumerate(axes):
        traces = {key: [row[col] for row in rows] for key, rows in streams.items()}
        metrics = {key + "_range_deg": [min(v), max(v)] for key, v in traces.items()}
        if "target" in traces and "feedback" in traces:
            target, feedback = traces["target"], traces["feedback"]
            errors = [b - a for a, b in zip(target, feedback)]
            metrics.update(rmse_deg=math.sqrt(statistics.mean(x*x for x in errors)),
                           max_abs_error_deg=max(map(abs, errors)),
                           mean_error_deg=statistics.mean(errors))
            # Overshoot is meaningful here only for a single observed step.
            if len(set(target)) == 2 and sum(a != b for a, b in zip(target, target[1:])) == 1:
                start = target.index(target[-1])
                direction = 1 if target[-1] > target[0] else -1
                metrics["overshoot_deg"] = max(0, max(direction * x for x in errors[start:]))
        result["joints"][f"J{joint}"] = metrics
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--plot", type=Path, help="Save position curves (requires matplotlib)")
    args = parser.parse_args()
    try:
        times, axes, streams, measured = load(args.file)
        summary = analyze(times, axes, streams, measured)
    except (KeyError, IndexError, TypeError, ValueError, OSError, OverflowError) as error:
        parser.error(f"Invalid trajectory: {error}")
    print(json.dumps(summary, indent=2, allow_nan=False))
    if args.plot:
        if args.plot.resolve() == args.file.resolve():
            parser.error("Plot path must differ from input")
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            parser.error("Install matplotlib to use --plot")
        columns = min(len(axes), 3)
        height = math.ceil(len(axes) / columns)
        fig, plots = plt.subplots(height, columns, figsize=(5 * columns, 3 * height), squeeze=False)
        for col, plot in enumerate(plots.flat):
            if col >= len(axes):
                plot.axis("off")
                continue
            for label, rows in streams.items():
                plot.plot(times, [r[col] for r in rows], label=label)
            plot.set(title=f"J{axes[col]}", ylabel="Position (deg)",
                     xlabel="Time (s)" if measured else "Nominal time (s)")
            plot.legend()
        fig.tight_layout()
        fig.savefig(args.plot)


if __name__ == "__main__":
    main()
