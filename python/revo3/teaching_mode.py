"""Compatibility CLI. Use teach_replay record/replay for new recordings."""

import argparse
import sys
from pathlib import Path

if __package__:
    from . import teach_replay
else:
    import teach_replay


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--port")
    parser.add_argument("--slave-id")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("read", "load"):
        sub = actions.add_parser(name, allow_abbrev=False)
        sub.add_argument("file", type=Path)
        sub.add_argument("--run", required=True, action="store_true",
                         help="Confirm workspace, motion and independent stop path")
        if name == "read":
            sub.add_argument("--duration", default="5")
            sub.add_argument("--frequency", default="100")
        else:
            sub.add_argument("--kp", default="1")
            sub.add_argument("--kd", default="0.1")
    args = parser.parse_args()
    forwarded = ["teach_replay.py"]
    if args.port is not None:
        forwarded.extend(["--port", args.port])
    if args.slave_id is not None:
        forwarded.extend(["--slave-id", args.slave_id])
    if args.action == "read":
        forwarded.extend(["record", str(args.file), "--duration", args.duration, "--frequency", args.frequency])
    else:
        try:
            teach_replay.load(args.file)
        except (OSError, ValueError, TypeError, OverflowError) as error:
            parser.error(f"{error}. Legacy files without device metadata are for offline analysis only. "
                         "Record a new trajectory using teach_replay.")
        forwarded.extend(["replay", str(args.file), "--kp", args.kp, "--kd", args.kd])
    original = sys.argv
    try:
        sys.argv = forwarded + ["--run"]
        teach_replay.main()
    finally:
        sys.argv = original


if __name__ == "__main__":
    main()
