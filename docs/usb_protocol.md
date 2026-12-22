# Waveform protocol v1 (USB and TCP)

The same frames are transported over USB or the local TCP stream on port 9000.
The FireBeetle emits one binary frame per 100 attempted 100 Hz pressure reads.
All multi-byte integers are little-endian, explicitly encoded without C++
structure padding. Frames are 744 bytes (about 64.3 MB/day before recording
metadata). This is a bench protocol, not the older proposed 220-byte network
payload. Diagnostics may precede frames; the decoder resynchronizes on magic,
length and CRC. No commands are sent by the dashboard to the sensor.

| Byte offset | Type | Meaning |
| --- | --- | --- |
| 0 | 4 literal bytes | ASCII `INFR` |
| 4 | uint8 | Version = 1 |
| 5 | uint8 | Flags: bit 0 = SDP temperature present; other bits zero |
| 6 | uint16 | Frame length = 744, including checksum |
| 8 | uint32 | Random boot/session discriminator; not cryptographic identity |
| 12 | uint32 | Sequence, incremented for every produced block, even if discarded |
| 16 | uint64 | First read-start time, device monotonic microseconds |
| 24 | uint32 | Nominal sample interval = 10000 microseconds |
| 28 | uint16 | Pressure scale = 240 counts/Pa |
| 30 | int16 | Last valid SDP temperature in the block, divide by 200 for °C |
| 32 | uint16 | Sample count = 100 |
| 34 | uint16 | Reserved = 0 |
| 36 | uint32 | Cumulative firmware queue drops before producing this block |
| 40 | 100 × 7 bytes | Sample records below |
| 740 | uint32 | CRC-32/ISO-HDLC of bytes 0–739 (Python `zlib.crc32`) |

Each 7-byte sample consists of signed int16 pressure counts, uint32 offset in
microseconds from the first read-start, and uint8 quality flags. Offset zero is
zero; subsequent offsets are strictly increasing. Quality bits:

- Bit 0: sensor CRC failure.
- Bit 1: I²C read failure.
- Bit 2: sampling deadline missed or interval outside 8–12 ms.
- Bits 3–7: reserved, zero.

A failed read stores zero counts with its error bit; this zero is **not a valid
pressure observation**. No previous-value substitution is used. The dashboard
masks any flagged sample, retaining the original counts and quality in recordings.
The first sample can carry a timing flag relative to the previous block.

The firmware queues 60 complete blocks, preserving queued history and dropping
new blocks if full. Dropped counts are reported in later successfully queued
blocks; sequence gaps locate losses. A transmit frame is retained across short
USB writes. This is a bounded RAM queue, not durable storage or an acknowledged
transport: closing/reopening USB can lose data, and a board reset loses the queue.
Sequence wraps modulo 2^32. A boot change or backwards clock starts a new analysis
timeline. Boot identifiers are probabilistic; this is not a station identity.

Timestamps mark read-starts, not the centre of each sensor averaging interval.
Small timing jitter is retained in the offsets. The spectrum assumes nominal
100 Hz sampling within the accepted ±2 ms interval tolerance; it is not a
nonuniform Fourier transform or externally calibrated clock. No UTC is asserted.
MCP9808 temperature and station metadata are deferred to a future version.

Files ending `.infr` concatenate validated frames unchanged. The adjacent JSON
sidecar records host UTC at recording start and source metadata; it does not
synchronize device time. Recording flushes each block to the operating system,
without promising power-loss durability. A damaged or truncated recording reports
an error during replay, rather than silently treating it as complete.
