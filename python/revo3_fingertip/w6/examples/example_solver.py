"""Visualize live frames processed by a separate solver. Install the viz extra first."""

from pathlib import Path
from tempfile import TemporaryDirectory

from bcvts_gel2 import ExampleView, Sensor

from sensor_selection import select_sensor


def main() -> None:
    serial = select_sensor(Sensor, __doc__)
    sensor = Sensor.create(cam_id=serial, disable_infer=True)
    try:
        with TemporaryDirectory() as directory:
            sensor.exportRuntimeConfig(save_dir=directory)
            runtime_path = Path(directory) / f"runtime_{serial}"
            solver = Sensor.createSolver(runtime_path)
            try:
                reference = sensor.selectSensorInfo(Sensor.OutputType.Rectify)
                solver.calibrateSensor(rectify_image=reference)
                view = ExampleView(solver, title="Revo 3 Fingertip Sensor")
                view2d = view.create2d(
                    Sensor.OutputType.Rectify,
                    Sensor.OutputType.Difference,
                    Sensor.OutputType.Depth,
                    Sensor.OutputType.Marker2D,
                )
                force_plot = view.createPlot("Force", ["Fx", "Fy", "Fz"], y_label="force")
                torque_plot = view.createPlot("Torque", ["Tx", "Ty", "Tz"], y_label="torque")

                def update() -> None:
                    rectify = sensor.selectSensorInfo(
                        Sensor.OutputType.Rectify,
                    )
                    rectify, difference, depth, force, force_resultant = solver.selectSensorInfo(
                        Sensor.OutputType.Rectify,
                        Sensor.OutputType.Difference,
                        Sensor.OutputType.Depth,
                        Sensor.OutputType.Force,
                        Sensor.OutputType.ForceResultant,
                        rectify_image=rectify,
                    )

                    marker_move = solver.drawMarkerMove(rectify)
                    view2d.setData(Sensor.OutputType.Rectify, rectify)
                    view2d.setData(Sensor.OutputType.Difference, difference)
                    view2d.setData(Sensor.OutputType.Depth, depth)
                    view2d.setData(Sensor.OutputType.Marker2D, marker_move)
                    view.setDepth(depth)
                    if force_resultant is not None and len(force_resultant) == 6:
                        force_plot.setData(force_resultant[:3])
                        torque_plot.setData(force_resultant[3:])
                        if force is not None and len(force) > 0:
                            view.setForceFlow(force, force_resultant)

                view.setCallback(update)

                view.show()
            finally:
                solver.release()
    finally:
        sensor.release()


if __name__ == "__main__":
    main()
