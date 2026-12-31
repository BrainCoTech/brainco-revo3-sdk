"""Inspect Touch configuration and read normalized snapshots."""

import argparse
import asyncio
import sys
from pathlib import Path

from bc_revo3_sdk import main_mod as sdk

if __package__ and "." in __package__:
    from ..utils import enum_name, int_to_baudrate, validate_count_interval
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from utils import enum_name, int_to_baudrate, validate_count_interval

if __package__:
    from .touch_common import supports_read_mode, supports_value_mode
else:
    from touch_common import supports_read_mode, supports_value_mode


PRODUCTS = ("UF1", "UF2", "UF3", "UT1", "UT2", "UV1", "UV2", "UV3", "UV4")


def layout_name(value: str) -> str:
    return "auto" if value.lower() == "auto" else value.upper()


def build_manual_modules(product_code, point_counts):
    if product_code == "auto":
        if point_counts is not None:
            raise ValueError("--point-counts requires a product code in --layout")
        return None
    if product_code not in PRODUCTS:
        raise ValueError("Unknown product code")
    counts = list(point_counts or [])
    expected = 0 if product_code == "UF1" else 11 if product_code in ("UT1", "UT2") else 6
    if len(counts) != expected or any(n < 1 or n > 200 for n in counts):
        raise ValueError(f"{product_code} requires {expected} verified counts from 1 to 200")
    modules = []
    if product_code in ("UT1", "UT2"):
        for i in range(5):
            modules.append(sdk.TouchModuleConfig(sdk.TouchRegion.Fingertip, i, counts[2*i]))
            modules.append(sdk.TouchModuleConfig(sdk.TouchRegion.FingerPad, i, counts[2*i+1]))
    else:
        if product_code in ("UF1", "UF2", "UF3"):
            for i in range(5):
                modules.append(sdk.TouchModuleConfig(sdk.TouchRegion.Fingertip, i, 48 if product_code == "UF3" else 0))
        if product_code != "UF1":
            modules.extend(sdk.TouchModuleConfig(sdk.TouchRegion.FingerPad, i, counts[i]) for i in range(5))
    if product_code != "UF1":
        modules.append(sdk.TouchModuleConfig(sdk.TouchRegion.Palm, 0, counts[-1]))
    return modules


def describe_module(module, units):
    if module.region == sdk.TouchRegion.Palm:
        name = "Palm"
    else:
        fingers = ("Thumb", "Index", "Middle", "Ring", "Pinky")
        index = module.region_index
        finger = fingers[index] if index < len(fingers) else f"Finger{index}"
        name = finger + ("Tip" if module.region == sdk.TouchRegion.Fingertip else "Pad")
    state = enum_name(module.sample_state)
    fields = [f"Module {module.module_id} {name} state={state}"]
    if module.diagnostics is not None:
        fields.append(f"status={module.diagnostics.module_status_raw} fault={module.diagnostics.sensor_fault_code_raw}")
    if module.sample_state != sdk.TouchSampleState.Valid:
        return " ".join(fields)

    if module.force3d is not None:
        f = module.force3d
        fields.append(f"Fx={f.x:g} Fy={f.y:g} Fz={f.z:g} mN")
    if module.torque2d is not None:
        torque = module.torque2d
        fields.append(f"Mx={torque.x:g} My={torque.y:g} Nm")
    if module.resultant_force_mn is not None:
        fields.append(f"Fn={module.resultant_force_mn:g} mN")
    if module.regional_forces_mn is not None:
        fields.append("regional_forces(mN)= " + " ".join(map(str, module.regional_forces_mn)))
    pts = module.points
    if pts:
        unit = units.get(module.module_id, "raw")
        fields.append(
            f"points={len(pts)} ({unit}) min={min(pts)} max={max(pts)} "
            f"sum={sum(pts)} non-zero={sum(p != 0 for p in pts)}"
        )
    return " ".join(fields)


