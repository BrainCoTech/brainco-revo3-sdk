# Revo3 C++ Examples

[English](README.md) | [简体中文](README.zh-CN.md)

C++ examples require a C++17
compliant compiler or newer and use the RAII wrapper from
`dist/include/revo3/revo3.hpp`. They are Revo3-only and cover Modbus and CANFD
discovery, device operations, motion, state, and touch data.

The independent Linux EtherCAT example under `platform/linux/revo3_ec` uses
IgH `libethercat` directly and does not depend on the main Revo3 SDK shared library.

## Build

From the repository root:

```bash
# Extract the matching C/C++ SDK package into the repository root first.
make -C c
```

Use `dist/include/revo3-sdk.h` for pure C projects, embedded C projects, and
cross-language bindings. C++ applications can include `revo3/revo3.hpp` for
the move-only `revo3::Manager`, `revo3::Hand`, and `revo3::OperationHandle` API.
The C++ object methods omit the redundant `revo3_` prefix; only C ABI symbols
retain it.

SDK logging writes to both the terminal and a timestamped file under `logs/`
by default. Select the level and whether a file is created when initializing
logging:

```cpp
revo3::init_logging(LOG_LEVEL_INFO, true);   // Terminal and log file
revo3::init_logging(LOG_LEVEL_DEBUG, false); // Terminal only
```

Call logging initialization once, before creating a `revo3::Manager`. The first
call selects the output mode for the process; later calls can update the level
but cannot replace the logger outputs.

Minimal C++ usage:

```cpp
#include <revo3/revo3.hpp>

#include <cstdio>

int main() {
  try {
    revo3::Manager manager;
    auto hand = manager.connect_auto();
    const auto device_info = hand.device_info();
    const auto state = hand.state().snapshot();
    const auto health = hand.health().snapshot();
    std::printf("Connected to %s with %zu motor values; safety=%u\n",
                device_info.serial_number.c_str(), state.motors.positions_deg.size(),
                static_cast<unsigned>(health.safety_state));
    return 0;
  } catch (const revo3::SdkError &error) {
    std::fprintf(stderr, "Revo3 error: %s\n", error.what());
    return 1;
  }
}
```

Use one of `move_joint()`, `flex_finger()`, or `move_thumb()` instead when the
application needs a narrower motion scope. The `quickstart` flags demonstrate
each alternative without starting overlapping motions.

`move_to()` returns immediately with a handle, so the core C++ motion path does
not require coroutines.

Build the pure C++ EtherCAT example on Linux:

```bash
make -C c/platform/linux/revo3_ec
```

Before running it, verify the IgH master, `/dev/EtherCAT0`, and the selected
NIC with `c/platform/linux/revo3_ec/README.md`.

Run the standalone EtherCAT benchmark:

```bash
./c/platform/linux/revo3_ec/revo3_benchmark \
  --scenario motor --read full-state --duration 10
```

## Run

Device discovery and examples:

```bash
./c/build/demo/quickstart
./c/build/demo/list_ports
./c/build/demo/discover_devices --scan-all
./c/build/demo/subscriptions --count 3
./c/build/demo/subscriptions --stream --count 3
./c/build/demo/background_streams --help
./c/build/demo/device_diagnostics --port /dev/ttyUSB0 inspect
./c/build/demo/read_benchmark --protocol rs485 --port /dev/ttyUSB0 --samples 500
./c/build/demo/multi_hand
./c/build/demo/device_operations
./c/build/demo/firmware_update --help
./c/build/demo/touch_read
./c/build/demo/touch_config
./c/build/demo/streaming_control --help
./c/build/demo/mit_control --help
./c/build/demo/teach_replay --help
```

Use `quickstart --move-joint --joint-index INDEX --angle DEG` to select a
logical joint and target. Use `multi_hand --port NAME` to limit discovery to
the shared device port. The subscription example continues with Health when
the device has no Touch capability.

Use `teach_replay record FILE --run` with optional `--joint 1`. Check the file offline with `validate FILE` before `replay FILE --run`.

`touch_read` is read-only. On UF2 and UF3 it reads fingertip forces, torques, and arrays in one frame. On UV1–UV4 it reports only detected finger-pad and palm arrays. Use the separate fingertip SDK for vision-tactile data.

When automatic detection is unavailable, specify the actual product code and verified sensor point counts. For example, for UV1:

