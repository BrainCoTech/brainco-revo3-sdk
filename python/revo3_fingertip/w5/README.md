# Revo 3 W5 Fingertip Vision-Tactile SDK 1.0.20

[English](README.md) | [简体中文](README.zh.md)

Use this SDK (`bcvts-gel` 1.0.20) to discover, calibrate, and capture images, 3D depth maps, marker tracking, and optional 6D force data from the independent vision-tactile fingertips shipped with **Revo 3 UV1, UV3, and UV6** (`UVL1`/`UVR1`, `UVL3`/`UVR3`, `UVL6`/`UVR6`). Check your delivery list to confirm the installed module.

For hand control and main-link data, see the [Revo 3 hand Python examples and installation guide](../../README.md).

## Platform support and installation

Each platform wheel bundles native extensions for **CPython 3.9–3.13** on **64-bit** systems:

| OS | CPU architecture | Python versions | Wheel |
| --- | --- | --- | --- |
| Windows 10/11 | x64 | 3.9–3.13 | `bcvts_gel-1.0.20-0e701-py3-none-win_amd64.whl` |
| Linux | x86_64 | 3.9–3.13 | `bcvts_gel-1.0.20-0e701-py3-none-linux_x86_64.whl` |

Create an isolated environment to avoid `onnxruntime` conflicts (Windows uses `onnxruntime-directml` with CPU fallback; Linux uses `onnxruntime`). Do not install multiple packages that provide the `onnxruntime` namespace in the same environment.

From `python/revo3_fingertip/`:

```sh
# Download or verify the wheel for your machine (when published on OSS)
python download_revo3_fingertip_sdk.py --model UV1

# Or verify an offline wheel placed in ./wheels
python -m pip install ./wheels/bcvts_gel-1.0.20-0e701-py3-none-linux_x86_64.whl
```

You can also install via the `w5` optional extra in `python/pyproject.toml` once the wheel is in `./wheels`:

```sh
python -m pip install --find-links ./wheels "..[w5]"
```

If you need to plot force or vector curves, install `matplotlib>=3.9,<3.11`.

## Run the examples

Connect the fingertip sensor and ensure camera permissions are enabled (on Linux, grant read/write access to `/dev/video*` and make sure `udevadm` is available). Keep the contact surface unloaded during calibration.

| Example | What it does |
| --- | --- |
| `examples/example_read_image.py` | Displays raw and warped frames and prints the loop FPS. Press Esc or `q` to exit. |
| `examples/example_recon3d.py` | Calibrates with no load, then previews warped, difference, and depth images. |
| `examples/example_collect_data.py` | Headless sampling of timestamp, warped image, depth map, marker offsets, and optional 6D force. |

Run from `python/revo3_fingertip/w5/`:

```sh
python examples/example_read_image.py
python examples/example_read_image.py --sn YOUR_SENSOR_SN
python examples/example_collect_data.py --sn YOUR_SENSOR_SN --force-model-path ./models/force/YOUR_SENSOR_SN/YOUR_SENSOR_SN.onnx.enc
```

## Download force-estimation models (optional)

6D force estimation requires per-sensor calibration weights. Use the credentials delivered separately with your hardware via environment variables and run `download_w5_force_model.py` from `python/revo3_fingertip/w5/`:

```sh
export REVO3_W5_COS_SECRET_ID="..."
export REVO3_W5_COS_SECRET_KEY="..."
export REVO3_W5_COS_REGION="..."
export REVO3_W5_COS_BUCKET="..."
export REVO3_W5_COS_FOLDER="..."  # optional

python download_w5_force_model.py                      # auto-scan connected W5 sensors
python download_w5_force_model.py --sn YOUR_SENSOR_SN  # or specify SN(s) explicitly
```

Downloaded files are saved under `./models/force/<SN>/`.

## Lazy import via `revo3_fingertip`

If you want a unified Python entry point that loads the matching SDK only when needed:

```python
from revo3_fingertip import load_fingertip_sdk

sdk = load_fingertip_sdk("UV1")  # also accepts "w5", "UVL1", "UVR3", "V0W5", etc.
finder = sdk.VTSDeviceFinder()
print(finder.get_sns())
```

## Common APIs and data channels

| Symbol | Purpose |
| --- | --- |
| `VTSDeviceFinder().get_sns()` | List serial numbers of connected W5 sensors. |
| `finder.get_device_by_sn(sn)` | Resolve a `VTSDeviceConfig` by serial number. |
| `VTSensor(config=config, force_model_path=...)` | Create a sensor instance. |
| `sensor.calibrate()` | Calibrate with an unloaded contact surface. |
| `sensor.collect_sensor_data(*channels)` | Read requested `VTSDataType` channels as a dictionary. |
| `sensor.set_log_level(...)` / `set_log_level(...)` | Adjust SDK log verbosity (`WARNING` by default). |
| `sensor.release()` | Release device resources in a `finally` block. |

Frequently used `VTSDataType` channels: `TIME_STAMP`, `RAW_IMG`, `WARPED_IMG`, `DIFF_IMG`, `DEPTH_MAP`, `MARKER_IMG`, `MARKER_ORIGIN_VECTOR`, `MARKER_CURRENT_VECTOR`, `MARKER_OFFSET_VECTOR`, `XYZ_VECTOR`, `SLIP_STATE`, `FORCE6D_VECTOR`.

## License

The examples and download scripts in this repository use the [MIT license](../LICENSE). The `bcvts_gel` wheel is subject to the fingertip SDK's distribution terms.
