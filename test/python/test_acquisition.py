import time
import pytest
from bench.acquisition import Acquisition
from bench.protocol import iter_recording


def test_recording_independent_of_snapshots_and_replay(tmp_path, monkeypatch, make_frame):
    import bench.acquisition as module
    monkeypatch.setattr(module, 'RECORDINGS', tmp_path)
    engine = Acquisition()
    def source():
        for seq in range(20):
            if engine.stop_event.wait(0.01):
                return
            engine.ingest(make_frame(seq))
        engine.stop_event.wait(2)
    engine._start(source, 'test source', 'live')
    path = engine.start_recording()
    deadline = time.monotonic() + 2
    while engine.blocks < 20 and time.monotonic() < deadline:
        time.sleep(0.01)
    engine.stop()
    assert len(list(iter_recording(path))) == 20
    assert path.with_suffix('.json').exists()
    assert not engine.active
    engine.replay(path, speed=20)
    engine.thread.join(timeout=3)
    assert engine.blocks == 20
    assert engine.status == 'Replay complete'
    assert engine.recording is None
    assert engine.sequence_gaps == 0


def test_counters_distinguish_sample_error_gap_and_restart(make_frame):
    engine = Acquisition()
    engine.ingest(make_frame(0))
    engine.ingest(make_frame(3, bad=50))
    assert engine.sequence_gaps == 2
    assert engine.invalid == engine.crc_errors == 1
    assert engine.bus_errors == 0
    engine.ingest(make_frame(0, boot=2))
    assert engine.restarts == 1
    assert engine.snapshot()['filled'] == 1


def test_cannot_start_second_source_or_record_when_idle(tmp_path):
    engine = Acquisition()
    with pytest.raises(RuntimeError):
        engine.start_recording()
    engine._start(lambda: engine.stop_event.wait(5), 'test', 'live')
    try:
        with pytest.raises(RuntimeError, match='Disconnect'):
            engine._start(lambda: None, 'other', 'live')
    finally:
        engine.stop()
