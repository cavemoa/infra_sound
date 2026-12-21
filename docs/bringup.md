# Development environment and bench record

Date: 22 December 2026, Linux Mint 22.3, workspace
`/home/jon/code/infra_sound`.

## Installed and configured

- Existing VS Code PlatformIO extension 3.3.4 and its isolated Core 6.2.0 verified.
- Official Espressif32 platform 9.0.0 installed and pinned in `platformio.ini`.
- Arduino 4.0.0, C5 libraries 4.0.0, ESP-IDF 6.1.1 and RISC-V GCC 15.2.0 installed.
- Local Git repository initialized on `main`; no remote configured.
- Build/upload/monitor VS Code tasks and a CLI wrapper added.
- Build artifacts, credentials, captures and flash backups ignored by Git.
- Permanent `dialout` membership added by the user; temporary serial ACL verified.

The build uses 18,616 bytes of static RAM and 308,028 bytes of application flash
according to PlatformIO's size report. These figures exclude dynamic task/queue
allocation. The application slot is 1,966,080 bytes.

## Hardware and upload

Esptool identified ESP32-C5 revision 1.0 with 4 MB flash. The exact USB by-ID path
in `platformio.ini` targets this board; `/dev/ttyUSB0` belongs to a CNC mill and
was not used. PlatformIO did not resolve a wildcard by-ID upload path, so it was
replaced with the exact path and the normal upload command then succeeded.

Before flashing, the entire original flash was saved locally:

`backups/firebeetle-before-bringup-2026-12-22.bin` (4,194,304 bytes)

SHA-256: `f213cb23846c09170d0a3afcd3ae39d7077d4672664e6bd61acd5e5541ebd88e`

The backup is intentionally untracked. Upload completed with esptool verification
of the written image. See local `logs/upload.txt` and `logs/flash-backup.txt`.

Startup confirmed GPIO9/GPIO10 I²C at 400 kHz, sensor address `0x25`, and a
CRC-validated scale of 240 counts/Pa. No MCP9808 address was detected. The firmware
is still running and can be viewed with `./scripts/pio device monitor -e usb`.
That standard monitor command was also tested successfully and then closed.
Opening it reset the board in this environment despite inactive DTR/RTS settings;
the sensor initialized successfully again. Do not assume monitor attachment is
transparent to an ongoing recording.

## Known startup message

The SDK logs `Failed to allocate dummy cacheline for PSRAM memory barrier!`
before `setup()`. Acquisition starts normally. Espressif identifies this message
with an early-boot C5 silicon workaround in
[issue 12587](https://github.com/espressif/arduino-esp32/issues/12587), and a
maintainer distinguishes it from an unrelated application failure on a board
without PSRAM in [issue 13086](https://github.com/espressif/arduino-esp32/issues/13086).
This firmware does not request PSRAM. The message has been retained, not hidden
with a logging override. Continue to watch for actual resets/memory failures
during later network and soak testing.

## Scope of verification

The 60-second capture (`logs/bench-first.txt` and `.json`) passed:

| Metric | Observed |
| --- | --- |
| Summaries / valid samples | 60 / 6,000 |
| CRC errors / I²C errors | 0 / 0 |
| Task overruns / summary gaps | 0 / 0 |
| Block start intervals | 999.997–1000.003 ms |
| Individual read-start intervals | 9.997–10.002 ms |
| Pressure extrema | −0.066667 to +0.062500 Pa |
| Sensor temperature, first / last summary | 23.175 / 23.520 °C |

Pressure extrema include ambient transients and startup behavior; this was not
a controlled acoustic/noise measurement.

The host CRC/decoding tests pass, the firmware compiles, and the USB flash and
real-sensor capture are verified. The bench test uses the device's monotonic
clock and does not measure its drift against an external reference. It is not
a 24-hour soak, calibrated infrasound sensitivity test, or validation under
Wi-Fi/HTTPS load. Full waveform framing/buffering, MCP9808, UTC, networking,
OTA and server deployment remain subsequent phases.
