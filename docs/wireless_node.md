# Wireless monitoring and local OTA

Firmware 0.3.0 adds Wi-Fi station mode, TCP waveform streaming, a read-only node
status endpoint and password-authenticated ArduinoOTA. The PC's Panel dashboard
supports both Wi-Fi and USB. The sensor still needs power; a USB power supply can
replace the PC cable after commissioning.

## Monitor the node

Open <http://127.0.0.1:5006>, choose **Wi-Fi**, enter
`infrasound-nply.local` and click **Connect**. Its address during commissioning
was `192.168.68.62`; the hostname follows DHCP address changes when local mDNS
works. Use the IP if name resolution is unavailable. A router DHCP reservation
is useful for an unattended node.

The same pressure, spectrum, waterfall, recording and replay functions work over
Wi-Fi. The node streams the existing [v1 waveform frames](usb_protocol.md) on TCP
port 9000. One TCP waveform consumer is supported. TCP has priority over USB;
these are alternative monitoring transports, not two guaranteed simultaneous
recorders. A second TCP consumer is refused while the first remains connected.

**Check node status** reads <http://infrasound-nply.local/health>, including
firmware/build, IP, signal strength, heap, sensor readiness, queue drops and
running application partition. The displayed signal strength is a snapshot,
not a continuously polled measurement. The status endpoint can also be opened
directly using the IP: <http://192.168.68.62/health>.

The receiver reconnects after Wi-Fi loss or an OTA reboot, keeping an active
recording open. A changed boot identifier restarts the analysis timeline; the
recording retains both sessions. Missing data is never filled in for the FFT.
The normal 60-second FFT window needs to warm up again after an update.

## Update firmware over Wi-Fi

Edit the firmware and use **Terminal → Run Task → Firmware: upload OTA** in
VS Code, or run:

```bash
./scripts/pio run -e ota -t upload
```

The task builds the firmware, uses Espressif's uploader with the local OTA
password, then verifies that the node rebooted into the other application slot
and passed its local sensor self-test. The dashboard can remain connected and
recording throughout. Sampling pauses during the update; a real gap is expected.
The tested upload took about 66 seconds including reboot/validation on this link.

The OTA password is read from `config/node.local.json` inside the uploader
process. It is not included in shell arguments, compiler flags or logged output.
The `ota` PlatformIO target uses a small wrapper around the **installed matching
Espressif `espota.py`**, retaining its established authentication implementation.

To temporarily address a different IP:

```bash
INFR_NODE_HOST=192.168.68.62 ./scripts/pio run -e ota -t upload
```

The node listens on UDP 3232 for OTA invitations and calls back to TCP 3233 on
this PC for transfer. The wrapper chooses the PC interface used to reach the
node. If a firewall is enabled later, allow that callback from the node's IP.
No firewall changes were needed during this setup.

This is a **trusted local-network bench interface**. The waveform/status services
have no client authentication or TLS; OTA is password-protected but is not a
TLS-encrypted, signed Internet update service. Do not expose these ports through
port forwarding or Funnel. Remote deployment can add an authenticated TLS ingest
and signed update process separately.

## Configuration and first USB flash

`config/node.local.json` and generated `include/secrets.h` are Git-ignored and
owner-readable only. They contain Wi-Fi and OTA credentials. The generated
firmware binary also contains credentials; build artifacts remain ignored.
Never commit either private file or distribute the binary publicly.

For another node, copy `config/node.example.json` to `config/node.local.json`,
replace its placeholders with Wi-Fi credentials and a unique OTA password of at
least 16 characters, and choose a unique hostname. Use USB once:

```bash
./scripts/pio run -e usb -t upload
```

The pre-build hook generates the private header automatically. The initial USB
flash supplies the partition table and OTA-capable firmware. Later OTA updates
replace only the inactive application slot. Partition/bootloader changes still
require a deliberate USB procedure.

Changing Wi-Fi credentials or the hostname in a new image also changes how you
reach it after reboot. Update the local `host` setting accordingly. Changing the
OTA password requires using the **old** password for the upload that installs the
new password; use USB for password rotation with this simple single-config tool.

## Acquisition and update behavior

The high-priority sensor task continues at 100 Hz independently of networking.
Wi-Fi power saving is disabled. The low-priority loop manages networking and USB.
Before flash writes, ArduinoOTA's `onPrepare` callback asks the sensor task to
finish its current block, stop continuous measurement, and acknowledge a pause.
It never suspends a task inside an I²C transaction. A failed upload resumes the
existing application's acquisition and reinitializes the sensor; a successful
upload reboots. Pending telemetry is cleared at update start.

Boot verification is deferred using Arduino's `verifyRollbackLater` hook. A new
OTA image is marked valid after three wholly valid acquisition blocks and normal
main-loop execution. If this has not happened within 30 seconds, it requests
rollback. This health check deliberately does not depend on the AP or a server
being available. OTA requests are serviced only after pending boot verification
has completed. Deliberately bad-image and power-loss rollback tests remain future
qualification work; successful-image validation was exercised on real hardware.

The 60-block RAM queue preserves history during brief receiver interruptions.
Once full, new blocks are dropped and counted. A long idle period before connecting
can therefore show historical queue drops and sequence gaps. Closing or switching
transports can also discard a partially transmitted frame. These are not durable
or acknowledged delivery guarantees. Boot/association activity can cause flagged
timing outliers; inspect quality counters before evaluating a spectrum.

## Validation tools

Disconnect the dashboard before starting a separate command-line receiver:

```bash
uv run python -m bench.capture --host infrasound-nply.local --seconds 60
uv run pytest -q
```

The tests include fragmented TCP frames, node disconnect/reboot, reconnect while
recording, and interrupting a reconnect wait. The USB browser check remains
available with `uv run python scripts/check_dashboard.py --hardware`.

References: [Espressif OTA and rollback](https://docs.espressif.com/projects/esp-idf/en/stable/esp32c5/api-reference/system/ota.html),
[PlatformIO ESP32 OTA](https://docs.platformio.org/en/latest/platforms/espressif32.html#over-the-air-ota-update).
