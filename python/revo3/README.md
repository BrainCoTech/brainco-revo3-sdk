# Revo3 Python 2.x Examples

These examples use the public 2.x object model:

`Manager -> Hand -> Motion/State/Touch/Health/Config/Calibration/Maintenance`

They do not carry a `DeviceContext` or `slave_id` through device operations,
and object methods do not use the Legacy `revo3_` prefix.

## Recommended Examples

| File | Purpose |
| --- | --- |
| [`quickstart.py`](quickstart.py) | Connect, inspect layouts, read State and Health, and optionally move |
| [`control_mode.py`](control_mode.py) | SDK >=2.3.0: explicitly read or change the whole-hand mode on supporting firmware |
| [`discover_devices.py`](discover_devices.py) | Read-only device discovery and connection troubleshooting |
| [`multi_hand.py`](multi_hand.py) | Multiple Hand lifecycle and shared transport behavior |
| [`subscriptions.py`](subscriptions.py) | Finite State, optional Touch, and Health subscriptions |
| [`concurrent_control.py`](concurrent_control.py) | Concurrent servo control and State reads |
| [`touch_sensor.py`](touch_sensor.py) | Typed Touch layouts plus full, subset, and single-module snapshots, including detected VisionTouch main-link finger-pad/palm arrays |
| [`device_operations.py`](device_operations.py) | Config, runtime statistics, calibration, and reboot |
| [`rs485_baudrate.py`](rs485_baudrate.py) | Change RS485 baud rate, handle an unconfirmed write, and verify through a new connection |
| [`teaching_mode.py`](teaching_mode.py) | Teach and Replay operations |
| [`shared_ports.py`](shared_ports.py) | Trusted serial port listing and VID/PID allowlist |
| [`manager_cli.py`](manager_cli.py) | JSONL recording, replay, and diagnostic bundles |
| [`streaming_control.py`](streaming_control.py) | Position streaming and Servo command timeout behavior |
| [`mit_plan.py`](mit_plan.py) | Quintic full-hand MIT impedance streaming and feedback observation |
| [`units.py`](units.py) | Offline scalar and batch unit conversions |

These are the primary maintained examples. They do not use an adapter,
operation-level `slave_id`, a collector, or a State buffer.

`mit_plan.py` shares its default motion contract with the C++ `mit_plan.cpp`
example. Python additionally exposes `--joint`, `--range-fraction`,
`--duration`, `--repeat`, `--frequency`, `--command-timeout-ms`, `--kp`, and
`--kd` for explicit tuning. `--range-fraction` is limited to `0.05~0.95`.
Before opening a ServoSession, the example validates initial feedback for all
21 joints, including joints held stationary, and checks the generated quintic
peak velocity against the speed limits in both outbound and return directions. `--initial-position-tolerance-deg` defaults to `0.1` and accepts
nonnegative overrides. Feedback within tolerance is clamped to the nearest
configured limit before motion. The command timeout must be at least one
requested send period.

## Motion Demonstrations

Four standalone demos share `demo_motion.py`: `opposition_demo.py` (thumb
opposition), `finger_function_demo.py` (flexion, grasp shapes and lateral
motion), `gesture_dance_demo.py` (pose choreography), and
`servo_classic_demo.py` (the classic sinusoidal servo motion using 2.x).
They default to offline preview without importing the SDK. Pass `--run` to
connect and move a matching 21-joint hand. Candidate poses require hardware
calibration, including separate left/right checks. See
[MOTION_DEMOS.md](MOTION_DEMOS.md) ([简体中文](MOTION_DEMOS.zh-CN.md)) for
commands, editable profiles, limits, interruption behavior and the differences
from 1.x servo.

## Specialized Workflows

| File | Purpose |
| --- | --- |
| [`trajectory_control.py`](trajectory_control.py) | Run an explicitly enabled joint and full-hand trajectory sequence |
| [`firmware_update.py`](firmware_update.py) | Update a selected main, image, or motor firmware target |
| [`finger_motion.py`](finger_motion.py) | Run an explicitly enabled finger and thumb motion workflow |
| [`touch_hybrid.py`](touch_hybrid.py) | Verify a confirmed UF3 layout (36 palm points) |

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
python -m pip install ./python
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

`touch_hybrid.py` requires a hardware layout confirmed from the target hand's
BOM or validation record. Its `set_layout()` call changes only SDK parsing for
the current connection session. `--test-tare` changes calibration state, and
`--test-modes` temporarily changes the array read mode and attempts to restore
the original mode even if the snapshot fails. Both options are disabled by default.

When an Ultra VisionTouch serial number and register 135 cannot identify the
product or its main-link array, use the explicit session overrides in
`touch_sensor.py` only after checking the target hand's BOM or validation
record. The following example assumes UV1 with a 36-point palm:

```bash
python python/revo3/touch_sensor.py --port /dev/ttyUSB0 \
  --model ultra-vision-touch --layout UV1
```

For `UV3` or `UV4`, pass the target hand's 11 physical module point counts with
`--point-counts` when the device cannot provide them before layout setup.
Use physical IDs 0–10 in order, with the palm first, then alternating tips and pads
from thumb to little finger. For a confirmed 248-point layout, use
`--point-counts 118,0,22,0,27,0,27,0,27,0,27`. The zeroes mark unused fingertip slots.
The layout contains only main-link finger-pad and palm modules; independent
vision tactile fingertips remain outside this SDK snapshot.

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
