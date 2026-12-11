"""Calibrate with no load and preview warped, difference, and depth maps on a W5 fingertip."""

from __future__ import annotations

import cv2
import numpy as np

from sensor_selection import build_parser, select_w5_device


def _depth_preview(depth_map: np.ndarray) -> np.ndarray:
    if depth_map.size == 0:
        return depth_map
    normalized = cv2.normalize(depth_map, None, 0, 255, cv2.NORM_MINMAX)
    return normalized.astype(np.uint8)


def main() -> None:
    parser = build_parser(__doc__ or "Preview W5 3D depth reconstruction.")
    args = parser.parse_args()
    sdk, config = select_w5_device(parser, args)

    sensor = sdk.VTSensor(config=config)
    try:
        print("Keep the sensor surface unloaded during calibration...")
        sensor.calibrate()
        print("Calibration complete. Press Esc or q in the preview window to exit.")

        while True:
            data = sensor.collect_sensor_data(
                sdk.VTSDataType.WARPED_IMG,
                sdk.VTSDataType.DIFF_IMG,
                sdk.VTSDataType.DEPTH_MAP,
            )
            warped = data[sdk.VTSDataType.WARPED_IMG]
            diff = data[sdk.VTSDataType.DIFF_IMG]
            depth = data[sdk.VTSDataType.DEPTH_MAP]

            cv2.imshow("W5 Warped", warped)
            cv2.imshow("W5 Diff", diff)
            cv2.imshow("W5 Depth", _depth_preview(depth))
            if (cv2.waitKey(1) & 0xFF) in (27, ord("q")):
                break
    except KeyboardInterrupt:
        pass
    finally:
        sensor.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