```bash
./c/build/demo/touch_read --port /dev/ttyUSB0 \
  --layout UV1 --point-counts 57,52,52,52,52,36
```

`--layout` accepts UF1–UF3, UT1–UT2, and UV1–UV4. UF2, UF3, and UV1–UV4 take six counts: thumb-to-little-finger pads, then palm. UT1 and UT2 take eleven: tip and pad for each finger from thumb to little finger, then palm. Each array count must be positive and within the product’s per-location capacity (up to 71 for UT1/UF2/UF3/UV1/UV2 palms, 120 for UT2/UV3/UV4 pads, and 200 for their palms). UF1 needs no counts; the SDK supplies UF3’s fixed 48-point fingertips. Overrides apply only to the current connection, do not write to the device, and exclude the UV series’ independent vision-tactile fingertips.

`firmware_update` is the standalone destructive maintenance workflow. It
supports `main`, `image`, and `motor` targets, defaults to a 600-second
operation timeout, and refuses to connect unless `--run` is present. If the
result is `Indeterminate`, do not immediately retry: inspect the reported
operation effect and recovery requirement, then verify device state.

When device speed limits are unavailable, pass `--speed-limit-rpm RPM` to
`mit_control` and the choreography demos. Choose an application limit for the
connected hand and load.

`mit_control` runs the same default plan as the Python `mit_control.py` example:
a 100 Hz quintic trajectory from the initial feedback position to the 50% point
of each target joint's configured position range and back, with 800 ms per
segment, `Kp=3.0`, `Kd=0.3`, and zero feedforward current. Invalid position
or speed limits, including a quintic peak velocity above the configured speed
envelope, stop the example before opening the ServoSession. Initial-position
tolerance defaults to 0.1 degrees and accepts nonnegative overrides. Feedback
within tolerance is clamped to the nearest configured limit before motion. The
demo reuses `common/revo3_mit_plan.hpp`, which is also shared with the EtherCAT example,
and prints periodic position feedback plus the measured command rate.

`touch_config` shows the enabled mask and supported modes without writing by default. On UT1, UF2, UF3, UV1, and UV2, use `--test-modes` to verify read modes and attempt to restore the original mode. Use `--test-tare` only with unloaded sensors.

`list_ports` lists candidate ports without probing devices. Replace the example VID/PID with your adapter IDs. The allowlist applies only to the current process.

`discover_devices` stops after the first match by default. Add `--scan-all` to
scan every candidate. Use `--port`, `--protocol`, `--slave-id`,
`--modbus-baudrate`, or `--canfd-data-baudrate` to constrain the scan. By
default, ZQWL tries `5M`, `4M`, `2M`, and `1M` in order, while BrainCo
USB2CANFD tries `5M`. Use `--canfd-data-baudrate 2000000` to probe a known
rate. BrainCo USB2CANFD requires adapter firmware that supports the selected
rate. Configure SocketCAN in Linux before scanning.

`background_streams` reads joint state and health by default. Add `--touch` for main-link touch data. Check the workspace, control mode and stop procedure before using `--run`. It sends the current pose once and waits for the transfer. This can change hand support.

`subscriptions --stream` uses background polling and reports the observed rate and missed periods. Without `--stream`, `subscriptions` performs finite State, optional Touch, and Health pull
subscriptions, closes each subscription explicitly, and prints the resulting
runtime counters. The requested period is a minimum SDK pull interval, not a
device sampling-rate guarantee.

For lower-level C integrations that need callback delivery or cancellation
before discovery completes, use the asynchronous C ABI directly:

```cpp
struct ScanState {
  bool selected = false;
};

bool on_device_found(const CRevo3DetectedDevice *device, void *user_data) {
  auto *state = static_cast<ScanState *>(user_data);
  std::printf("Found %s slave=%u\n", device->port_name, device->slave_id);
  state->selected = true;
  return false; // stop scanning after this device
}

ScanState state;
Revo3AutoDetectHandle *scan = revo3_auto_detect_start(
    true,
    nullptr,
    REVO3_PROTOCOL_TYPE_AUTO,
    0,
    0,
    0,
    true, // broadcast
    on_device_found,
    &state);

revo3_auto_detect_join(scan);
revo3_auto_detect_free_handle(scan);
```

The `CRevo3DetectedDevice` pointer passed to the callback is valid only during the
callback. Copy fields you need before returning.

