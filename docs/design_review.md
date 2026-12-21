# Concept and setup-plan review

Reviewed 22 December 2026. The phased approach is appropriate: prove the USB
toolchain and sensor first, then acquisition/framing, network reliability and
finally the pneumatic system and server. The original documents remain intact;
this note records corrections to apply before each later phase.

## Environment and sensor bring-up

The exact board ID is now supported by official PlatformIO Espressif32 9.0.0;
pin it rather than assuming whichever platform is installed supports C5.
[PlatformIO release notes](https://github.com/platformio/platform-espressif32/releases/tag/v9.0.0)
confirm Arduino 4.0.0 and IDF 6.1.1. The 4 MB board profile and `min_spiffs.csv`
are the starting configuration; inspect detected flash size before uploading.

Use GPIO9/SDA, GPIO10/SCL and GPIO0 HIGH for `3V3_C`, as documented by
[DFRobot](https://wiki.dfrobot.com/dfr1222/). Keep the sensor supply stable during
the smoke test; toggling this rail repeatedly prevents meaningful measurement.
Before adding recovery, check pull-up power domains: external pull-ups to an
always-on rail can back-power an unpowered sensor. Coordinate recovery of every
device sharing the bus and switchable rail.

SDP810 startup needs a power-up wait, a stop command after MCU-only resets,
then continuous-mode initialization and settling. Validate all returned words,
including the initial scale factor, before converting. Detect the MCP9808 later
by its device/manufacturer IDs, not address alone.

The sensor's published zero-point accuracy is 0.08 Pa and repeatability 0.04 Pa;
these are different from resolution or spectral noise density. A ±0.04 Pa
instantaneous baseline is therefore not a universal acceptance criterion.
[Sensirion datasheet](https://sensirion.com/file/datasheet_sdp800-d/)

## Sampling and signal integrity

Average-till-read reduces aliasing but does not establish sufficient rejection
for this application. A 10 ms boxcar has limited stop-band attenuation; quantify
out-of-band interference before calling the 0.02–20 Hz waveform calibrated.
Consider faster acquisition plus a specified low-pass/decimator if needed.

Validate individual sample intervals as well as block cadence. Use a monotonic
clock for scheduling; map it to UTC separately so NTP corrections do not alter
the sampling schedule. Record clock quality and resynchronization events.
Define sample time consistently with the sensor's integration interval.

Do not silently replace invalid samples with the previous value in scientific
data. Preserve validity per sample (for example a bitmap) and distinguish CRC
failures, bus errors, missed deadlines, resets and queue overflow. Interpolation
may be useful for display but needs explicit provenance in archived waveforms.
Check the actual FreeRTOS tick frequency; a nominal 10 ms delay is not by itself
a demonstration of deterministic sampling.

## Binary protocol (settle before phase 3)

The proposed Python format `<IHHqhBB100h` does total 220 bytes, but includes only
one signed 16-bit temperature and a 16-bit sequence counter. It cannot encode
all fields described in the concept. At one block/second the counter wraps in
about 18.2 hours. Also, integer `0x494E4652` serialized little-endian produces
`RFNI`, not `INFR`.

Define a versioned wire format with literal `INFR` bytes, explicit byte order,
field widths and units, both temperatures with presence/validity information,
a wider sequence counter, boot/session identity, UTC-quality flags, and sample
validity. Allow its size to follow those requirements rather than forcing 220
bytes. Add C++ size/offset assertions and an independent Python decoding fixture.
Document pressure polarity and station identifiers. Never serialize a compiler's
implicitly padded struct without an explicit wire-format contract.

## Reliability, OTA and networking

`-DCONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=1` applied only to application sources
cannot change a prebuilt bootloader. Confirm the bootloader's actual configuration
or build it with the required Kconfig option and test a deliberately bad update
over USB before field deployment. A server outage should not automatically make
otherwise healthy firmware fail its local boot-health test.
[Espressif rollback documentation](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c5/api-reference/system/ota.html)

For the installed 4.0.0 C5 package, `qio_qspi/include/sdkconfig.h` already declares
`CONFIG_BOOTLOADER_APP_ROLLBACK_ENABLE=1`; do not add a redundant application
define. This is configuration evidence, not a completed rollback test. The same
file declares `CONFIG_FREERTOS_HZ=1000`.

Use a cooperative acquisition pause/acknowledgement for OTA. Suspending a task
mid-transaction can leave I²C or another resource locked; coordinate watchdog
handling and mark the recording gap. Test post-update sensor restart as well as
the upload. The present environment intentionally does not claim working OTA.

Specify queue-full behavior and an outage data-loss policy. A 60-second RAM
queue is finite and disappears on reset. Retry unacknowledged blocks using
idempotent server keys (station + boot/session + sequence), bounded backoff and
timeouts. Retain TLS certificate verification for remote ingest; do not use an
insecure TLS shortcut. Keep credentials out of Git.

## Server and measurement commissioning

Returning `202` after enqueueing only in process memory does not guarantee
durability: a process or machine crash can lose acknowledged data. Define the
acknowledgement contract and introduce a durable spool if zero acknowledged
loss is required. Redis Pub/Sub is useful for live views, not durable archival.
Separating UI and ingest processes is sensible, but they still share disk, CPU
and memory; bound background DSP and test resource contention.

The 5.3 L cavity geometry is consistent. Its cutoff, mesh benefit, leakage and
usable noise floor remain hypotheses until measured. A pressure-step test should
use a controlled stimulus/reference and account for ambient drift. Record the
whole pneumatic transfer function, including hose rosette effects, and retain
raw counts with calibration metadata. Distinguish environmental signals from
thermal artifacts before interpreting events. Keep the sensor disconnected for
the separate cavity leak test, as the original plan specifies.

Long-period spectra need adequate windows: a 0.02 Hz cycle lasts 50 seconds,
so one-second blocks are transport units, not useful low-frequency FFT windows.
Cross-station arrival timing needs measured clock uncertainty; NTP lock alone
does not establish TDOA accuracy. Treat compression ratios and storage estimates
as provisional until measured on real pressure noise and the final protocol.

Next milestone: finalize the wire format, preserve 100 raw samples and their
validity per block, add the optional MCP9808 driver, then validate acquisition
under network load before implementing remote ingest.
