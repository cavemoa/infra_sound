# Wireless and OTA bench verification

Tested 22 December 2026 on the FireBeetle 2 ESP32-C5 / SDP810-125Pa, firmware
0.3.0, with the existing Linux Mint Panel dashboard.

## Completed on real hardware

- Bootstrapped the OTA-capable image using USB; esptool verified the flash.
- Joined the configured Wi-Fi network, resolved `infrasound-nply.local` to
  `192.168.68.62`, and read the HTTP health endpoint.
- Connected and recorded from the dashboard over TCP/Wi-Fi.
- Built and installed another image using `./scripts/pio run -e ota -t upload`.
  Authentication succeeded using the generated private OTA password.
- Verified a new boot identifier, a changed build timestamp, a switch from `app0`
  to `app1`, and `ESP_OTA_IMG_VALID` after the new image passed acquisition checks.
- Kept the dashboard recording open during OTA; it automatically reconnected.
  The resulting 74-block file contains both boot sessions. The spectrum resumed
  after a fresh continuous window. Browser verification reported no page errors.

OTA took **65.75 seconds** including reboot and verification on this link.
Sampling intentionally paused during the transfer. The app's initial startup
and association produced a few flagged timing outliers, including one I²C timeout
after the OTA reboot. Those frames remain marked invalid; they were not hidden
or interpolated. The initial dashboard connection also observed queue drops after
more than 60 seconds without a receiver, demonstrating the documented finite
buffer. These are separate from the stable-stream capture below.

## Stable Wi-Fi acquisition

A subsequent 60-second wall-clock capture received 81 blocks / 8,100 samples,
including queued history; 62 blocks were saved after recording began.

| Metric | Result |
| --- | --- |
| Invalid samples | 0 |
| Sensor CRC / I²C errors | 0 / 0 |
| Timing flags | 0 |
| Transport rejects / sequence gaps | 0 / 0 |
| Device queue drops | 0 |
| Device restarts during capture | 0 |
| Block intervals | 999.797–1000.203 ms |
| Sample intervals | 9.229–10.772 ms |

These are device-clock measurements. Wi-Fi scheduling introduces more short-term
jitter than the USB-only build; this capture stayed within the firmware's ±2 ms
sample interval tolerance. Longer qualification and calibration are still needed.

The build occupies 1,173,865 bytes of the 1,966,080-byte application slot and uses
58,988 bytes of static RAM. The health endpoint reported roughly 120 KB free heap
with services active, after the waveform queue and task were allocated.

## Automated checks and evidence

Twelve Python tests pass, including fragmented TCP delivery, reconnect after a
simulated node reboot while recording, and stopping during reconnect backoff.
Sensor CRC host tests and both PlatformIO build environments pass.

Local evidence (ignored by Git):

- `logs/wireless-build.txt`, `logs/wireless-build-ota.txt`
- `logs/wireless-upload-usb.txt`, `logs/wireless-ota-upload.txt`
- `logs/wireless-health-after-ota.json`
- `logs/wireless-browser-check.json`, `logs/dashboard-wireless.png`
- `logs/wireless-steady-capture.json`
- `recordings/20261222T001639-3f4166ba.infr` (across the OTA update)

The earlier v0.2 USB images are retained in `backups/bench-v0.2/`.

USB fallback also decoded six waveform blocks without CRC, transport or sequence
errors. Opening USB reset the board in this environment; two startup timing
outliers were flagged and the strict five-second capture correctly returned a
failure for timing. This was not counted as a clean steady-state capture. See
`logs/wireless-firmware-usb-check.json`.

## Not yet qualified

This milestone does not establish overnight stability, battery runtime, Internet
update security, deliberately bad-image rollback, power loss during flashing or
recovery from every sensor/bus fault. The implemented rollback gate was exercised
on a successful image; destructive/interrupted-update qualification is deferred.
UTC synchronization, MCP9808 and the LattePanda ingestion service remain separate
work. USB power was still connected during testing; waveform reception and the
OTA transfer used Wi-Fi, with no USB serial receiver open for those tests.
