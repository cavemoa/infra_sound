# Infrasound monitoring

Amateur environmental infrasound monitoring with a FireBeetle 2 ESP32-C5,
Sensirion SDP810-125Pa and a local HoloViz Panel dashboard. The LattePanda server
is a later milestone.

The firmware acquires 100 Hz pressure waveforms, validates sensor CRCs, retains
sample timing/quality and sends one-second binary blocks over USB or Wi-Fi. The dashboard
shows pressure, spectra and a waterfall, with local recording and replay.
Wi-Fi monitoring and local OTA updates are available. UTC synchronization,
MCP9808 readings and Internet/server integration remain later milestones.

## Open the dashboard

```bash
./scripts/dashboard
```

Visit <http://127.0.0.1:5006>, choose **Wi-Fi** with node address
`infrasound-nply.local` (currently `192.168.68.62`), and click **Connect**. USB remains
an alternative connection option. Start
recording if you want to retain the waveform. The default spectrum/waterfall needs
60 seconds of continuous valid data; a shorter FFT window is available for quick
checks. Disconnect before a USB flash. The Wi-Fi receiver can stay connected during OTA
and will reconnect after the node reboots. Recording
continues if you close the browser tab; stop recording explicitly when finished.

See [dashboard instructions](docs/dashboard.md) for analysis controls, recording,
replay and interpretation. `uv.lock` pins the dashboard dependencies; `uv` creates
its isolated `.venv` automatically. Firmware tools use PlatformIO's separate
managed environment.

## Build and flash firmware

Open this folder in VS Code with the PlatformIO extension. Ctrl+Shift+B builds;
VS Code's `Firmware:` tasks also provide upload and waveform capture. From a
terminal:

```bash
./scripts/pio run -e usb
./scripts/pio run -e usb -t upload
```

The platform is pinned to `platformio/espressif32@9.0.0`, using Arduino 4.0.0 /
ESP-IDF 6.1.1. See the [official release](https://github.com/platformio/platform-espressif32/releases/tag/v9.0.0).
`min_spiffs.csv` reserves two application slots on the 4 MB board. For wireless
updates, use the **Firmware: upload OTA** VS Code task or:

```bash
./scripts/pio run -e ota -t upload
```

See [wireless setup and OTA instructions](docs/wireless_node.md), including private
configuration, update gaps and USB recovery. OTA is password-protected and intended
for the trusted local network.

USB output is now binary; use the dashboard or waveform capture instead of a
plain serial monitor. The [wire protocol](docs/usb_protocol.md) is explicitly
versioned and includes both sensor quality and transport checksums.

## Bench wiring

| FireBeetle connection | SDP810 connection |
| --- | --- |
| `3V3_C` (enabled by GPIO0 HIGH) | VDD, pin 2 |
| GND | GND, pin 3 |
| GPIO9 / SDA | SDA, pin 4 |
| GPIO10 / SCL | SCL, pin 1 |

Check the sensor's pin-view diagram before wiring. Keep leads short; provide
I²C pull-ups to 3.3 V if the assembly lacks them, plus local 100 nF and 10 µF
supply decoupling. Pin assignments follow the
[DFRobot documentation](https://wiki.dfrobot.com/dfr1222/) and
[Sensirion datasheet](https://sensirion.com/file/datasheet_sdp800-d/).
The firmware keeps sensor power steady. Automatic power-cycle recovery is deferred
until the shared-bus wiring is verified. Reset after correcting sensor wiring.

## Linux serial access

The PlatformIO upload configuration uses this board's exact `/dev/serial/by-id`
identity. The dashboard lists only Espressif USB JTAG/serial devices. This avoids
the unrelated CNC mill on `/dev/ttyUSB0`. Close the dashboard connection and other
serial applications before using an uploader or command-line capture.

On this Mint PC, `jon` has been added to `dialout`. Log out fully and back in
for permanent access from VS Code. Until then, the temporary device ACL can be
restored after unplugging with:

```bash
sudo setfacl -m u:jon:rw /dev/ttyACM0
```

On a fresh installation use `sudo usermod -aG dialout "$USER"` and log out/in.
Never run PlatformIO or the dashboard as root. Opening USB can reset the board;
the dashboard detects new boot identifiers and starts a new analysis timeline.

## Checks and capture

```bash
./scripts/test-host
uv run pytest -q
uv run python -m bench.capture --seconds 60
```

The tests check sensor decoding, firmware/Python wire compatibility, malformed
frames, spectral scaling, missing data, and recording/replay. The capture command
saves raw frames in `recordings/` and a report in `logs/waveform-capture.json`.
See [dashboard verification](docs/dashboard_validation.md) for the real hardware
and browser results. The original [bring-up record](docs/bringup.md) describes
v0.1's summary-only firmware and is retained as historical evidence.

## Project documents

- [Original concept](infrasound_project_concept.md)
- [Original phased plan](firebeetle_node_setup_plan.md)
- [Design review](docs/design_review.md)
- [Dashboard guide](docs/dashboard.md)
- [Waveform protocol](docs/usb_protocol.md)
- [Wireless node and OTA](docs/wireless_node.md)
- [Wireless verification](docs/wireless_validation.md)

Build products, recordings, flash backups, logs and credentials are excluded
from Git. Hosting/remotes are managed separately from local acquisition.
