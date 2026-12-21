# Infrasound monitoring

Amateur environmental infrasound monitoring, starting with a FireBeetle 2
ESP32-C5 and Sensirion SDP810-125Pa. The LattePanda server is a later milestone.

This repository currently provides the development environment and USB bench
firmware: 100 Hz pressure reads with CRC validation and one-second diagnostic
summaries. It does not yet archive waveforms, synchronize UTC, connect to Wi-Fi,
read the MCP9808, or perform OTA updates.

## Build and run

Open this folder in VS Code with the PlatformIO extension. Use the supplied
`Firmware:` tasks (Ctrl+Shift+B builds), PlatformIO's project tasks, or:

```bash
./scripts/pio run -e usb
./scripts/pio run -e usb -t upload
./scripts/pio device monitor -e usb
```

Close any serial monitor before uploading or capturing. Exit the monitor with
Ctrl+C. The wrapper uses the Core installed by VS Code; no system-wide pip
installation or separate Python environment is needed for firmware development.
PlatformIO manages its own isolated Python environment and compiler packages.

The platform is pinned to `platformio/espressif32@9.0.0`, supporting this board
with Arduino 4.0.0 / ESP-IDF 6.1.1. See the
[official release](https://github.com/platformio/platform-espressif32/releases/tag/v9.0.0).
`min_spiffs.csv` reserves two application slots on the 4 MB board; their presence
alone does not enable OTA or rollback. There is deliberately no OTA upload target
until the firmware implements and tests OTA.

## Bench wiring

| FireBeetle connection | SDP810 connection |
| --- | --- |
| `3V3_C` (enabled by GPIO0 HIGH) | VDD, pin 2 |
| GND | GND, pin 3 |
| GPIO9 / SDA | SDA, pin 4 |
| GPIO10 / SCL | SCL, pin 1 |

Check the sensor's pin-view diagram before wiring. Keep leads short; provide
I²C pull-ups to 3.3 V if the assembly does not already have them, plus local
100 nF and 10 µF supply decoupling. Pin assignments follow the
[DFRobot board documentation](https://wiki.dfrobot.com/dfr1222/) and
[Sensirion datasheet](https://sensirion.com/file/datasheet_sdp800-d/).
The firmware keeps sensor power on continuously. It does not blink GPIO0 or
attempt power-cycle recovery while the shared-bus wiring is unverified.

## Linux serial access

The upload/monitor port uses this board's USB identity under `/dev/serial/by-id`.
This prevents accidentally selecting another serial device, including the CNC
mill currently on `/dev/ttyUSB0`. Override explicitly with `--upload-port` or
the monitor's `--port` option for another board. PlatformIO's upload autodetection
does not resolve a wildcard in this by-ID path, so the configuration uses the
exact identity. The capture script resolves its own wildcard and requires a
single match.

On this Mint PC, `jon` has been added to `dialout`. Log out fully and back in
for permanent access from VS Code. A temporary ACL was applied to `/dev/ttyACM0`
for this session; unplugging the board can remove it. Until the new login:

```bash
sudo setfacl -m u:jon:rw /dev/ttyACM0
```

For a fresh Linux installation, first use `sudo usermod -aG dialout "$USER"`
and log out/in. Never run PlatformIO as root.

## Verification

```bash
./scripts/test-host
~/.platformio/penv/bin/python scripts/capture_serial.py --seconds 60 --output logs/bench.txt
```

The host check exercises the datasheet CRC vector, corrupted words and signed
decoding. Capture uses PlatformIO's existing `pyserial`, saves serial text and a
JSON summary, and returns failure on missing summaries, sequence gaps, bad reads,
missed deadlines, or block cadence outside 1000 ± 2 ms. It does not assert a
universal pressure/noise threshold or establish long-term clock accuracy.

Startup should identify the chip, discover I²C `0x25`, and confirm `240`
counts/Pa. Each CSV row describes 100 attempted reads. `start_us` is monotonic
uptime, not UTC; the first `block_dt_us` is zero. Error counts are per row;
invalid samples are excluded from statistics. `stddev_pa` is within-block AC
variation, not a calibrated sensor noise floor. Missing MCP9808 hardware is fine.
An address at `0x18` is reported only as a candidate, not positively identified.

A dedicated priority-3 task polls the sensor; USB printing happens in the lower
priority Arduino loop. Only the latest summary is queued, so this diagnostic
build can lose summaries if the host stalls. It is not the planned 30–60 second
waveform queue. Task overruns are reported and do not cause catch-up bursts.
Reset after correcting startup wiring errors; automatic recovery is deferred.

## Project documents

- [Original concept](infrasound_project_concept.md)
- [Original phased plan](firebeetle_node_setup_plan.md)
- [Review and implementation decisions](docs/design_review.md)
- [Environment and bench results](docs/bringup.md)

Build products, flash backups, logs and credentials are excluded from Git.
The repository is local; no hosting service or remote is configured.