Pass a non-zero `slave_id` to `revo3_auto_detect_start()` to probe only one
known slave ID. Pass `0` to probe the default Revo3 IDs. Pass a non-zero
`modbus_baudrate`, such as `5000000`, to probe only one known Modbus baudrate;
pass `0` to probe the default list.
Pass a non-zero `canfd_data_baudrate`, such as `2000000`, to probe only one
known CANFD data baudrate, or pass `0` to use the adapter's scan defaults
described above.

For GUI or event-loop applications, keep the handle instead of joining
immediately:

```cpp
Revo3AutoDetectHandle *scan = revo3_auto_detect_start(
    false,
    nullptr,
    REVO3_PROTOCOL_TYPE_AUTO,
    0,
    0,
    0,
    true, // broadcast
    on_device_found,
    &state);

// UI keeps running. When the user chooses a device or cancels:
revo3_auto_detect_stop(scan);
revo3_auto_detect_join(scan);
revo3_auto_detect_free_handle(scan);
```

## Troubleshooting & Serial Port Cleanup

If `connect_auto` or device scanner fails with `Failed to open ... at 5000000 bps: Invalid argument` or `No Revo3 device detected`, it typically indicates an active background process (e.g. from a previously killed shell or interrupted debug session) holding an open handle on the physical serial port `/dev/tty.usbserial-*`.

To inspect and release the occupied serial port:

```bash
# 1. Find process holding the serial port
lsof /dev/tty.usbserial*

# 2. Ask the process to terminate cleanly
kill <PID>

# 3. If it does not exit, force termination
kill -9 <PID>
```

Always ensure `hand.close()` and `manager.close()` are called on application exit, and handle `SIGINT` (Ctrl+C) signals appropriately to release underlying OS file descriptors cleanly.

## Motion demonstrations

Four C++17 entrypoints provide opposition, finger functions, gesture dance, and
classic sine servo motion. They preview offline unless `--run` is supplied.
The C++ executables do not invoke Python. Build them with `make -C c`.
The shared choreography, safety boundaries, and Python/C++ differences are
documented in the [motion demonstration guide](../python/revo3/MOTION_DEMOS.md)
([简体中文](../python/revo3/MOTION_DEMOS.zh-CN.md)).

```bash
./c/build/demo/opposition_demo
./c/build/demo/finger_gesture_demo
./c/build/demo/finger_gesture_demo --dof 16 --gesture victory
./c/build/demo/gesture_dance_demo
./c/build/demo/servo_sine_demo

# Replace the endpoint and address with the intended device.
./c/build/demo/gesture_dance_demo --port brainco:0 --slave-id 127 --side right --run
```

The candidate poses match the Python defaults, including 60/60/45 degree wave
amplitudes, overlapping continuous finger pulses, and delayed finger flexion
in opposition. Poses are not calibrated fingertip contact coordinates. These poses use the 21-joint profile. Opposition, finger gestures and dance select
sequences for 13, 16 or 21 joints. Classic sine motion requires 21 joints. Left-hand mechanical clearance
still requires separate validation.

Common options: `--tempo`, `--repeat`, `--feedback-tolerance-deg` (0..2 degrees,
default 0.1 degrees),
and `--skip-joints` (comma-separated logical indices, for example `2,12,20`).
Skipped joints receive zero Kp, Kd, velocity and feedforward current; they do not
actively hold position. Only explicitly excluded stall faults are tolerated.
New faults stop the sequence rather than expanding the exclusions automatically.
Software stop and zero-force mode must be resolved separately before running.
No fault clearing or automatic recovery is performed.

All four C++ demos use host MIT streaming. Every target is checked against device
limits; transitions are lengthened to respect speed limits. Health is checked
between steps and approximately every 250 ms. The requested send interval is
10 ms, with a 500 ms command timeout; this is not a realtime guarantee.
Normal completion returns to the bounded initial pose and checks a 5 degree
return-error threshold on non-excluded joints. Intermediate tracking is not
an arrival guarantee. Exceptions or interruption close the session and attempt
software stop; they do not execute an automatic return motion.

