# USB waveform and dashboard verification

Implemented and tested on 22 December 2026 on this Linux Mint PC with the
connected FireBeetle 2 ESP32-C5 and SDP810-125Pa.

## Firmware and host checks

- PlatformIO USB build and upload succeeded, with esptool write verification.
- Application: 305,902 bytes flash, 19,384 bytes static RAM; queue/task memory is
  allocated separately at runtime.
- Prior v0.1 application/bootloader/partition images retained under
  `backups/bench-v0.1/`; the original full-flash backup remains available.
- Sensor CRC host checks pass.
- Ten Python tests pass, including an actual host-compiled C++ frame decoded in
  Python, malformed/fragmented-stream recovery, truncated recording detection,
  a known 0.2 Hz sine's frequency and PSD integral, gap/invalid-sample handling,
  FFT window changes, recording without snapshots, replay, and source ownership.

## Real USB and browser evaluation

The first browser-driven recording contained 71 blocks / **7,100 samples**:

| Measurement | Result |
| --- | --- |
| Invalid samples | 0 |
| Sequence gaps | 0 |
| Device queue drops | 0 |
| Device boots represented | 1 |
| Read-start intervals | 9.997–10.003 ms |
| Block-start intervals | 999.997–1000.003 ms |

A real Chromium browser connected through Panel, started/stopped recording,
rendered the default 60-second spectrum and waterfall, and replayed the recording
at 20× speed without JavaScript page errors. Recording continued while the browser
tab was closed. The command-line capture also passed a separate five-second
recording with no transport rejects or acquisition errors.

The final lifecycle check also passed after closing the tab for 30 seconds,
allowing Panel's unused session to expire. Recording continued, the complete file
replayed, and changing the FFT window and frequency preset worked without browser
page errors. Results are in `logs/lifecycle-validation.json` and
`logs/browser-check.json`.

Local evidence (ignored by Git):

- `logs/waveform-build.txt`, `logs/waveform-upload.txt`
- `logs/waveform-validation.json`, `logs/waveform-cli.json`
- `logs/browser-check.json`
- `logs/dashboard-live.png`, `logs/dashboard-replay.png`
- Raw `.infr` recordings and JSON metadata in `recordings/`

To repeat the longer browser/hardware test, start an idle dashboard, ensure the
sensor is connected and no other program owns USB, then run:

```bash
uv run python scripts/check_dashboard.py --hardware
```

It uses locally installed Google Chrome, records at least 65 seconds, closes the
tab for 30 seconds (beyond the configured Panel session-expiry interval), then
reopens the dashboard and tests replay and analysis controls. It intentionally
creates a recording; the explicit flag makes this a manual hardware check rather
than part of the routine test suite.

## Limits

These are short bench tests, not the planned ten-minute/24-hour acquisition
qualification. Timing is measured by the device clock, not an external reference.
Physical sensor disconnect/recovery, a sustained full firmware queue, USB cable
removal and long disk recordings still need dedicated fault/soak testing. Gap and
corruption behavior is covered with synthetic test frames. No Wi-Fi, OTA, MCP9808
or pneumatic calibration is included in this milestone.
