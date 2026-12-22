import struct
import subprocess
import zlib
from pathlib import Path

import numpy as np
import pytest
from bench.protocol import Parser, decode, iter_recording


def test_cpp_python_interoperability(tmp_path):
    root = Path(__file__).resolve().parents[2]
    program = tmp_path / 'encoder'
    subprocess.run(['g++', '-std=c++17', '-Wall', '-Wextra', '-Werror', '-Iinclude',
                    'test/encode_fixture.cpp', '-o', str(program)], cwd=root, check=True)
    raw = subprocess.check_output([str(program)])
    frame = decode(raw)
    assert len(raw) == 744
    assert raw[:4] == b'INFR'
    assert frame.boot == 0x12345678
    assert frame.sequence == 42
    assert frame.start_us == 1234567890123
    assert frame.temperature_c == -5
    assert frame.dropped == 3
    np.testing.assert_array_equal(frame.counts, np.arange(100) - 50)
    assert np.isnan(frame.pressure[17])
    assert frame.pressure[0] == -50 / 240
    assert frame.times_us[-1] == 1234568880123


def test_fragmented_and_corrupt_stream_recovers(make_frame):
    good = make_frame().raw
    corrupt = bytearray(good)
    corrupt[200] ^= 1
    stream = b'ESP-ROM startup\nINFR USB waveform v1\n' + good[:150] + bytes(corrupt) + good + good
    parser = Parser()
    frames = []
    for i in range(0, len(stream), 13):
        frames.extend(parser.feed(stream[i:i+13]))
    assert len(frames) == 2
    assert parser.bad_frames >= 2
    assert len(parser.buffer) < 744
    parser.feed(b'x' * 100000)
    assert len(parser.buffer) <= 3


def test_reject_bad_schema_even_with_valid_crc(make_frame):
    for index, value in [(4, 2), (5, 128), (28, 0), (34, 1), (46, 128)]:
        raw = bytearray(make_frame().raw)
        raw[index] = value
        struct.pack_into('<I', raw, 740, zlib.crc32(raw[:740]))
        with pytest.raises(ValueError):
            decode(bytes(raw))


def test_recording_roundtrip_and_truncation(tmp_path, make_frame):
    path = tmp_path / 'capture.infr'
    path.write_bytes(b''.join(make_frame(i).raw for i in range(3)))
    assert [f.sequence for f in iter_recording(path)] == [0, 1, 2]
    path.write_bytes(path.read_bytes()[:-1])
    with pytest.raises(ValueError, match='incomplete'):
        list(iter_recording(path))
