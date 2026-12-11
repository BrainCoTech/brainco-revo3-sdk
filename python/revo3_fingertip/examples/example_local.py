"""Visualize live fingertip sensor output. Install the viz extra first."""

from bcvts_gel2 import ExampleView, Sensor

from sensor_selection import select_sensor


def main() -> None:
    serial = select_sensor(Sensor, __doc__)
    sensor = Sensor.create(cam_id=serial)
    try:
        sensor.calibrateSensor()
        view = ExampleView(sensor, title="Revo 3 Fingertip Sensor")
        view2d = view.create2d(
            Sensor.OutputType.Rectify,
            Sensor.OutputType.Difference,
            Sensor.OutputType.Depth,
            Sensor.OutputType.Marker2D,
        )
        force_plot = view.createPlot("Force", ["Fx", "Fy", "Fz"], y_label="force")
        torque_plot = view.createPlot("Torque", ["Tx", "Ty", "Tz"], y_label="torque")

        def update() -> None:
            rectify, difference, depth, force, force6d = sensor.selectSensorInfo(
                Sensor.OutputType.Rectify,
                Sensor.OutputType.Difference,
                Sensor.OutputType.Depth,
                Sensor.OutputType.Force,
                Sensor.OutputType.ForceResultant,
            )
            marker_move = sensor.drawMarkerMove(rectify)
            view2d.setData(Sensor.OutputType.Rectify, rectify)
            view2d.setData(Sensor.OutputType.Difference, difference)
            view2d.setData(Sensor.OutputType.Depth, depth)
            view2d.setData(Sensor.OutputType.Marker2D, marker_move)
            view.setDepth(depth)
            if force6d is not None and len(force6d) == 6:
                force_plot.setData(force6d[:3])
                torque_plot.setData(force6d[3:])
                if force is not None and len(force) > 0:
                    view.setForceFlow(force, force6d)

        view.setCallback(update)

        view.show()
    finally:
        sensor.release()


if __name__ == "__main__":
    main()
