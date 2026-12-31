# Revo3 Python SDK Examples

These examples use the public object model:

`Manager -> Hand -> Motion/State/Touch/Health/Config/Calibration/Maintenance`

They do not carry a `DeviceContext` or `slave_id` through device operations,
and object methods do not use the Legacy `revo3_` prefix.

## Recommended Examples

| File | Purpose |
| --- | --- |
| [`quickstart.py`](quickstart.py) | Connect, inspect layouts, read State and Health, and optionally move |
| [`hand_control_mode.py`](hand_control_mode.py) | SDK >=2.3.0: explicitly read or change the whole-hand mode on supporting firmware |
| [`discover_devices.py`](discover_devices.py) | Read-only device discovery and connection troubleshooting |
| [`multi_hand.py`](multi_hand.py) | Multiple Hand lifecycle and shared transport behavior |
| [`background_streams.py`](background_streams.py) | Read shared state and health caches. Use `--touch` for tactile data, `--run` to send the current pose once or `--run --submit` for continuous submissions |
| [`subscriptions.py`](subscriptions.py) | Concurrent State, Touch, and Health subscriptions with optional JSONL output |
| [`concurrent_control.py`](concurrent_control.py) | Concurrent servo control and State reads |
| [`touch_read.py`](touch_read.py) | Typed Touch layouts plus full, subset, and single-module snapshots, including UF2 and UF3 fingertip forces, torques, and arrays |
| [`device_operations.py`](device_operations.py) | Config, runtime statistics, calibration, and reboot |
| [`rs485_baudrate.py`](rs485_baudrate.py) | Change RS485 baud rate, handle an unconfirmed write, and verify through a new connection |
| [`servo_drag.py`](servo_drag.py) | Update one joint interactively and stop or cancel |
| [`recovery.py`](recovery.py) | Check state, reconnect, test ownership and software stop |
| [`teach_replay.py`](teach_replay.py) | Record a joint or hand, validate JSON offline and replay |
| [`trajectory_analysis.py`](trajectory_analysis.py) | Analyze trajectory JSON or benchmark CSV, optionally plot |
| [`list_ports.py`](list_ports.py) | Trusted serial port listing and VID/PID allowlist |
| [`control_benchmark.py`](control_benchmark.py) | Servo position or MIT write, state read and optional touch read per cycle. Requires `--run` and a clear workspace. |
| [`read_benchmark.py`](read_benchmark.py) | Read-only state and optional touch snapshot timing, including selected modules |
| [`device_diagnostics.py`](device_diagnostics.py) | JSONL recording, replay, and diagnostic bundles |
| [`streaming_control.py`](streaming_control.py) | Position streaming and Servo command timeout behavior |
| [`mit_control.py`](mit_control.py) | Quintic full-hand MIT impedance streaming and feedback observation |
| [`units.py`](units.py) | Offline scalar and batch unit conversions |

These are the primary maintained examples. They do not use an adapter,
operation-level `slave_id`, a collector, or a State buffer.

When device speed limits are unavailable, pass `--speed-limit-rpm RPM` to
`mit_control.py` and the choreography demos. Choose an application limit for the
connected hand and load.

`mit_control.py` shares its default motion contract with the C++ `mit_control.cpp`
example. Python additionally exposes `--joint`, `--range-fraction`,
`--duration`, `--repeat`, `--frequency`, `--command-timeout-ms`, `--kp`, and
`--kd` for explicit tuning. `--range-fraction` is limited to `0.05~0.95`.
Before opening a ServoSession, the example validates initial feedback for all
active joints, including joints held stationary, and checks the generated quintic
peak velocity against the speed limits in both outbound and return directions. `--initial-position-tolerance-deg` defaults to `0.1` and accepts
nonnegative overrides. Feedback within tolerance is clamped to the nearest
configured limit before motion. The command timeout must be at least one
requested send period.

## Record Multiple Data Streams

Follow the [Python installation guide](../README.md). From the repository root, connect one Revo3 hand and run:

```bash
python python/revo3/background_streams.py --help
python python/revo3/subscriptions.py --stream --count 3
python python/revo3/subscriptions.py --topics state touch health --count 10 --output capture.jsonl
```

