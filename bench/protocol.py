"""Version 1 USB framing. See docs/usb_protocol.md for the wire contract."""
from dataclasses import dataclass
import struct
import zlib

import numpy as np

MAGIC = b"INFR"
HEADER = struct.Struct("<4sBBHIIQI HhHHI".replace(" ", ""))
RECORD = np.dtype([("pressure", "<i2"), ("offset", "<u4"), ("quality", "u1")])
FRAME_SIZE = 744
SAMPLE_COUNT = 100


@dataclass(frozen=True)
class Frame:
    raw: bytes
    boot: int
    sequence: int
    start_us: int
    period_us: int
    scale: int
    temperature_c: float | None
    dropped: int
    counts: np.ndarray
    offsets: np.ndarray
    quality: np.ndarray

    @property
    def times_us(self):
        return self.start_us + self.offsets.astype(np.int64)

    @property
    def pressure(self):
        values = self.counts.astype(float) / self.scale
        values[self.quality != 0] = np.nan
        return values


def decode(raw: bytes) -> Frame:
    if len(raw) != FRAME_SIZE:
        raise ValueError("Incorrect frame length")
    if zlib.crc32(raw[:-4]) != struct.unpack_from("<I", raw, FRAME_SIZE - 4)[0]:
        raise ValueError("Frame CRC mismatch")
    magic, version, flags, length, boot, seq, start, period, scale, temp, count, reserved, dropped = HEADER.unpack_from(raw)
    if (magic != MAGIC or version != 1 or flags & ~1 or length != FRAME_SIZE
            or period != 10000 or scale != 240 or count != 100 or reserved):
        raise ValueError("Unsupported or invalid frame header")
    records = np.frombuffer(raw, dtype=RECORD, count=count, offset=HEADER.size)
    offsets = records["offset"].astype(np.int64)
    if offsets[0] != 0 or np.any(np.diff(offsets) <= 0) or offsets[-1] > 10_000_000:
        raise ValueError("Invalid sample offsets")
    if np.any(records["quality"] & 0xf8):
        raise ValueError("Unknown sample quality flags")
    return Frame(raw, boot, seq, start, period, scale, temp / 200 if flags & 1 else None,
                 dropped, records["pressure"], records["offset"], records["quality"])


class Parser:
    """Bounded incremental parser; recovers after boot text, truncation or corruption."""
    def __init__(self):
        self.buffer = bytearray()
        self.bad_frames = 0
        self.discarded_bytes = 0

    def feed(self, chunk: bytes) -> list[Frame]:
        self.buffer.extend(chunk)
        frames = []
        while len(self.buffer) >= 4:
            pos = self.buffer.find(MAGIC)
            if pos < 0:
                self.discarded_bytes += len(self.buffer) - 3
                del self.buffer[:-3]
                break
            if pos:
                self.discarded_bytes += pos
                del self.buffer[:pos]
            if len(self.buffer) < 8:
                break
            if self.buffer[4] != 1 or int.from_bytes(self.buffer[6:8], "little") != FRAME_SIZE:
                # A printable boot banner may contain INFR. Count only plausible
                # binary candidates as rejected frames, not arbitrary console text.
                if int.from_bytes(self.buffer[6:8], "little") == FRAME_SIZE:
                    self.bad_frames += 1
                self.discarded_bytes += 1
                del self.buffer[0]
                continue
            if len(self.buffer) < FRAME_SIZE:
                break
            try:
                frame = decode(bytes(self.buffer[:FRAME_SIZE]))
            except ValueError:
                self.bad_frames += 1
                del self.buffer[0]
                continue
            del self.buffer[:FRAME_SIZE]
            frames.append(frame)
        return frames


def iter_recording(path):
    parser = Parser()
    with open(path, "rb") as stream:
        while chunk := stream.read(64 * 1024):
            yield from parser.feed(chunk)
    if parser.bad_frames or parser.discarded_bytes or parser.buffer:
        raise ValueError("Recording contains damaged or incomplete frames")
