"""Calibrate a solver and save a difference image."""

import tempfile
from pathlib import Path

import cv2

from bcvts_gel2 import Sensor

from sensor_selection import select_sensor


def main() -> None:
    serial_number = select_sensor(Sensor, __doc__)
    sensor = Sensor.create(cam_id=serial_number, overrides={"dev.disable_infer": True})
    try:
        with tempfile.TemporaryDirectory() as temp_dir:
            sensor.exportRuntimeConfig(save_dir=temp_dir)
            runtime_path = Path(temp_dir) / f"runtime_{serial_number}"

            solver = Sensor.createSolver(
                runtime_path,
                overrides={"dev.disable_infer": True},
            )
            try:
                reference = sensor.selectSensorInfo(Sensor.OutputType.Rectify)
                solver.calibrateSensor(rectify_image=reference)
                input("Calibration complete. Apply a light contact, then press Enter to capture: ")
                rectify = sensor.selectSensorInfo(Sensor.OutputType.Rectify)
                diff = solver.selectSensorInfo(
                    Sensor.OutputType.Difference,
                    rectify_image=rectify,
                )
                if not cv2.imwrite("diff.png", diff):
                    raise OSError("Could not write diff.png")
                print("Saved diff.png")
            finally:
                solver.release()
    finally:
        sensor.release()


if __name__ == "__main__":
    main()