Use `--port` and `--slave-id` to narrow discovery. Select any combination of
`state`, `touch`, and `health`. The count applies to each active topic.
`--period` sets the requested State and Touch period in seconds (default
0.02). `--health-period` sets the Health period (default 1.0 second).
`--timeout` limits each read (default 5 seconds). Omit `--output` for a
console preview. The script skips Touch when the connection exposes no
touch layout. If all selected topics are unavailable, it exits with an error.

Each JSONL line is a frame tagged with its `topic`. For example, use
`jq -c 'select(.topic == "state")' capture.jsonl` to read only State frames.

| Topic | Frame data |
| --- | --- |
| `state` | Joint arrays in SDK order, with positions in deg, velocities in rpm, currents in mA, and operating-state bitmasks |
| `touch` | SDK sequence and all returned modules, including points, forces in mN, torques in Nm, and diagnostics when available. Optional values appear as JSON `null`. Independent vision-tactile channels use a separate interface. |
| `health` | Safety and system states, error code, motor status codes, fault count, current, voltage, power, and temperature |

State and Touch record the SDK receive time under `timestamp`. Health
records the SDK observation time under `observed_at`. Each preserves the
integer `sec` and `nsec` and the `clock` name. `ProcessMonotonic` is local
to the process. `UnixRealtime` is Unix epoch time and can be returned by
Linux SocketCAN. Compare timestamps within the same clock domain. These
are host-side observations, so the file provides no firmware sample time
or cross-device synchronization. Lines appear in read completion order.
Actual cadence depends on the transport, device, and file writes.

Choose a new output path for each run. On Ctrl+C or a read error, the
script closes the subscriptions and connection and keeps the lines
already written. A file write failure can leave an incomplete final line.

## Motion Demonstrations

Four standalone demos share `demo_motion.py`: `opposition_demo.py` (thumb
opposition), `finger_gesture_demo.py` (flexion, grasp shapes and lateral
motion), `gesture_dance_demo.py` (pose choreography), and
`servo_sine_demo.py` (the classic sinusoidal servo motion using the SDK).
They default to offline preview without importing the SDK. Pass `--run` to
connect and move the hand. Opposition, finger gestures and dance select the
detected 13-, 16- or 21-joint layout. Classic sine motion requires 21 joints.
Candidate poses require hardware
calibration, including separate left/right checks. See
[MOTION_DEMOS.md](MOTION_DEMOS.md) ([简体中文](MOTION_DEMOS.zh-CN.md)) for
commands, editable profiles, limits, interruption behavior and the differences
from 1.x servo.

## Specialized Workflows

| File | Purpose |
| --- | --- |
| [`trajectory_control.py`](trajectory_control.py) | Run an explicitly enabled joint and full-hand trajectory sequence |
| [`firmware_update.py`](firmware_update.py) | Update a selected main, image, or motor firmware target |
| [`finger_motion.py`](finger_motion.py) | Run an explicit finger trajectory on 13/16/21 axes and thumb motion on 21 axes |
| [`touch_config.py`](touch_config.py) | Check read modes and tare supported tactile modules |

`firmware_update.py` requires `--run`, defaults to the `main` target, and also
supports `--target image` and `--target motor`. An `Indeterminate` result does
not prove that the device rejected the update; inspect the structured error and
verify device state before retrying.

Shared connection and cleanup helpers live in `python/common_init.py`.

Minimal Python usage:

```python
import asyncio
from bc_revo3_sdk import main_mod as sdk


async def main():
    manager = sdk.Manager()
    hand = None
    try:
        hand = await manager.connect_auto()
        device_info = hand.device_info
        firmware_info = hand.firmware_info
        state = await hand.state.snapshot()
        health = await hand.health.snapshot()
        print(device_info.serial_number, firmware_info.controller_firmware_version)
        print(state.positions_deg, health.safety_state)
    finally:
        if hand is not None:
            await hand.close()
        await manager.close()


asyncio.run(main())
```

## Run

