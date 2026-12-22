# Panel bench dashboard

## Start on this Linux PC

```bash
./scripts/dashboard
```

Open <http://127.0.0.1:5006>. Add `--show` to open the browser automatically or
`--port 5007` to use another port. Stop the foreground server with Ctrl+C.
The server binds only to the local loopback address. Select Wi-Fi (`infrasound-nply.local`) or USB. One server owns one sensor;
multiple tabs share that source and recording. Closing a tab does not stop
acquisition. Disconnect before a USB flash. During OTA, the Wi-Fi receiver reconnects automatically
and keeps recording open; see [wireless instructions](wireless_node.md).

The launcher uses `uv run --locked`; `uv.lock` pins the Python dependencies in
`.venv`, independently of PlatformIO's environment. `uv sync` installs development
checks too. The UI uses HoloViz Panel and Bokeh with NumPy for spectral analysis.

## Live evaluation

1. Choose Wi-Fi and enter the node hostname/IP, or choose USB and select the
   Espressif device, then click **Connect**. The unrelated CNC serial
   device is intentionally excluded. Close other serial applications first.
2. Watch pressure, sensor temperature, sample counts and acquisition diagnostics.
3. Click **Start recording** to save complete waveform frames in `recordings/`.
   Click **Stop recording** to finish. Filenames use host UTC and a unique suffix.
4. Allow 60 seconds of continuous valid samples for the default spectrum. The
   waterfall adds a row each second; initially the historical area is blank.
5. Use the **Microbaroms** preset to focus on 0.02–2 Hz, or the broadband preset
   for 0.02–20 Hz. Adjust the colour range to reveal weak variation.

The pressure plot displays the selected recent history using measured sample
read-start times. Invalid samples and gaps break the line. The spectra use a
mean-removed periodic Hann window, with one-sided power spectral density in
**dB re 1 Pa²/Hz**. This is not dB SPL referenced to 20 µPa. A 60-second window
has 0.0167 Hz bin spacing; bin spacing is not the full spectral resolving power
of the window. For 0.02 Hz, use several-minute windows and allow warm-up time.

One-second FFT hops overlap heavily; adjacent waterfall rows are not independent
measurements. Any invalid block, sequence gap or excessive timing interval
restarts the continuous-window requirement. Missing data and warm-up appear as
blank waterfall cells. A device reboot clears the analysis timeline. Spectrum
controls do not change acquisition, recorded samples or the sensor's filtering.

Up to ten minutes of waveform/waterfall history are held in memory. Recordings
continue to disk without a time limit until stopped or a disk error occurs.
Monitor disk space for long captures: raw frames use roughly 64 MB/day. There is
no live connection to the future LattePanda server and no pneumatic response
correction, UTC lock, or calibrated infrasound noise-floor claim.

## Replay

Disconnect the live source, refresh the recordings list, select a file and
click **Replay recording**. Real-time, 5× and 20× playback are available. Replay
uses the same decoder and analysis as live data, preserving device-time gaps.
The replay speed changes wall-clock playback only. Replay does not create a
second recording. Results remain visible when playback completes.

Files may also be inspected from Python:

```python
from bench.protocol import iter_recording

for block in iter_recording("recordings/example.infr"):
    pressure_pa = block.pressure  # invalid samples are NaN
    device_time_us = block.times_us
```

## Checks and command-line capture

```bash
./scripts/test-host
uv run pytest -q
./scripts/pio run -e usb
uv run python -m bench.capture --seconds 60
```

The capture command requires the dashboard to be disconnected. It writes a
recording and `logs/waveform-capture.json`, returning failure on bad samples,
gaps, queue drops, transport errors or unacceptable block timing. The old
`scripts/capture_serial.py` entry point now invokes this waveform capture; run it
with `uv run python`, not PlatformIO's Python. Its report option is `--report`.
The old plain-text serial monitor cannot display the binary stream meaningfully.

If the app says it is waiting for valid frames, confirm the new firmware was
flashed, close other serial tools, check power and I²C wiring, and reset the
board. A sensor disconnected during sampling produces invalid samples; after
reconnecting it, reset the board to reinitialize continuous measurement. General
automatic sensor recovery remains a later firmware milestone.

Implementation references:
[Panel periodic callbacks](https://panel.holoviz.org/how_to/callbacks/periodic.html),
[Bokeh plotting](https://docs.bokeh.org/en/latest/docs/reference/plotting/figure.html).
See [the wire format](usb_protocol.md) for exact data and validity semantics.
