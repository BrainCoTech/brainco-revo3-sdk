"""Collect multi-channel W5 fingertip data without GUI windows."""

from __future__ import annotations

from sensor_selection import build_parser, select_w5_device


def main() -> None:
    parser = build_parser(__doc__ or "Collect W5 fingertip sensor data.")
    parser.add_argument("--force-model-path", help="optional path to <SN>.onnx.enc or .onnx")
    parser.add_argument("--samples", type=int, default=10, help="number of frames to sample (default: 10)")
    args = parser.parse_args()
    if args.samples <= 0:
        parser.error("--samples must be a positive integer.")

    sdk, config = select_w5_device(parser, args)
    sensor = sdk.VTSensor(config=config, force_model_path=args.force_model_path)

    channels = [
        sdk.VTSDataType.TIME_STAMP,
        sdk.VTSDataType.WARPED_IMG,
        sdk.VTSDataType.DEPTH_MAP,
        sdk.VTSDataType.MARKER_OFFSET_VECTOR,
    ]
    if args.force_model_path:
        channels.append(sdk.VTSDataType.FORCE6D_VECTOR)

    try:
        print("Keep the sensor surface unloaded during calibration...")
        sensor.calibrate()
        for index in range(args.samples):
            data = sensor.collect_sensor_data(*channels)
            depth = data[sdk.VTSDataType.DEPTH_MAP]
            offsets = data[sdk.VTSDataType.MARKER_OFFSET_VECTOR]
            timestamp = data[sdk.VTSDataType.TIME_STAMP]
            line = (
                f"[{index + 1}/{args.samples}] ts={timestamp}, "
                f"depth_shape={depth.shape}, max_depth={depth.max():.4f}, "
                f"marker_offset_shape={offsets.shape}"
            )
            if args.force_model_path:
                force6d = data[sdk.VTSDataType.FORCE6D_VECTOR]
                line += f", force6d={force6d}"
            print(line)
    finally:
        sensor.release()


if __name__ == "__main__":
    main()
