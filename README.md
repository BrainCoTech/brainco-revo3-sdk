# BrainCo Revo3 SDK Examples

[English](README.md) | [简体中文](README.zh-CN.md)

Use these examples with the Revo3 SDK 2.4.0 preview. Obtain the matching package for your platform before installing.

[Python quickstart](#python) · [C++ quickstart](#c) · [Features and examples](https://app.brainco.cn/docs/revo3-dev/en/features/) · [API reference](https://app.brainco.cn/docs/revo3-dev/en/api-reference/)

## Find an example by task

| Task | Source or guide |
| --- | --- |
| Connect and read joint state and health | [Python](python/revo3/quickstart.py) · [C++](c/demo/quickstart.cpp) |
| Subscribe to state, touch and health | [Python](python/revo3/subscriptions.py) · [C++](c/demo/subscriptions.cpp) |
| Read touch data over the main connection | [Python](python/revo3/touch_read.py) · [C++](c/demo/touch_read.cpp) |
| Capture vision-tactile data from independent fingertips | [Fingertip SDK guide](https://github.com/BrainCoTech/brainco-revo3-sdk/blob/dev/python/revo3_fingertip/README.md) |
| Preview motion offline or control the hand | [Motion demos](python/revo3/MOTION_DEMOS.md) · [Single-command control](#single-command-control) |
| Teach, validate and replay motions | [Python](python/revo3/teach_replay.py) · [C++](c/demo/teach_replay.cpp) |
| Use the GUI or simulate a hand | [GUI guide](python/gui/README.md) |
| Diagnose communication and record data | [Python](python/revo3/device_diagnostics.py) · [C++](c/demo/device_diagnostics.cpp) |
| Build SOEM EtherCAT tools | [Standalone C++ example](c/ethercat/README.md) |
| Use IgH EtherCAT on Linux | [Standalone C++ example](c/platform/linux/revo3_ec/README.md) |

[Python example index](python/revo3/README.md) · [C++ guide](c/README.md) · [Communication protocol](https://www.brainco-hz.com/docs/revolimb-hand/en/revo3/protocol.html)

## Getting Started

### C++

Extract the matching C/C++ preview package into the repository root. Check that both `dist/include` and `dist/shared` exist. Build with Make and a C++17 compiler.

`background_streams` reads joint state and health by default. Add `--touch` for main-link touch data. Only `--run` submits the current pose once, which may change hand support. Check the workspace, control mode and stop procedure first.

```bash
make -C c
./c/build/demo/quickstart
./c/build/demo/discover_devices --scan-all
./c/build/demo/subscriptions --count 3
./c/build/demo/subscriptions --stream --count 3
./c/build/demo/background_streams --help
./c/build/demo/multi_hand
./c/build/demo/device_operations --help
./c/build/demo/firmware_update --help
./c/build/demo/touch_read
./c/build/demo/streaming_control --help
```

On Linux, use the portable package or the system package with compatible libusb and libudev installed.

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

Install the matching preview wheel and example dependencies. Replace the path with the actual wheel filename:

```bash
python -m pip install "/path/to/preview-wheel.whl" ./python
python -c "from bc_revo3_sdk import main_mod as sdk; print(sdk.get_sdk_version())"
```

#### 2. Run examples

```bash
# Connect a Revo3 hand before running the device examples
python python/revo3/quickstart.py
python python/revo3/discover_devices.py --help
python python/revo3/subscriptions.py --help
python python/revo3/background_streams.py --help
python python/revo3/touch_read.py
python python/revo3/device_operations.py --help
python python/revo3/firmware_update.py --help
python python/revo3/mit_control.py --help

# Start the GUI in mock mode
python -m pip install './python[gui]'
python python/gui/main.py --mock
```

On 21-axis hands, the Python `mit_control.py` and C++ `mit_control.cpp` examples share the same
default quintic MIT impedance plan: 100 Hz, the 50% point of each target
joint's configured position range, 800 ms per outbound/return segment,
`Kp=3.0`, `Kd=0.3`, and zero feedforward current. The reusable C++ sampler is
in `c/common/revo3_mit_plan.hpp`. Initial-position tolerance defaults to 0.1
degrees; accepted out-of-range feedback is clamped to the nearest configured
limit before motion.

When device speed limits are unavailable, supply `--speed-limit-rpm RPM` for
the MIT plan and choreography demos. Choose an application limit for the
connected hand and load.

## Motion Demonstrations

After installing the SDK and building the examples, run these commands from the repository root. The Python and C++ motion demonstrations preview offline by default and do not
connect to hardware unless `--run` is supplied:

```bash
python python/revo3/gesture_dance_demo.py
./c/build/demo/gesture_dance_demo
```

See the [motion demonstration guide](python/revo3/MOTION_DEMOS.md)
([简体中文](python/revo3/MOTION_DEMOS.zh-CN.md)) for the choreography, candidate
pose calibration, hardware checks, interruption behavior, and Python/C++
differences.

## Single-command control

`discrete_control` sends one full-hand position, current, or MIT command without
`open_servo()`, a heartbeat, or automatic resend. It requires a powered 13-, 16-, or 21-DOF
Revo3 hand and an SDK-supported transport on Linux, macOS, or Windows.

The default reads the current pose without writing. Add `--run` to send the
current pose in position mode, zero current in current mode, or the current
pose with kp=1, kd=0.1 and zero velocity/feedforward current in MIT mode.
These commands can change motor behavior or the hand’s ability to support objects. Before running them, remove obstacles from the fingers’ range of motion and ensure the hand is not grasping or supporting an object.
Arrays use logical joint order, degrees, rpm, and mA; MIT's fifth array is
feedforward current in mA. Firmware determines target retention. Closing the
connection does not stop control; plan stopping with the documented safety API.
On an error, inspect state before retrying because a command may have taken effect.

```bash
python python/revo3/discrete_control.py --mode mit --help
```

The firmware update example now reports transfer progress. 100% means transfer
completion; reconnect and read the installed firmware version to verify success.

2.1.2 adds `--scope joint|finger|thumb`, matching `move_*`: zero-based joints within the detected layout, fingers 1=Index through 4=Pinky, and a separate thumb scope. Scoped commands write only selected joints. Finger/thumb writes are sequential, not atomic; inspect state after failure. These commands are read-only; add `--run` to write.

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
