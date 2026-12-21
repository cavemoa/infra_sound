# Project Note: Distributed Environmental Infrasound Monitoring System

## 1. Project Concept & Goals

Build a low-cost, high-sensitivity environmental infrasound monitoring system (**0.02–20 Hz**) capable of detecting ocean microbaroms (~0.2 Hz), distant weather fronts, thunder, bolides, earthquakes, and local tonal/machinery sources.

* **Primary Node:** New Plymouth, NZ (`NPLY`).
* **Expansion & Collaboration:** Designed to scale cleanly to additional remote nodes—starting with a partner station in Takaka, NZ (`TAKA`, ~225 km baseline across the South Taranaki Bight). Across this baseline, stations will support instant local-vs-regional event verification (±11-minute acoustic transit window), Tasman Sea microbarom power-envelope tracking, and impulsive arrival-time (TDOA) comparisons.

---

## 2. System Architecture Overview

| Layer | Component | Role |
| --- | --- | --- |
| **Acoustic Front-End** | 150 × 300 mm Acrylic Cavity + Porous Hose Rosette | Pneumatic high-pass reference (~0.015–0.02 Hz cutoff) + spatial wind-noise rejection. |
| **Sensor Node** | FireBeetle 2 ESP32-C5 + SDP810-125Pa + MCP9808 | Deterministic 100 Hz edge logger, CRC-8 validation, 1-sec binary framing, HTTPS push. |
| **Network Bridge** | Tailscale Funnel (`:8443`) & Tailscale Serve (`:443`) | Public token-auth ingest for remote ESP32s; private Tailnet-only access for the Web UI. |
| **Backend Server** | LattePanda 2 Alpha 864s (Ubuntu/Debian + M.2 NVMe) | Decoupled FastAPI ingest & UI services, Redis live bus, periodic `ssqueezepy` batch worker. |
| **Data Storage** | SDS MiniSEED Archive (ObsPy) + PostgreSQL/TimescaleDB | Steim2-compressed waveforms on disk; station metadata, 1-min trends, and events in DB. |

---

## 3. Hardware Design (Sensor Node)

### 3.1 Acoustic Cavity & Thermal Control

* **Pressure Sensor:** **Sensirion SDP810-125Pa** (I2C `0x25`, ±125 Pa range, <0.01 Pa floor, 2000 Hz internal sampling, scale factor `240` counts/Pa). Its internal thermal mass-flow channel acts as the cavity's built-in slow pressure leak—no external capillary tube is required.
* **Reference Chamber:** **150 mm ID × 300 mm long** acrylic tube (~5.3 L) with O-ring sealed **aluminium end caps**. Keeping the full 300 mm length preserves factory-square seals and pushes the low-frequency cutoff down to **~0.015–0.02 Hz** ($\tau \approx 8\text{–}12\text{ s}$ with mesh).
* **Isothermal Packing:** Loosely pack **1.0–2.0 m²** (~140–300 g) of crinkled/pleated **aluminium fly screen mesh** inside the tube (3–8 mm air gaps) to suppress internal convection and increase effective acoustic volume by ~30–40%. Leave a 10–15 mm open pocket in front of the bulkhead port.
* **External Sensor Mounting:** Mount the SDP810 **outside** the aluminium end cap (under the outer insulation) connected via a straight **5 mm brass barbed bulkhead fitting** and ~5 cm of thick-walled silicone tubing. This prevents sensor self-heating inside the chamber and eliminates leaky wire pass-throughs.
* **Exterior Insulation:** Enclose the entire cavity, aluminium caps, and sensor body in a **draft-proof outer box or 25 L chilly bin** packed with **1 layer of 140 mm R3.2 polyester** (or rigid foil-faced PIR/XPS foam). For extra thermal lag, place thermal mass (e.g., sealed water bottles or bricks) against the outside of the aluminium caps inside the insulation.
* **Thermal Drift Monitor:** Bond an **MCP9808** I2C temperature sensor (`0x18`) to the *outside* of one aluminium end cap beneath the insulation to log thermal trends and flag drift artifacts in TimescaleDB (not for real-time waveform subtraction).
* **Wind-Noise Filter & Placement:** Deploy outdoors away from buildings in a sheltered, vegetated spot. Route the sensor's open sensing port through a downward condensation drip loop (with loose insect mesh) to a **porous rubber weeping-hose rosette** (4–6 equal arms, ~5–6 m each) or a semi-porous fabric wind dome.

### 3.2 Edge Electronics

* **Microcontroller:** **DFRobot FireBeetle 2 ESP32-C5** (single-core 240 MHz RISC-V, Wi-Fi 6).
* **Power Recovery & Noise Control:**
* Wire SDP810 `VDD` to the FireBeetle's controllable `3V3_C` rail (**GPIO 0**) so firmware can automatically power-cycle the sensor on I2C hangs.
* Solder **100 nF ceramic + 10 µF** decoupling capacitors directly across the SDP810 `VDD`/`GND` pins to absorb Wi-Fi TX current spikes.
* Keep I2C leads **under 20 cm** (run at 400 kHz, or drop to 100 kHz if needed when sharing the bus with the MCP9808).



---

## 4. Edge Firmware (FireBeetle 2 ESP32-C5)

