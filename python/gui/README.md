# BC Revo3 SDK GUI

The GUI prefers `start_stream()` for motor state and main-link touch. Older SDKs without that method use `subscribe()`. Changing the polling rate recreates the subscriptions. The displayed data rate counts received samples.

After connecting, open **Control source · Auto** in the lower right. Choose Auto, Manual only or Teaching / playback only. Finish any active operation before switching. Wait for a new joint sample when returning to manual control. Software stop remains available. Disconnect resets the policy to Auto.

The window shows the local owner, manual and playback call rates, drag updates, and joint and touch feedback rates. Feedback depends on the selected tab. The ceiling and replacement ratio only apply to `submit_position()` on the same `Hand`. Slider drag, MIT playback and stop commands are unaffected. Older SDKs without ownership APIs cannot report the owner or set a limit.

This GUI provides Revo3 Manager/Hand workflows for device control, telemetry,
touch, diagnostics, and maintenance.

The GUI identifies standard serial numbers automatically and uses the SDK's
`product_code` and `JointLayout` to populate the original motor control, MIT,
motor configuration, system, and teaching views. Data collection writes four
motor fields per active joint. On 13/16-DOF layouts, joint controls use the
reported position limits. Teaching trajectories must match the connected joint
count. The device-reported `speed_limits_available` flag controls the speed-limit
editor.

On 16-DOF hands, run a trajectory for the index, middle, ring, or pinky finger
using duration or speed. Speed sets the planned duration from the selected
finger's position feedback. Use the individual joint controls for the thumb.

In Motor Control, MIT, and Joint Configuration, the four non-thumb groups run
from fingertip to palm, with abduction at the bottom. The index finger appears
as J11, J10, J9 on 16 DOF and M15, M14, M13, M12 on 21 DOF. The 16-DOF thumb
shows only its logical IDs, J12–J15, in ascending order.

Pass targets in ascending logical joint order to the SDK. For the index
finger, `move_finger(1, ...)` takes J9, J10, J11 on 16 DOF and J12, J13, J14,
J15 on 21 DOF. Whole-hand `move_to()` uses the same ascending order across
the full layout. Joint Configuration shows device-reported minimum and maximum positions in degrees as read-only values.

In **Motor Control**, select **Run Gesture Dance** on a 21-DOF hand or a
right-hand PB1 in MIT mode. The PB1 dance uses the four non-thumb fingers.
Select **Stop Dance** to interrupt the sequence. Check the software stop
status before resuming motion.

For an engineering unit with an unrecognized serial number, choose its known
hardware in Manual Connect. PB1 and PT1 are 16 DOF. DB1 and DT1 are 13 DOF.
The SDK rejects a manual selection that conflicts with the detected model.

The finger and whole-hand preset poses use the 21-DOF pose mapping.
Calibration, firmware maintenance and compact touch require hardware and
firmware support. The GUI disables these operations on 13/16-DOF devices
while their capability is unverified.

Panels:

- Connection / auto-detect
- Revo3 motor control
- Collision protection test controls in the Revo3 motor panel
- Revo3 motor configuration
- Revo3 touch sensor
- Data collection
- Teaching mode
- DFU
- System configuration

In trajectory mode, choose **Load gesture** and select Fist, Point, Victory V, or Open palm. This fills the target fields using the SDK without moving the hand. Review the angles and trajectory settings before selecting **Run All**.

## Collision Test Panel

The Revo3 motor panel exposes collision protection controls for hardware
testing. The GUI defaults to `Hybrid`, `SoftStop`, `debounce_time_ms=50`,
`max_cached_status_age_ms=80`, and `auto_clear_time_ms=1000`. Review the
position-error and current thresholds before enabling motion; the GUI defaults
differ from the SDK defaults.

Normal drag mode reduces motor monitoring to 10 Hz so control commands have
more bus time. When collision protection is enabled, the normal monitoring
frequency remains active so motor status stays fresh. A fresh firmware `Stall`
sample while a slider is held activates a yellow local guard and blocks that
drag until the slider is released. SDK-confirmed `collision_active` status is
shown in red. Configuration and polling run in background tasks; slow SDK or
transport calls are written to the application log.

