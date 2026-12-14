# Revo 3 W6 Fingertip Vision-Tactile SDK 2.3.2

[English](README.md) | [简体中文](README.zh.md)

Use this SDK (`bcvts-gel2` 2.3.2) to capture, calibrate, and process images from the independent vision-tactile fingertips shipped with **Revo 3 UV2, UV4, and UV5** (`UVL2`/`UVR2`, `UVL4`/`UVR4`, `UVL5`/`UVR5`). Check the delivery list to confirm the installed module.

For hand control and main-link data, see the [Revo 3 hand Python examples and installation guide](../../README.md) in this repository. Those examples use the hand SDK.

## Download and install

Run the commands from `python/revo3_fingertip/` using the **64-bit CPython** interpreter in which you will install the SDK. The downloader selects a wheel for the operating system, CPU architecture, and Python version, then verifies its SHA-256. Linux requires glibc 2.31 or later.

| OS | CPU architecture | Python versions |
| --- | --- | --- |
| Windows | x64 | 3.9, 3.10, 3.12 |
| Linux | x64 | 3.9, 3.10, 3.12 |
| Linux | arm64 | 3.10 |

On Linux, use the shell wrapper. Set `PYTHON` to select a specific interpreter.

```sh
sh download_revo3_fingertip_sdk.sh --option w6
```

On Windows x64 with Python 3.10, run these commands in PowerShell.

```powershell
python download_revo3_fingertip_sdk.py --model UV2
python -m pip install ./wheels/bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl
```

For the full visualization examples, install the `viz` extra from the same wheel (or, with Python 3.10 or later, run `python -m pip install --find-links ./wheels "..[w6-viz]"` from `python/revo3_fingertip/`).

```powershell
python -m pip install "./wheels/bcvts_gel2-2.3.2-cp310-cp310-win_amd64.whl[viz]"
```

Use the wheel filename printed by the downloader in the install command. Use `--list` to list all wheels, `--wheel FILENAME` to download for a different machine, or `--all` with `--option w6` to download every W6 wheel. For an offline target, prepare the matching wheel and its dependencies in advance, including the `viz` dependencies if needed.

## Run the examples

Connect a fingertip sensor and check that your account has camera access. If several sensors are connected, use `--serial` with the fingertip sensor's serial number. Keep the contact surface unloaded during calibration.

| Example | What it does | Dependency |
| --- | --- | --- |
| `examples/example_local_basic.py` | Displays rectified images and prints the loop frame rate. Press Esc or lowercase q to exit. | Base wheel |
| `examples/example_local.py` | Displays live images, depth, marker displacement, and available force data. | `viz` |
| `examples/example_solver_basic.py` | Exports a temporary configuration and calibrates with no load. After lightly contacting the fingertip, press Enter to save a difference image as `diff.png` in the current directory. | Base wheel |
| `examples/example_solver.py` | Feeds captured frames to a separate Solver and displays its live output. | `viz` |

Run from `python/revo3_fingertip/w6/`:

```text
python examples/example_local_basic.py
python examples/example_local_basic.py --serial YOUR_SENSOR_SERIAL
```

The basic capture example reports the combined capture and display loop FPS. Force and torque depend on the device configuration and calibration data. The full examples continue displaying images when those outputs are absent. The Solver examples use an unloaded reference frame from the device whose configuration they export.

## Lazy import with `revo3-examples`

With Python 3.10 or later, install the `w6-viz` extra as described above, or use `python -m pip install --find-links ./wheels "..[w6]"` from `python/revo3_fingertip/` for the base wheel and loader.

```python
from revo3_examples.revo3_fingertip import load_fingertip_sdk

sdk = load_fingertip_sdk("UV2")  # also accepts "w6", "UVL4", "UVR5", "V0W6", etc.
print(sdk.Sensor.scanSerialNumber())
```

## Process saved images offline

While the device is connected, export the runtime configuration from the calibrated `sensor`.

```python
sensor.exportRuntimeConfig(save_dir="runtime")
```

Save an unloaded reference and a frame to process from the same fingertip as `reference.png` and `frame.png`. Replace `runtime_YOUR_SENSOR_SERIAL` with the exported name. The following example processes raw images and prints the depth array's shape and type. You can disconnect the sensor before running it.

```python
import cv2
from bcvts_gel2 import Sensor

reference = cv2.imread("reference.png")
frame = cv2.imread("frame.png")
if reference is None or frame is None:
    raise OSError("Could not read reference.png or frame.png")

solver = Sensor.createSolver("runtime/runtime_YOUR_SENSOR_SERIAL")
try:
    solver.calibrateSensor(raw_image=reference)
    depth = solver.selectSensorInfo(Sensor.OutputType.Depth, raw_image=frame)
    print(depth.shape, depth.dtype)
finally:
    solver.release()
```

OpenCV loads color images as BGR by default. If both images are already rectified, change both `raw_image=` arguments to `rectify_image=`. Pass one image per call.

## Common APIs

| API | Purpose |
| --- | --- |
| `Sensor.scanSerialNumber()` | Map sensor serial numbers to camera IDs. |
| `Sensor.create(cam_id=serial)` | Connect to a sensor by serial number. |
| `sensor.calibrateSensor()` | Use the current unloaded state as the reference. |
| `sensor.selectSensorInfo(...)` | Read selected outputs from one frame, such as `Sensor.OutputType.Rectify` or `Sensor.OutputType.TimeStamp`. |
| `sensor.exportRuntimeConfig(save_dir=...)` | Export the device's Solver configuration. |
| `Sensor.createSolver(runtime_path)` | Create a Solver from the exported configuration. |
| `solver.calibrateSensor(rectify_image=reference)` | Calibrate the Solver with an unloaded rectified image from the same device. |
| `solver.selectSensorInfo(..., rectify_image=frame)` | Process a rectified frame. Pass a raw frame via `raw_image`. |
| `sensor.release()`, `solver.release()` | Release resources in a `finally` block. |

## Troubleshooting

- If the camera is missing, check the data cable, camera permissions, and whether another application is using the sensor.
- If a window fails to open on Linux, check that a graphical session and the system libraries required by OpenCV are available.

### `WinError 1114` on Windows

This error indicates a DLL initialization failure. An older Visual C++ runtime is one known cause.

1. Install or repair the Microsoft [Visual C++ x64 Redistributable](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist/#latest-supported-v14-redistributable-version), restart Python or your IDE, and try again.
2. If the error persists in Conda, check `$env:CONDA_PREFIX\Library\bin\msvcp140.dll` in PowerShell with your environment activated. An older DLL from Conda can load ahead of the system copy. Use Conda to update the environment's Visual C++ runtime, or create a fresh environment and reinstall the SDK. Keep the runtime files together by updating through the package manager.

## License

The download scripts and examples in this directory use the [MIT license](../LICENSE). The downloaded `bcvts_gel2` wheel is subject to the fingertip SDK's distribution terms.
