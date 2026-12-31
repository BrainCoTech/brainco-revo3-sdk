# BrainCo Revo3 SDK Python Examples

[English](README.md) | [简体中文](README.zh-CN.md)

All examples use the `Manager -> Hand` object API.

## Install

Use Python 3.10 or later and Revo3 SDK 2.4.0 or later within the 2.x series.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "/path/to/preview-wheel.whl" ./python
```

On Windows PowerShell, create the environment with `py -3.10 -m venv .venv`
and activate it with `.venv\Scripts\Activate.ps1`.

Replace the placeholder with the actual path to your SDK wheel. Run the commands from the repository root.

## Command Line

```bash
python python/revo3/quickstart.py
python python/revo3/touch_read.py
python python/revo3/streaming_control.py --help
python python/revo3/background_streams.py --help
python python/revo3/subscriptions.py --stream --count 3
```

The example reads joint state and health by default. Add `--touch` for main-link touch data. Check the workspace, control mode and stop procedure before using `--run`. It sends the current pose once and waits for the transfer. This can change hand support.

Use `--run --submit` to submit the current pose at 100 Hz for one second. The example caps dispatch at 50 Hz so newer targets can replace pending ones while feedback continues in the background.

After the last submission, the example waits up to one second for `completed + replaced == submitted` and prints submission and feedback statistics. It reports an error if a transfer fails, the session ends with pending targets or the wait times out.

The Servo example sends position commands to hold the starting pose. Check
that the fingers can move freely and an independent stop is available before
replacing `--help` with `--run`.

See `python/revo3/README.md` for the full list.

For opposition, finger-function, gesture-dance, and classic-servo examples,
see the [motion demonstration guide](revo3/MOTION_DEMOS.md)
([简体中文](revo3/MOTION_DEMOS.zh-CN.md)). The demos preview offline unless
`--run` is supplied.

## GUI

The PySide GUI uses the same Manager/Hand API and does not depend on the
legacy `DeviceContext` layer.

```bash
python -m pip install './python[gui]'
python python/gui/main.py
```

Independent vision-tactile data channels and their platform-specific runtimes
are outside this SDK example package.

SDK 2.1.2 adds `revo3/discrete_control.py` for one position, current, or MIT command
without a Servo session. It defaults to read-only; `--run` explicitly enables writes.
Whole-hand and single-joint commands use the detected 13-, 16-, or 21-joint layout.
On 13-axis hands, use three targets for the index finger and two for each other finger.
On 16- and 21-axis hands, use three and four targets per finger, respectively.
The thumb uses J9–J12, J12–J15, or J16–J20 on 13-, 16-, or 21-axis hands, respectively.
See [the CLI examples](revo3/README.md) for units and stopping semantics.
`revo3/firmware_update.py` reports transfer progress; reconnect to verify the
installed version. `revo3/device_operations.py` refreshes motor SNs and versions
and reports partial refresh failures before reading the cached results.

## Set protection current

By default, `device_operations` only reads and prints the per-joint thresholds. All layouts accept whole mA from 101 through 600 (default 500). Choose one write below for a connected hand. Verify `joint_protect_current_ma` in a subsequent configuration snapshot. A write acknowledgment alone does not confirm the setting. The differential thumb motors share a threshold, so check both of the last two joints after setting either one.

```python
await hand.config.set_all_joint_protect_current(500)
# Or set J0 only:
# await hand.config.set_joint_protect_current(0, 500)
```

## Set the Slave ID (SDK 2.1.2)

Python/C++ `device_operations` adds `--new-slave-id`, with read-only defaults and
`--run` to write. After an actual write, it closes the old Manager, creates a new
one, and verifies the device identity. See [the address example](revo3/README.md#set-the-slave-id-sdk-212) for
commands and bus-isolation requirements.