Classic servo defaults to 0..60 degrees, 0.75 Hz, three cycles and a critically
damped filter at 25 rad/s. It supports `--minimum`, `--maximum`, `--frequency`,
`--cycles`, and `--omega` (zero disables filtering). It controls the twelve
four-finger flexion joints, excluding explicitly skipped joints. Unlike the
Python classic entrypoint, this C++ example has no custom joint selection,
send-rate option, JSON profile loading, or relax-on-finish option. Gains are
fixed at Kp=1, Kd=0.1. `--tempo` scales transitions, not sine frequency.

The standalone opposition demo uses these candidate targets: index
thumb targets `[73,45,40,10,15]` degrees and finger flexion `[75,65,50]`;
other fingers use thumb `[70,40,35,10,15]` and flexion `[70,60,45]`.
After 0.6 seconds of thumb alignment, the first 90% of flexion takes 1.2
seconds and the final 10% takes 0.35 seconds, followed by a 0.5-second hold and
0.8-second release. Device speed limits may extend these durations. These
targets are uncalibrated candidate poses and do not guarantee fingertip contact.
The dance opposition pose uses a separate target.

Default timing uses 0.8-second general transitions, 0.35-second individual and
collective lateral swings with two repetitions, and a smooth 6.5-second
overlapping wave. Middle/ring lateral targets are +/-12 degrees; pinky is
-12/+7 and index is -7/+12 degrees. Python and C++ use the same generated pose
table.

Built-in poses are uncalibrated, unloaded examples. Calibrate left and right hands separately and check clearance progressively across all joints. The examples do not guarantee fingertip contact, object grasping, or continued holding after disconnection. Start with slow, small motions and an independent stop procedure.

## Single-command control

`discrete_control` sends one full-hand position, current, or MIT command without
`open_servo()`, a heartbeat, or automatic resend. Hand and joint scopes use
the connected layout's 13, 16, or 21 joints. On 13-axis hands, use three values for the index finger and two for each other finger. On 16- and 21-axis hands, use three and four values per finger, respectively. Thumb position, current, and MIT use J9–J12, J12–J15, or J16–J20 on 13-, 16-, or 21-axis hands, respectively.

`streaming_control` and `mit_control` size their commands to the detected layout.
The MIT plan defaults to J1 on 13/16-DOF devices. Use `--joint INDEX` to
select a logical joint and `--range-fraction` to choose its target within
the configured range. Supply `--speed-limit-rpm` when device limits are unavailable.

The default reads the current pose without writing. Add `--run` to send the
current pose in position mode, zero current in current mode, or the current
pose with kp=1, kd=0.1 and zero velocity/feedforward current in MIT mode.
These commands can change motor behavior or the hand’s ability to support objects. Before running them, remove obstacles from the fingers’ range of motion and ensure the hand is not grasping or supporting an object.
Arrays use logical joint order, degrees, rpm, and mA; MIT's fifth array is
feedforward current in mA. Firmware determines target retention. Closing the
connection does not stop control; plan stopping with the documented safety API.
On an error, inspect state before retrying because a command may have taken effect.

```bash
./c/build/demo/discrete_control --mode mit --help
```

The firmware update example now reports transfer progress. 100% means transfer
completion; reconnect and read the installed firmware version to verify success.

2.1.2 adds `--scope joint|finger|thumb`, matching `move_*`: zero-based joints within the detected layout, fingers 1=Index through 4=Pinky, and a separate thumb scope. Scoped commands write only selected joints. Finger/thumb writes are sequential, not atomic; inspect state after failure. These commands are read-only; add `--run` to write.

```bash
python python/revo3/discrete_control.py --scope joint --joint-index 0 --mode position
python python/revo3/discrete_control.py --scope finger --finger-index 1 --mode mit
./c/build/demo/discrete_control --scope thumb --mode current
```

## Set protection current

By default, `device_operations` only reads and prints the per-joint thresholds. All layouts accept whole mA from 101 through 600 (default 500). Choose one write below for a connected hand. Verify `joint_protect_current_ma` in a subsequent configuration snapshot. A write acknowledgment alone does not confirm the setting. The differential thumb motors share a threshold, so check both of the last two joints after setting either one.

```cpp
hand.config().set_all_joint_protect_current(500);
// Or set J0 only:
// hand.config().set_joint_protect_current(0, 500);
```

```c
int rc = revo3_device_set_all_joint_protect_current(device, 500.0f);
// Or set J0 only:
// int rc = revo3_device_set_joint_protect_current(device, 0, 500.0f);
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