From the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install "/path/to/preview-wheel.whl" ./python
python python/revo3/quickstart.py --help
python python/revo3/quickstart.py
```

On Windows PowerShell, create the environment with `py -3.10 -m venv .venv`
and activate it with `.venv\Scripts\Activate.ps1`.

Connection alone never sends a motion command. Examples that move, calibrate,
reboot, or update firmware require explicit command-line flags. Read State after
an `SdkError` whose `operation_effect` is `Indeterminate` before deciding
whether a command should be retried.

`quickstart.py` is the only ten-minute quick-start entry point. Use
`discover_devices.py` only when connection discovery needs troubleshooting.
The `quickstart.py --move-joint` path accepts the active 13-, 16-, or 21-joint layout.
Whole-hand flexion, finger and thumb targets also follow the detected layout.
The 13/16-DOF protocol path still requires hardware validation.

`streaming_control.py`, `mit_control.py`, and `trajectory_control.py` use the
connected joint count. On 13/16-DOF layouts, the MIT plan defaults to J1
and accepts `--joint INDEX`. Supply `--speed-limit-rpm` when the device
does not report joint speed limits. The compact trajectory example changes J1
within its read-back limits and restores the starting posture.

Use `touch_read.py` for read-only snapshots, including fingertip forces, torques, and array data in the same frame on UF2 and UF3.
`touch_config.py` shows the enabled mask and supported modes without writing by default. On UT1, UF2, UF3, UV1, and UV2, use `--test-modes` to verify read modes and attempt to restore the original mode. Use `--test-tare` only with unloaded sensors.

When automatic detection is unavailable, specify the actual product code and verified sensor point counts. For example, for UV1:

```bash
python python/revo3/touch_read.py --port /dev/ttyUSB0 \
  --layout UV1 --point-counts 57,52,52,52,52,36
```

`--layout` accepts UF1–UF3, UT1–UT2, and UV1–UV4. UF2, UF3, and UV1–UV4 take six counts: thumb-to-little-finger pads, then palm. UT1 and UT2 take eleven: tip and pad for each finger from thumb to little finger, then palm. Each array count must be positive and within the product’s per-location capacity (up to 71 for UT1/UF2/UF3/UV1/UV2 palms, 120 for UT2/UV3/UV4 pads, and 200 for their palms). UF1 needs no counts; the SDK supplies UF3’s fixed 48-point fingertips. Overrides apply only to the current connection, do not write to the device, and exclude the UV series’ independent vision-tactile fingertips.

## Troubleshooting & Serial Port Cleanup

If connection fails with `Failed to open ... at 5000000 bps: Invalid argument` or `No Revo3 device detected`, check if another process holds an open file descriptor on the serial port:

```bash
# 1. Find process holding the serial port
lsof /dev/tty.usbserial*

# 2. Ask the process to terminate cleanly
kill <PID>

# 3. If it does not exit, force termination
kill -9 <PID>
```

Always call `hand.close()` and `manager.close()` in `try...finally` blocks or use async context managers.

## Single-command control

`discrete_control` sends one full-hand position, current, or MIT command without
`open_servo()`, a heartbeat, or automatic resend. Hand and joint scopes use
the connected layout's 13, 16, or 21 joints. On 13-axis hands, use three values for the index finger and two for each other finger. On 16- and 21-axis hands, use three and four values per finger, respectively. Thumb position, current, and MIT use J9–J12, J12–J15, or J16–J20 on 13-, 16-, or 21-axis hands, respectively.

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

`device_operations` adds `--new-slave-id`. It defaults to read-only; add `--run`
to write an address in 1–247. Physically isolate the target hand on the bus and
stop motion and Servo first. Do not combine the operation with calibration or
reboot. An actual write invalidates the original Hand and transport session.
Closing Hand alone is insufficient: the example closes the old Manager, creates
a new Manager, connects at the new address, and verifies the ID and original
device serial number when available. After a lost response, it does not retry automatically or
assume the new address took effect.

Run from the repository root and replace the serial port:

```bash
python python/revo3/device_operations.py --port /dev/ttyUSB0 --new-slave-id 2
./c/build/demo/device_operations /dev/ttyUSB0 --new-slave-id 2
```

These commands only read configuration. Add `--run` after isolating the target hand.