* **Toolchain:** VS Code + **PlatformIO** on **Linux Mint** (`board = dfrobot_firebeetle2_esp32c5`, `min_spiffs.csv` partition scheme).
* **OTA Strategy:** Initial flash over USB, then local **ArduinoOTA** for bench iteration and pull-based **HTTPS OTA** from the LattePanda for remote sites. Pause `SensorTask` in `ArduinoOTA.onStart()` and enable `CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=1`, marking firmware valid only after Wi-Fi, sensor init, and the first successful server POST succeed.
* **Single-Core FreeRTOS Split:**
* `SensorTask` (High Priority): Uses `vTaskDelayUntil()` at **100 Hz** to poll the SDP810 in continuous *Average till read* mode (`0x3615`) for hardware anti-aliasing, verifies Sensirion **CRC-8** (`0x31`), polls the MCP9808 at 1 Hz, and pushes completed 1-second blocks to a 30–60 second RAM queue.
* `NetworkTask` (Normal Priority): Maintains Wi-Fi, syncs UTC via NTP (`nz.pool.ntp.org`), drains the queue via authenticated HTTPS POST, and services OTA.


* **Binary Payload (`InfrasoundBlock`, ~220 bytes/sec):** Fixed packed struct containing magic header (`INFR`), `station_id`, rolling `sequence`, UTC `timestamp_ms`, raw SDP810 & MCP9808 temperatures, `crc_errors`, status `flags` (NTP lock, sensor reset), and 100 raw `int16_t` pressure counts.
* **Data Volume:** ~18 MB/day raw binary (~6–9 MB/day Steim2-compressed MiniSEED; ~2.2–3.3 GB/year per sensor).

---

## 5. Server Software & Storage (LattePanda 2 Alpha 864s)

* **OS & Storage:** Ubuntu Server / Debian Linux. Mount a dedicated **M.2 NVMe SSD** at `/mnt/data` (with `noatime`) for all MiniSEED files and PostgreSQL data, protecting the soldered 64 GB eMMC from 24/7 write wear.
* **Tailscale Routing:**
* `tailscale funnel --bg --https=8443 [http://127.0.0.1:8001](http://127.0.0.1:8001)` (public HTTPS ingest, protected by `Authorization: Bearer <TOKEN>`).
* `tailscale serve --bg --https=443 [http://127.0.0.1:8000](http://127.0.0.1:8000)` (private Tailnet-only Web UI).


* **Decoupled `systemd` Services:**
1. **`infrasound-ingest` (FastAPI, `:8001`):** Validates Bearer tokens and pushes raw blocks to an `asyncio.Queue` (returning `202 Accepted` immediately). Background workers unpack blocks, publish live 1-sec frames to local **Redis Pub/Sub**, archive 60-sec Steim2-compressed **MiniSEED** traces via **ObsPy** into an **SDS** directory tree (`/mnt/data/sds/YEAR/NET/STA/BDF.D/...`), write 1-minute summaries (0.12–0.33 Hz microbarom RMS, broadband wind RMS, temperatures, spectral entropy/centroid/crest factor) to **PostgreSQL + TimescaleDB**, and run continuous 1–10 Hz **STA/LTA** + cross-station coincidence triggers.
2. **`infrasound-ui` (FastAPI, `:8000`):** Serves the single-page HTML5 Canvas web app, pipes live Redis frames over WebSockets (`/ws/live/{station}`), queries TimescaleDB for multi-day `NPLY` vs. `TAKA` overlays, and slices historical SDS MiniSEED windows on demand.
3. **`infrasound-ssq.timer` (Periodic Batch Worker, `Nice=15`):** Runs every 10–15 minutes on overlapping MiniSEED slices (e.g., 12-min window with 1-min padding cropped off), decimates to 50 Hz (or 10 Hz for hourly low-band passes), and runs **`ssqueezepy` Synchrosqueezed CWT** to extract drifting instantaneous frequency ridges into TimescaleDB and pre-render scalogram tiles.


* **Browser-Side Live DSP:** Dual-band FFT (decimated 0.02–2 Hz + full-rate 1–25 Hz), Hann/Blackman-Harris windowing, log frequency axis, dB scaling, toggleable rolling-median background whitening (to flatten $1/f$ atmospheric noise), and Inferno/Magma colormap.

---

## 6. Commissioning & Verification Plan

1. **Cavity Seal Test (Sensor Disconnected):** Clamp the aluminium end caps, apply gentle lung/syringe pressure (~10–15 cm water column on a U-tube manometer—never compressed air), and confirm <2 mm drop over 10 minutes.
2. **Cutoff Calibration ($\tau$):** Connect the SDP810, run a door/extractor-fan pressure step test (empty vs. packed with aluminium mesh), verify the expected ~30–40% jump in $\tau$, and record $f_c = 1 / (2\pi\tau)$ in the `stations` table.
3. **Edge Bench Check:** Confirm `timestamp_ms` increments by `1000 ± 2 ms`, quiet-room baseline stays within ±0.04 Pa, and `ArduinoOTA` pauses polling and recovers cleanly.
4. **Server Isolation Check:** Verify `infrasound-ui` restarts cause zero dropped sequence numbers in `infrasound-ingest`, and validate generated SDS files with `obspy.read()`.