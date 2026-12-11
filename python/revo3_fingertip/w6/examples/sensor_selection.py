"""Select the connected fingertip sensor for an example."""
import argparse


def select_sensor(sensor_class, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--serial", help="serial number of the connected sensor")
    args = parser.parse_args()
    devices = sensor_class.scanSerialNumber()
    if not devices:
        parser.error("No sensor detected. Check the connection and device access permissions.")
    if args.serial:
        if args.serial not in devices:
            parser.error("The selected sensor was not detected.")
        return args.serial
    if len(devices) != 1:
        parser.error("More than one sensor detected. Use --serial: " + ", ".join(map(str, devices)))
    return next(iter(devices))