async def run(args: argparse.Namespace) -> None:
    manager = sdk.Manager()
    hand = None
    baudrate = int_to_baudrate(args.baudrate, sdk.Rs485Baudrate)

    try:
        model = None
        if args.model == "ultra-vision-touch" or args.layout.startswith("UV"):
            model = sdk.Revo3Model.UltraVisionTouch
        elif args.layout in ("UF1", "UF2", "UF3", "UT1", "UT2"):
            model = sdk.Revo3Model.UltraTouch
        hand = await manager.connect_auto(
            port=args.port,
            slave_id=args.slave_id,
            modbus_baudrate=baudrate,
            model=model,
        )

        modules = build_manual_modules(args.layout, args.point_counts)
        if modules is not None:
            await hand.touch.set_layout(args.layout, modules)
            print(f"Applied manual touch layout override: {args.layout}")

        layout = hand.touch.layout
        if layout is None or not layout.modules:
            raise RuntimeError("This hand does not provide the Touch snapshot capability")

        print(f"Product: {getattr(hand.device_info, 'product_code', None) or 'unknown'}")
        print(f"Modules: {len(layout.modules)}")
        for region in layout.regions:
            reg_name = enum_name(region.region)
            print(
                f"  {reg_name}: {len(region.module_ids)} modules, "
                f"module_ids={region.module_ids}"
            )
        for module in layout.modules:
            signals = ", ".join(enum_name(signal) for signal in module.signals)
            reg_name = enum_name(module.region)
            print(
                f"  module {module.module_id:02d}: {reg_name:<10}[{module.region_index}], "
                f"points={module.point_count:3d}, signals=[{signals}]"
            )
        print(f"Enabled mask: 0x{await hand.touch.enabled_mask():04x}")

        if args.modules and set(args.modules) - {m.module_id for m in layout.modules}:
            raise ValueError("Requested module is absent from this layout")
        if args.modules and len(args.modules) == 1:
            module = await hand.touch.module_snapshot(args.modules[0])
            print(
                f"Single-module check: module={module.module_id}, "
                f"state={module.sample_state}"
            )

        array_modules = [
            module
            for module in layout.modules
            if supports_value_mode(module)
        ]
        array_units = {}
        if supports_read_mode(array_modules):
            print("Read mode:", enum_name(await hand.touch.read_mode()))
        array_modes = {}
        for module in array_modules:
            mode = await hand.touch.value_mode(module.module_id)
            mode_value = int(mode)
            array_modes[module.module_id] = mode_value
            array_units[module.module_id] = "mN" if mode_value == 2 else "ADC"
        if array_modes:
            print(
                f"Array output modes by module: {array_modes} "
                "(0=ADC, 2=force in mN)"
            )

        print(f"\n=== Start Touch Telemetry Loop ({args.count} Cycles) ===")
        for cycle in range(args.count):
            frame = await hand.touch.snapshot(module_indices=args.modules)
            print(f"Frame {frame.sequence}: modules={len(frame.modules)}")
            for module in frame.modules:
                print(describe_module(module, array_units))

            if cycle + 1 < args.count:
                await asyncio.sleep(args.interval)

    finally:
        if hand is not None:
            await hand.close()
        await manager.close()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port")
    parser.add_argument("--slave-id", type=lambda value: int(value, 0))
    parser.add_argument("--baudrate", type=int, choices=(1000000, 2000000, 3000000, 5000000), default=5000000, help="Modbus baudrate (default: 5000000)")
    parser.add_argument("--count", type=int, default=30, help="Number of snapshots to read")
    parser.add_argument("--interval", type=float, default=0.1, help="Delay between snapshots in seconds")
    parser.add_argument(
        "--modules",
        type=lambda value: [int(item, 0) for item in value.split(",")],
        help="Comma-separated public touch module IDs to read; omit for all modules",
    )
    parser.add_argument(
        "--model",
        choices=("auto", "ultra-vision-touch"),
        default="auto",
        help="Model override for devices whose serial number cannot identify the product",
    )
    parser.add_argument(
        "--layout",
        type=layout_name,
        choices=("auto", *PRODUCTS),
        default="auto",
    )
    parser.add_argument(
        "--point-counts",
        type=lambda value: [int(item, 0) for item in value.split(",")],
        help="Verified counts: UT1/UT2 use tip,pad for thumb through little finger, then palm (11); UF2/UF3/UV1-UV4 use pads then palm (6); UF1 needs none",
    )
    args = parser.parse_args()
    if args.model == "ultra-vision-touch" and args.layout.startswith(("UF", "UT")):
        parser.error("--model ultra-vision-touch conflicts with the selected product code")
    try:
        build_manual_modules(args.layout, args.point_counts)
    except ValueError as error:
        parser.error(str(error))
    validate_count_interval(parser, args.count, args.interval)
    if args.modules is not None:
        if not args.modules:
            parser.error("--modules must contain at least one module ID")
        if len(args.modules) != len(set(args.modules)):
            parser.error("--modules must not contain duplicate module IDs")
        if any(module < 0 or module > 10 for module in args.modules):
            parser.error("--modules entries must be in range 0..10")
    return args


if __name__ == "__main__":
    asyncio.run(run(parse_args()))