## Install

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install './python[gui]'
```

On Windows PowerShell, create the environment with `py -3.10 -m venv .venv`
and activate it with `.venv\Scripts\Activate.ps1`.

## Run

After installation, `revo3-gui` works from any directory. Run `revo3-gui --check`
to check dependency imports without opening devices, then `revo3-gui --mock`
to verify the interface. The commands below remain available from the repository root.

```bash
python python/gui/main.py
python python/gui/main.py --modbus
python python/gui/main.py --mock
python python/gui/main.py --mock ut2
python python/gui/main.py --mock uf1
```

`--mock` is for GUI debugging without hardware. Use a canonical three-character product code such as `UB1`, `UT1`, `UT2`, `UF1`, `PB1`, `PT1`, `DB1`, or `DT1`.

| Mock option | Palm points | Simulated main-link data |
| --- | ---: | --- |
| `--mock UT1` / `--mock UT1-451` | 36 / 71 | Tips, pads and palm, 416 / 451 points |
| `--mock UT2` / `--mock UT2-323` | 118 / 53 | Tips, pads and palm, 388 / 323 points |
| `--mock UF1` | None | Force, torque and resultant force on five fingertips |
| `--mock UF2` | 71 | Fingertip force, torque and resultant force, plus 336 pad and palm points |
| `--mock UF3` | 71 | UF2 signals plus 48 points per tip, 576 points total |
| `--mock UV1` / `--mock UV2` | 71 | Pads and palm, 336 points |
| `--mock UV3` / `--mock UV4` | 118 | Pads and palm, 248 points |

Numeric suffixes select a mock layout only. Independent vision-tactile fingertips are excluded. UV5, UV6, PT1 and DT1 generate no mock main-link touch data. For connected devices, use the modules and counts returned by the SDK.

With a known hand side, the 118-point palm on UT2, UV3 and UV4 uses a mirrored left/right URDF projection. Labels #0–117 match the URDF IDs. Positions 31, 33 and 104 are estimated from adjacent points. The 53-point palm uses channel order.

The five UT2 tips and all five pads on UT2, UV3 and UV4 use unfolded diagrams based on the left and right URDFs. Each module starts at #0. Spacing is schematic. If the hand side is unknown, these modules and the 118-point palm use channel order. Each UF3 tip also shows 48 points in channel order.

The touch panel uses the SDK-provided `hand.touch.layout` to display available modules and signals without identifying the product again. If the layout is unavailable, it does not guess register mappings or physical coordinates.

If automatic detection is unavailable, select the actual product code in the layout selector and enter the verified point counts requested by the dialog. The SDK maps the product and sensor locations; no layout identifiers or module IDs are needed. Reconnect to run automatic detection again.

For `fingertip_force_torque`, the GUI shows force, torque, resultant force, status, and tare controls without a heatmap because the layout declares `point_count=0` and frames return `points=None`. The heatmap is shown only for fingertip force/torque layouts that declare point-array data.

## Known Touch Display Limitations

The touch panel sizes each chart from the module’s `point_count`. For UT1, UF2, UF3, UV1, and UV2, the 36-point palm uses the hand-side coordinate map. The 71-point palm and other arrays without a coordinate map show each channel number and value from left to right, then top to bottom. The grid does not indicate physical contact positions.

## Logs and Diagnostics

Choose **Help > Export Diagnostics...** to save a ZIP containing OS, Python and
dependency versions, cached connection/device labels, displayed FPS, and up to
three current-session log files (last 2 MiB each). Export runs in the background
and does not issue device commands. Wait for export to finish before closing.
The ZIP can contain device serial numbers, port names, and local paths from logs;
review it before sharing. It does not collect environment variables, firmware
images, or recorded sensor datasets.

If the GUI cannot start, run `revo3-gui --diagnostics support.zip` or
`python python/gui/main.py --diagnostics support.zip`. This offline
command works without GUI dependencies and exports environment metadata only.

GUI logs use `~/Library/Logs/BrainCo/Revo3` on macOS,
`%LOCALAPPDATA%/BrainCo/Revo3/logs` on Windows, and
`${XDG_STATE_HOME:-~/.local/state}/brainco/revo3/logs` on Linux.
Set `REVO3_LOG_DIR` to override the directory. Logs use UTC timestamps and rotate
at 2 MiB with two backups per session. Older sessions are retained; remove them
when no longer needed. Uncaught Python/worker exceptions and startup failures
are logged; native crashes and operating-system termination are not covered.

## Touch Sampling and Rendering

The status bar shows completed full State snapshots and touch reads in the last 1 second, in Hz, refreshed approximately every 200 ms. The first second after startup or reset fills the window. State snapshots contain positions, velocities, currents, and operating states; separate single-field calls are excluded. The GUI update rate counts data dispatches, not rendered frames. These rates differ from the SDK lifetime average `state_read_fps` and do not measure bus frame rates or firmware update rates. With a mock device, they count simulated data.

The GUI separates touch sampling from rendering. It keeps only the latest pending touch payload, dispatches visible charts at an approximately 16 ms interval (up to about 60 FPS), and refreshes numeric labels at a 100 ms interval. Hidden panels and hidden inner charts do not render incoming frames.

The touch sampling request depends on the detected layout and operating system:

| Touch layout | Platform | Sampling request |
|---|---|---|
| Fingertip force/torque layouts | Windows or Linux | Adaptive steps: `5`, `20`, `30`, `60`, `90`, and `120 Hz`; starts at `30 Hz` |
| Fingertip force/torque layouts | macOS | Maximum `5 Hz` |
| Other touch layouts | All supported platforms | Maximum `60 Hz` |

For adaptive sampling, the GUI evaluates completed reads every 5 seconds and waits at least 10 seconds between frequency changes. It raises the request when the measured rate reaches at least 90% of the current target without a new read error. It lowers the request when a read fails or the measured rate falls below 70% of the target.

`120 Hz` is a request ceiling, not a guaranteed device update rate. The displayed touch FPS counts completed subscription payloads. If a payload does not provide a firmware sequence number or acquisition timestamp, the GUI cannot use identical consecutive values to prove that the sensor produced distinct fresh samples. Transport, adapter, driver, firmware, payload size, and host load determine the achieved rate.

The SDK requests low-latency serial behavior on Windows and Linux. When the USB serial adapter driver exposes a latency-timer setting, configure it to `1 ms` before evaluating high-rate sampling. Use the touch FPS indicator to record the achieved rate and check the application log for adaptive frequency changes or read errors.

On Windows Modbus connections, the GUI identifies FTDI adapters from USB vendor ID `0x0403` or the serial-port manufacturer and product metadata. If an adaptive target of at least `60 Hz` remains below 70% of its target for the evaluation window, the GUI writes a one-time warning to the status bar and application log. The warning recommends checking **Device Manager > Ports > Port Settings > Advanced > Latency Timer**. It does not change the driver setting and does not identify the latency timer as the confirmed cause; transport and device limits can produce the same symptom.

Independent vision-tactile sensor channels, dedicated runtimes, force models,
and visualization tools are not part of the public Revo3 SDK examples.
