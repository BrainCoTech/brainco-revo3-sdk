"""Display frames and report the capture rate."""

import time

import cv2

from bcvts_gel2 import Sensor

from sensor_selection import select_sensor


REPORT_INTERVAL_SEC = 2.0


def main() -> None:
    serial = select_sensor(Sensor, __doc__)
    sensor = Sensor.create(cam_id=serial, disable_infer=True)
    report_started_at = time.monotonic()
    frame_count = 0

    try:
        while True:
            raw, rectify, timestamp = sensor.selectSensorInfo(
                Sensor.OutputType.Raw,
                Sensor.OutputType.Rectify,
                Sensor.OutputType.TimeStamp,
            )
            frame_count += 1
            cv2.imshow("Rectify", rectify)
            if (cv2.waitKey(1) & 0xFF) in (27, ord("q")):
                break

            now = time.monotonic()
            report_elapsed = now - report_started_at
            if report_elapsed >= REPORT_INTERVAL_SEC:
                fps = frame_count / report_elapsed
                print(
                    f"raw={raw.shape}, rectify={rectify.shape}, "
                    f"dtype={rectify.dtype}, fps={fps:.1f}, timestamp={timestamp:.3f}"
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
