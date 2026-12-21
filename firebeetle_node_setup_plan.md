This project plan breaks down the FireBeetle 2 ESP32-C5 firmware into six incremental phases on your **Linux Mint** machine, allowing you to validate each layer on the bench before sealing the sensor into the cavity.

## High-Level Roadmap

| Phase | Milestone | Primary Verification Goal |
| --- | --- | --- |
| **1. Environment** | Linux Mint + PlatformIO + Git | Flash a basic sketch over USB and read Serial output. |
| **2. Sensor Bring-Up** | SDP810-125Pa + MCP9808 on I2C | Confirm `0x25` & `0x18` addresses, CRC-8 passes, clean baseline. |
| **3. 100 Hz Core** | FreeRTOS `SensorTask` + Binary Queue | Verify `1000 ± 2 ms` block cadence with zero dropped samples. |
| **4. Networking** | Wi-Fi + NTP + Local Mock Ingest | Stream 220-byte `InfrasoundBlock` POSTs to a local Mint test script. |
| **5. Reliability** | ArduinoOTA + Rollback + Watchdog | Flash wirelessly while streaming; simulate I2C hang recovery. |
| **6. Integration** | Cavity Calibration + LattePanda Link | Measure $\tau$ on the 300 mm cavity; pass 24-hour soak test. |

---

## Phase 1: Linux Mint & PlatformIO Setup

1. **Configure USB serial permissions:** Add your user to the `dialout` group (`sudo usermod -aG dialout $USER`) and log out/in so PlatformIO can access `/dev/ttyACM0` or `/dev/ttyUSB0` without `sudo`.
2. **Initialize workspace:** Install VS Code and the PlatformIO extension, create a new Git repository (`infrasound-node`), and structure folders (`src/`, `include/`, `test/`).
3. **Configure `platformio.ini`:** Set `board = dfrobot_firebeetle2_esp32c5`, `framework = arduino`, `board_build.partitions = min_spiffs.csv`, and define separate `[env:usb]` and `[env:ota]` targets.
4. **Baseline smoke test:** Flash a minimal sketch that toggles `GPIO 0` (`3V3_C`) and prints chip info over Serial (`115200` baud).

---

## Phase 2: I2C Hardware Bring-Up & Sensor Validation

1. **Bench wiring:** Wire the SDP810-125Pa (`VDD` to `3V3_C`, 100 nF + 10 µF decoupling caps across `VDD`/`GND`) and the MCP9808 on the shared I2C bus (leads < 20 cm).
2. **Bus scan:** Run a quick I2C scanner sketch to confirm both `0x25` (SDP810) and `0x18` (MCP9808) respond cleanly at **400 kHz** (drop to **100 kHz** if any bus errors appear).
3. **Implement SDP810 driver (`include/sdp810.h`):**
* Wait 25 ms after powering `3V3_C`, then issue `0x3615` (*Continuous Measurement — Average till read*).
* Read 6 bytes per poll and validate Sensirion **CRC-8** (`0x31` poly, `0xFF` init).
* Confirm scale factor (`240` counts/Pa) on the first 9-byte read.


4. **Implement MCP9808 driver:** Poll once per second at `0.0625 °C` resolution.
5. **Exit criteria:** Serial monitor shows steady quiet-room pressure within ±0.04 Pa (±10 counts), zero CRC errors, and accurate room temperature.

---

## Phase 3: Deterministic 100 Hz Acquisition & Binary Framing

1. **Define `InfrasoundBlock` (`include/protocol.h`):** Create the packed `220-byte` struct (`magic = 0x494E4652`, `station_id`, `sequence`, `timestamp_ms`, SDP810 & MCP9808 temps, `crc_errors`, `flags`, `samples[100]`).
2. **Build `SensorTask` (Priority 3):**
* Drive polling with `vTaskDelayUntil()` at an exact **10 ms** period.
* On CRC failure, hold the previous valid sample and increment `crc_errors`.
* On sample `0` of each block, capture the current UTC millisecond timestamp.


3. **Add FreeRTOS Queue:** Allocate a 30–60 block queue (~13 KB SRAM) to decouple acquisition from Wi-Fi latency.
4. **Exit criteria:** Log block headers over Serial for 10 minutes; verify `sequence` increments without gaps and block timestamps step by `1000 ± 2 ms`.

---

## Phase 4: Networking, NTP & Local Mock Ingest

1. **Secrets management:** Store Wi-Fi credentials, `STATION_TOKEN`, and server URL in a git-ignored `include/secrets.h`.
2. **Build `NetworkTask` (Priority 1):**
* Connect to Wi-Fi and sync UTC via `configTime(0, 0, "nz.pool.ntp.org", "pool.ntp.org")`.
* Keep `flags` Bit 0 cleared until NTP sync completes.
* Drain the FreeRTOS queue and POST raw 220-byte `application/octet-stream` payloads with `Authorization: Bearer <TOKEN>`.


3. **Test locally on Linux Mint:** Run a 20-line Python script on your Mint PC that accepts the POSTs, unpacks the 220-byte struct with `struct.unpack("<IHHqhBB100h", body)`, and prints live sequence numbers and Pascals.
4. **Dropout test:** Briefly disconnect Wi-Fi for 30 seconds, reconnect, and verify the FireBeetle flushes the buffered queue to your Mint PC with zero lost sequence numbers.

---

## Phase 5: OTA Updates & Field Reliability

1. **Integrate `ArduinoOTA`:**
* In `ArduinoOTA.onStart()`, suspend `SensorTask` (`vTaskSuspend`) so flash writes cannot stall the I2C bus.
* Verify flashing via `pio run -e ota -t upload` from Linux Mint while the node is actively streaming.


2. **Enable automatic rollback:** Add `-DCONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=1` in `platformio.ini` and call `esp_ota_mark_app_valid_cancel_rollback()` only after Wi-Fi connects, the SDP810 initializes, and the first HTTP `202` is received.
3. **Add fault recovery:**
* Attach a **15-second Task Watchdog Timer** to `SensorTask`.
* If 5 consecutive I2C/CRC errors occur, pull `GPIO 0` (`3V3_C`) `LOW` for 100 ms, restore power, re-send `0x3615`, and set `flags` Bit 1.


4. **Optional wireless debug:** Add a lightweight Telnet logger (or UDP syslog to your Mint PC) so you can inspect debug messages after removing the USB cable.

---

## Phase 6: Cavity Calibration & LattePanda Integration

1. **Connect to the 300 mm cavity:** Attach the SDP810 to the bulkhead barb, bond the MCP9808 to the exterior of the aluminium end cap, and wrap in insulation.
2. **Step-response calibration:** Stream 60 seconds of data to your Mint PC while triggering a door/extractor-fan pressure step; calculate the cavity's exact time constant ($\tau$) and cutoff ($f_c = 1 / 2\pi\tau$).
3. **Switch endpoint to LattePanda:** Update `secrets.h` to point to `https://<lattepanda>.<tailnet>.ts.net:8443/api/v1/ingest` and flash over OTA.
4. **24-hour soak test:** Verify continuous uptime, zero sequence gaps, stable `telemetry_1m` rows in TimescaleDB, and valid Steim2 MiniSEED files in `/mnt/data/sds`.