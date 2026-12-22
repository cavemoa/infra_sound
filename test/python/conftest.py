import struct
import zlib
import numpy as np
import pytest
from bench.protocol import HEADER, RECORD, decode


@pytest.fixture
def make_frame():
    def make(seq=0, boot=1, start=None, bad=None, frequency=0.2):
        if start is None:
            start = 1_000_000 + seq * 1_000_000
        data = np.zeros(100, dtype=RECORD)
        t = seq + np.arange(100) / 100
        data['pressure'] = np.round(240 * np.sin(2 * np.pi * frequency * t)).astype(np.int16)
        data['offset'] = np.arange(100) * 10000
        if bad is not None:
            data['quality'][bad] = 1
        raw = HEADER.pack(b'INFR', 1, 1, 744, boot, seq, start, 10000, 240, 4600, 100, 0, 0) + data.tobytes()
        return decode(raw + struct.pack('<I', zlib.crc32(raw)))
    return make
