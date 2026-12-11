"""Display raw and warped frames from a Revo 3 W5 fingertip sensor."""

from __future__ import annotations

import time

import cv2

from sensor_selection import build_parser, select_w5_device

REPORT_INTERVAL_SEC = 2.0


def main() -> None:
    parser = build_parser(__doc__ or "Read images from a W5 fingertip sensor.")
    args = parser.parse_args()
    sdk, config = select_w5_device(parser, args)

    sensor = sdk.VTSensor(config=config)
    report_started_at = time.monotonic()
    frame_count = 0

    try:
        while True:
            data = sensor.collect_sensor_data(
                sdk.VTSDataType.RAW_IMG,
                sdk.VTSDataType.WARPED_IMG,
                sdk.VTSDataType.TIME_STAMP,
            )
            raw = data[sdk.VTSDataType.RAW_IMG]
            warped = data[sdk.VTSDataType.WARPED_IMG]
            timestamp = data[sdk.VTSDataType.TIME_STAMP]
            frame_count += 1

            cv2.imshow("W5 Raw", raw)
            cv2.imshow("W5 Warped", warped)
            if (cv2.waitKey(1) & 0xFF) in (27, ord("q")):
                break

            now = time.monotonic()
            elapsed = now - report_started_at
            if elapsed >= REPORT_INTERVAL_SEC:
                fps = frame_count / elapsed
                print(
                    f"sn={config.SN}, raw={raw.shape}, warped={warped.shape}, "
                    f"fps={fps:.1f}, timestamp={timestamp}"
                )
                report_started_at = now
                frame_count = 0
    except KeyboardInterrupt:
        pass
    finally:
        sensor.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
