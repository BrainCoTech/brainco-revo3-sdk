# BrainCo Revo3 SDK Examples

[English](README.md) | [简体中文](README.zh-CN.md)

These examples use Revo3 SDK 2.3.5. Choose a language to install the SDK and run an example.

[Python quickstart](#python) · [C++ quickstart](#c) · [Developer guide](https://app.brainco.cn/docs/revo3/en/guide/) · [API reference](https://app.brainco.cn/docs/revo3/en/api-reference/)

## Find an example by task

| Task | Source or guide |
| --- | --- |
| Connect and read joint state and health | [Python](python/revo3/quickstart.py) · [C++](c/demo/quickstart.cpp) |
| Subscribe to state, touch and health | [Python](python/revo3/subscriptions.py) · [C++](c/demo/subscriptions.cpp) |
| Read touch data over the main connection | [Python](python/revo3/touch_sensor.py) · [C++](c/demo/touch_sensor.cpp) |
| Capture vision-tactile data from independent fingertips | [Fingertip SDK guide (Windows, Linux)](python/revo3_fingertip/README.md) |
| Preview motion offline or control the hand | [Motion demos](python/revo3/MOTION_DEMOS.md) · [Single-command control](#single-command-control) |
| Teach and replay motions | [Python](python/revo3/teaching_mode.py) · [C++](c/demo/teaching_mode.cpp) |
| Use the GUI or simulate a hand | [GUI guide](python/gui/README.md) |
| Diagnose communication and record data | [Python](python/revo3/manager_cli.py) |
| Use IgH EtherCAT on Linux | [Standalone C++ example](c/platform/linux/revo3_ec/README.md) |

[Python example index](python/revo3/README.md) · [C++ guide](c/README.md) · [Communication protocol](https://www.brainco-hz.com/docs/revolimb-hand/en/revo3/protocol.html)

## Getting Started

### C++

```bash
bash download-lib.sh
make -C c
./c/build/demo/quickstart
./c/build/demo/discover_devices --scan-all
./c/build/demo/subscriptions --count 3
./c/build/demo/multi_hand
./c/build/demo/device_operations --help
./c/build/demo/firmware_update --help
./c/build/demo/touch_sensor
```

Linux downloads default to a portable package with bundled runtime dependencies;
the script does not install or overwrite system libraries. If compatible
`libusb-1.0-0` and `libudev1` are already installed, use
`bash download-lib.sh --system-deps` to download the SDK without bundled copies.
The script checks dependency resolution before replacing an existing installation.
This option does not apply to Python wheels.

The pure C++ IgH EtherCAT example is built separately because it does not use
the downloaded SDK library. Before running it, verify the IgH master,
`/dev/EtherCAT0`, and the selected NIC with [EtherCAT guide](c/platform/linux/revo3_ec/README.md):

```bash
make -C c/platform/linux/revo3_ec
./c/platform/linux/revo3_ec/revo3_pdo 0
./c/platform/linux/revo3_ec/revo3_benchmark \
  --scenario motor --read full-state --duration 10
```

### Python

#### 1. Install the SDK

Create and activate an isolated Python environment first:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

On Windows PowerShell, use `py -3.10 -m venv .venv` and
`.venv\Scripts\Activate.ps1`.

Install the release-matched wheel from Ali OSS:

```bash
bash python/install_whl.sh 2.3.5
```

#### 2. Run examples

```bash
python -m pip install ./python

# Connect a Revo3 hand to read its state
python python/revo3/quickstart.py
python python/revo3/discover_devices.py --help
python python/revo3/subscriptions.py --help
python python/revo3/touch_sensor.py
python python/revo3/device_operations.py --help
python python/revo3/firmware_update.py --help
python python/revo3/mit_plan.py --help

# Start the GUI in mock mode
python -m pip install './python[gui]'
python python/gui/main.py --mock
```

The Python `mit_plan.py` and C++ `mit_plan.cpp` examples share the same
default quintic MIT impedance plan: 100 Hz, the 50% point of each target
joint's configured position range, 800 ms per outbound/return segment,
`Kp=3.0`, `Kd=0.3`, and zero feedforward current. The reusable C++ sampler is
in `c/common/revo3_mit_plan.hpp`. Initial-position tolerance defaults to 0.1
degrees; accepted out-of-range feedback is clamped to the nearest configured
limit before motion.

## Motion demonstrations

After installation and compilation, run these commands from the repository root. Both examples preview motion offline by default. Add `--run` to connect and execute the motion.

```bash
python python/revo3/gesture_dance_demo.py
./c/build/demo/gesture_dance_demo
```

[Motion demonstration guide](python/revo3/MOTION_DEMOS.md)

## Single-command control

`discrete_control` sends one full-hand position, current, or MIT command without
`open_servo()`, a heartbeat, or automatic resend. It requires a powered 21-DOF
Revo3 hand and an SDK-supported transport on Linux, macOS, or Windows.

The default reads the current pose without writing. Add `--run` to send the
current pose in position mode, zero current in current mode, or the current
pose with kp=1, kd=0.1 and zero velocity/feedforward current in MIT mode.
Even these targets can change hand support or motor behavior; clear the workspace.
Arrays use logical joint order, degrees, rpm, and mA; MIT's fifth array is
feedforward current in mA. Firmware determines target retention. Closing the
connection does not stop control; plan stopping with the documented safety API.
On an error, inspect state before retrying because a command may have taken effect.

```bash
python python/revo3/discrete_control.py --mode mit --help
```

The firmware update example now reports transfer progress. 100% means transfer
completion; reconnect and read the installed firmware version to verify success.

2.1.2 adds `--scope joint|finger|thumb`, matching `move_*`: joints 0–20, fingers 1=Index through 4=Pinky, and a separate thumb scope. Scoped commands write only selected joints. Finger/thumb writes are sequential, not atomic; inspect state after failure. These commands are read-only; add `--run` to write.

```bash
python python/revo3/discrete_control.py --scope joint --joint-index 0 --mode position
python python/revo3/discrete_control.py --scope finger --finger-index 1 --mode mit
./c/build/demo/discrete_control --scope thumb --mode current
```

## Set the Slave ID (SDK 2.1.2)

Python/C++ `device_operations` adds `--new-slave-id`, with read-only defaults and
`--run` to write. After an actual write, it closes the old Manager, creates a new
one, and verifies the device identity. See [the address example](python/revo3/README.md#set-the-slave-id-sdk-212) for
commands and bus-isolation requirements.
