import socket
import threading
import time

from bench.acquisition import Acquisition
from bench.protocol import iter_recording


def test_tcp_reconnect_keeps_recording_and_detects_new_boot(tmp_path, monkeypatch, make_frame):
    import bench.acquisition as module
    monkeypatch.setattr(module, 'RECORDINGS', tmp_path)
    monkeypatch.setattr(module, 'health', lambda host: {'firmware': 'test'})
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    listener.listen(2)
    listener.settimeout(5)
    done = threading.Event()
    errors = []
    def node():
        try:
            for boot in (1, 2):
                with listener.accept()[0] as connection:
                    time.sleep(0.1)
                    for seq in range(5):
                        raw = make_frame(seq, boot=boot).raw
                        connection.sendall(raw[:37])
                        connection.sendall(raw[37:])
                    if boot == 2:
                        done.wait(3)
        except Exception as exc:
            errors.append(exc)
    server = threading.Thread(target=node, daemon=True)
    server.start()
    engine = Acquisition()
    try:
        engine.connect_network('127.0.0.1', listener.getsockname()[1])
        path = engine.start_recording()
        deadline = time.monotonic() + 5
        while engine.blocks < 10 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert engine.blocks == 10
        assert engine.restarts == 1
        assert engine.reconnections == 1
        assert engine.sequence_gaps == 0
        assert engine.recording is not None
    finally:
        engine.stop()
        done.set()
        server.join(timeout=2)
        listener.close()
    assert not errors
    frames = list(iter_recording(path))
    assert len(frames) == 10
    assert {frame.boot for frame in frames} == {1, 2}


def test_network_stop_interrupts_reconnect_delay():
    listener = socket.socket()
    listener.bind(('127.0.0.1', 0))
    port = listener.getsockname()[1]
    listener.close()
    engine = Acquisition()
    engine.connect_network('127.0.0.1', port)
    time.sleep(.05)
    started = time.monotonic()
    engine.stop()
    assert time.monotonic() - started < 2
    assert not engine.active
