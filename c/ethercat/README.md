# Revo3 EtherCAT with SOEM or IgH

Use these standalone C++17 tools with an EtherCAT Revo3 hand. They share
the PDO codec, command handling and benchmark. Neither master requires the
Revo3 SDK shared library. Keep the sibling `common` and `platform` directories
when copying this example.

| Master | Build target | Interface |
| --- | --- | --- |
| SOEM 2.x | Linux or Windows x64 | Dedicated Ethernet adapter, one Revo3 at position 0 |
| [IgH 1.6.x](../platform/linux/revo3_ec/README.md) | Linux | IgH master 0, configured slave position |

## Build

From this directory, use CMake 3.16 or newer and an installed SOEM 2.x
package exporting the `soem` target. Set `soem_DIR` to the directory containing
`soemConfig.cmake`. SOEM is a separate dependency. Check its license before
redistributing linked binaries.

```sh
cmake -S . -B build -DREVO3_SOEM=ON -Dsoem_DIR=/opt/soem/cmake
cmake --build build
```

On Linux, add `-DREVO3_IGH=ON` to build both masters or enable only IgH.
Use `-DCMAKE_PREFIX_PATH=/path/to/igh` for a nonstandard IgH installation.
The [existing Makefile](../platform/linux/revo3_ec/Makefile) still builds
the IgH commands with their original names.

For Windows x64, install a compatible packet capture driver and use
matching x64 SOEM and packet capture libraries. Windows support is
experimental. For example, with Visual Studio and SOEM's capture headers:

```powershell
cmake -S . -B build-win -A x64 -DREVO3_SOEM=ON -Dsoem_DIR=C:/soem/cmake -DREVO3_PCAP_INCLUDE_DIR=C:/src/SOEM/oshw/win32/wpcap/Include
cmake --build build-win --config Release
$env:REVO3_SOEM_IFACE = '\Device\NPF_{ADAPTER-GUID}'
.\build-win\Release\revo3_soem_sdo.exe info
```

Replace the adapter name with the capture device name. With Npcap,
use WinPcap compatibility mode. Linux real-time scheduling options are
unavailable on Windows.

## Check the connection with SOEM

Use an isolated network with one hand. SOEM discovery changes bus state.
Release the adapter from any other master before starting SOEM. On Linux,
replace `enp7s0` with the dedicated interface and run one command at a time.

```sh
sudo env REVO3_SOEM_IFACE=enp7s0 ./build/revo3_soem_sdo info
sudo env REVO3_SOEM_IFACE=enp7s0 ./build/revo3_soem_monitor
```

The first command reads identity fields in PRE-OP. The monitor verifies
CoE assignments and individual mapping entries, reports the process image
sizes, then samples J0 position and touch packet metadata for about one
second in SAFE-OP. It sends idle process data and never requests OP.
An absent touch PDO yields zero touch words. If a descriptor fails, check
the reported index and subindex against the firmware and ESI. SOEM does
not rewrite assignments or guess the layout from byte counts.

## Cyclic operation

The following benchmark enters OP with zero gains. Secure the hand and
keep the motion area clear before entering OP.

```sh
sudo env REVO3_SOEM_IFACE=enp7s0 ./build/revo3_soem_benchmark --scenario motor --control none --duration 5 --frequency 500
```

For a comparison, release the adapter, configure IgH, then run
`./build/revo3_igh_benchmark` with the same arguments and hand. Record
the master, firmware, host, cycle rate, errors and timing distribution.
SOEM checks the AL state in addition to each process data exchange.

Use the [SDO, PDO and benchmark options](../platform/linux/revo3_ec/README.md)
with the corresponding `revo3_soem_*` or `revo3_igh_*` executable.
SDO writes can change settings or reset the hand. PDO commands, MIT plans
and closed-loop benchmarks can move it. Check the joint, raw target,
gains and device limits first. With SOEM:

- `--no-touch-pdo` skips decoding touch data. The physical assignment stays unchanged.
- `--dc` configures slave SYNC0 with assign activate `0x0300`. SYNC1 and
  host phase locking are unavailable.
- OP requires a full working counter of 3. A failed exchange or unexpected
  state invalidates control and triggers a best-effort idle output.
  Closing a mapped session requests PRE-OP. If communication fails, verify
  the device state before restarting. Idle delivery cannot be guaranteed
  after link loss.
