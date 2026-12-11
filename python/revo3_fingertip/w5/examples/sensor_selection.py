"""Shared sensor discovery and lazy SDK loading for Revo 3 W5 fingertip examples."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

_PYTHON_ROOT = Path(__file__).resolve().parents[3]
if str(_PYTHON_ROOT) not in sys.path:
    sys.path.insert(0, str(_PYTHON_ROOT))

from revo3_fingertip import load_fingertip_sdk


def build_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--sn", help="serial number of the connected W5 fingertip sensor")
    return parser


def select_w5_device(parser: argparse.ArgumentParser, args: argparse.Namespace):
    """Lazily load the W5 SDK and return (sdk_module, VTSDeviceConfig)."""
    sdk = load_fingertip_sdk("w5")
    sdk.set_log_level("WARNING")
    finder = sdk.VTSDeviceFinder()
    serials = finder.get_sns()
    if not serials:
        parser.error("No W5 fingertip sensor detected. Check the USB connection and camera permissions.")
    if args.sn:
        config = finder.get_device_by_sn(args.sn)
        if config is None:
            parser.error(f"Sensor '{args.sn}' was not detected. Available: {', '.join(serials)}")
        return sdk, config
    if len(serials) != 1:
        parser.error("Multiple sensors detected. Specify one with --sn: " + ", ".join(serials))
    config = finder.get_device_by_sn(serials[0])
    if config is None:
        parser.error(f"Could not resolve device configuration for '{serials[0]}'.")
    return sdk, config
