"""One process-owned acquisition thread; browser sessions only take snapshots."""
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
import json
import socket
import threading
import time
import uuid

import numpy as np
import serial
from serial.tools import list_ports

from .dsp import Analysis
from .protocol import Parser, iter_recording
from .node import health

RECORDINGS = Path(__file__).resolve().parents[1] / "recordings"


def sensor_ports():
    # Never offer the unrelated CNC controller as the default connection.
    return {f"{port.device} · {port.description}": port.device
            for port in list_ports.comports() if port.vid == 0x303a and port.pid == 0x1001}


class Acquisition:
    def __init__(self):
        self.lock = threading.RLock()
        self.control = threading.Lock()
        self.stop_event = threading.Event()
        self.thread = None
        self.recording = None
        self.record_path = None
        self.record_blocks = 0
        self.notice = ""
        self.status = "Disconnected"
        self.source = ""
        self.mode = "idle"
        self.transport = "USB"
        self.node_status = {}
        self.analysis = Analysis()
        self._reset_counts()

    def _reset_counts(self):
        self.blocks = self.samples = self.invalid = self.crc_errors = self.bus_errors = 0
        self.timing_errors = self.sequence_gaps = self.restarts = self.bad_frames = 0
        self.device_dropped = 0
        self.reconnections = 0
        self.latest = None
        self.last_received = None
        self.block_intervals = deque(maxlen=600)
        self.sample_intervals = deque(maxlen=600)

    @property
    def active(self):
        return self.thread is not None and self.thread.is_alive()

    def _start(self, target, source, mode, *args):
        with self.control, self.lock:
            if self.active:
                raise RuntimeError("Disconnect the active source first")
            self.stop_event.clear()
            self._reset_counts()
            self.analysis = Analysis(self.analysis.window_seconds)
            self.notice = ""
            self.source, self.mode = source, mode
            self.status = "Opening live source…" if mode == "live" else "Replaying"
            self.node_status = {}
            self.thread = threading.Thread(target=self._run, args=(target, args), daemon=True)
            self.thread.start()

    def connect(self, port):
        if port not in sensor_ports().values():
            raise ValueError("Select a connected Espressif USB device")
        self._start(self._serial, port, "live", port)

    def connect_network(self, host, port=9000):
        host = host.strip()
        if not host or any(character in host for character in '/\\ \t\n:@'):
            raise ValueError("Enter the node's hostname or IPv4 address, without a URL or port")
        if not 1 <= int(port) <= 65535:
            raise ValueError("Invalid streaming port")
        self._start(self._network, f'{host}:{port}', 'live', host, int(port))

    def replay(self, path, speed=1.0):
        path = Path(path).resolve()
        if path.parent != RECORDINGS.resolve() or path.suffix != ".infr" or not path.is_file():
            raise ValueError("Choose a .infr recording from the recordings folder")
        if speed not in (1, 5, 20):
            raise ValueError("Unsupported replay speed")
        self._start(self._replay, path.name, "replay", path, speed)

    def _run(self, target, args):
        try:
            target(*args)
            with self.lock:
                self.status = "Disconnected" if self.stop_event.is_set() else "Replay complete"
        except Exception as exc:
            with self.lock:
                self.status = f"Source error: {exc}"
        finally:
            with self.lock:
                self._stop_recording()
                self.mode = "idle"

    def _serial(self, port):
        with self.lock:
            self.transport = "USB"
        parser = Parser()
        with serial.Serial(port=None, baudrate=115200, timeout=0.2, exclusive=True) as device:
            device.dtr = False
            device.rts = False
            device.port = port
            device.open()
            with self.lock:
                self.status = "Connected · waiting for waveform frames"
            while not self.stop_event.is_set():
                chunk = device.read(min(max(device.in_waiting, 1), 8192))
                if not chunk:
                    continue
                frames = parser.feed(chunk)
                with self.lock:
                    self.bad_frames = parser.bad_frames
                for frame in frames:
                    self.ingest(frame)

    def _network(self, host, port):
        """Retry across Wi-Fi outages and OTA reboots, preserving an open recording."""
        failures = 0
        connected_before = False
        with self.lock:
            self.transport = "Wi-Fi"
        while not self.stop_event.is_set():
            parser = Parser()
            try:
                with socket.create_connection((host, port), timeout=2) as connection:
                    connection.settimeout(0.5)
                    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                    try:
                        info = health(host)
                    except (OSError, ValueError):
                        info = {}
                    with self.lock:
                        self.node_status = info
                        self.status = "Connected over Wi-Fi · waiting for waveform frames"
                        if connected_before:
                            self.reconnections += 1
                        connected_before = True
                        rejected = self.bad_frames
                    last_data = time.monotonic()
                    while not self.stop_event.is_set():
                        try:
                            chunk = connection.recv(8192)
                        except socket.timeout:
                            if time.monotonic() - last_data > 10:
                                raise TimeoutError('No waveform data for 10 seconds')
                            continue
                        if not chunk:
                            raise ConnectionError('Node closed the stream (possibly rebooting for OTA)')
                        frames = parser.feed(chunk)
                        with self.lock:
                            self.bad_frames = rejected + parser.bad_frames
                        for frame in frames:
                            last_data = time.monotonic()
                            failures = 0
                            self.ingest(frame)
            except OSError as exc:
                failures += 1
                with self.lock:
                    self.status = f"Wi-Fi disconnected · reconnecting: {exc}"
                self.stop_event.wait(min(8, 2 ** min(failures - 1, 3)))

    def _replay(self, path, speed):
        previous = None
        for frame in iter_recording(path):
            if previous is not None:
                interval = (frame.start_us - previous.start_us) / 1e6 if frame.boot == previous.boot else 1
                # Retain gaps at the selected playback speed, allow immediate stop.
                if self.stop_event.wait(max(0, interval) / speed):
                    break
            if self.stop_event.is_set():
                break
            self.ingest(frame)
            previous = frame

    def ingest(self, frame):
        with self.lock:
            if self.latest is not None:
                if frame.boot != self.latest.boot or frame.start_us <= self.latest.start_us:
                    self.restarts += 1
                    self.notice = "Device session changed; analysis restarted on the new clock."
                else:
                    missing = (frame.sequence - self.latest.sequence - 1) & 0xffffffff
                    self.sequence_gaps += missing
                    self.block_intervals.append((frame.start_us - self.latest.start_us) / 1000)
            self.blocks += 1
            self.samples += len(frame.counts)
            self.invalid += int(np.count_nonzero(frame.quality))
            self.crc_errors += int(np.count_nonzero(frame.quality & 1))
            self.bus_errors += int(np.count_nonzero(frame.quality & 2))
            self.timing_errors += int(np.count_nonzero(frame.quality & 4))
            self.device_dropped = frame.dropped
            delta = np.diff(frame.offsets.astype(np.int64)) / 1000
            self.sample_intervals.append((float(delta.min()), float(delta.max())))
            self.latest = frame
            self.last_received = time.monotonic()
            if self.recording:
                try:
                    self.recording.write(frame.raw)
                    self.recording.flush()
                    self.record_blocks += 1
                except OSError as exc:
                    self.notice = f"Recording failed: {exc}"
                    self._stop_recording()
            self.analysis.ingest(frame)
            self.status = f"Streaming over {self.transport}" if self.mode == "live" else "Replaying recording"

    def start_recording(self):
        with self.lock:
            if self.mode != "live" or not self.active:
                raise RuntimeError("Connect a live sensor before recording")
            if self.recording:
                return self.record_path
            RECORDINGS.mkdir(exist_ok=True)
            name = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:8]
            path = RECORDINGS / f"{name}.infr"
            metadata = {"format": "INFR waveform v1", "started_utc": datetime.now(timezone.utc).isoformat(),
                        "source": self.source, "time_basis": "Device monotonic microseconds; no UTC synchronization",
                        "sample_rate_hz": 100, "pressure_unit": "Pa", "transport": self.transport,
                        "node_status_at_start": self.node_status}
            with path.with_suffix(".json").open("x") as sidecar:
                json.dump(metadata, sidecar, indent=2)
            self.recording = path.open("xb")
            self.record_path = path
            self.record_blocks = 0
            return path

    def _stop_recording(self):
        if self.recording:
            try:
                self.recording.close()
            except OSError as exc:
                self.notice = f"Recording close failed: {exc}"
            finally:
                self.recording = None

    def stop_recording(self):
        with self.lock:
            self._stop_recording()

    def stop(self):
        with self.control:
            self.stop_event.set()
            thread = self.thread
            if thread and thread is not threading.current_thread():
                thread.join(timeout=5)
            with self.lock:
                if thread and thread.is_alive():
                    self.notice = "Source is still stopping; wait before reconnecting."
                else:
                    self._stop_recording()
                    self.mode = "idle"
                    self.status = "Disconnected"

    def set_window(self, seconds):
        with self.lock:
            self.analysis.set_window(seconds)

    def snapshot(self, trace_seconds=60, low=0.02, high=20, history_seconds=300):
        with self.lock:
            times, pressure = self.analysis.trace(trace_seconds)
            freq, waterfall = self.analysis.waterfall(low, high, history_seconds)
            age = time.monotonic() - self.last_received if self.last_received else None
            frame = self.latest
            status = self.status
            if self.mode == "live" and (age is None or age > 3):
                if "reconnecting" not in status.lower() and "error" not in status.lower():
                    status = "Waiting for valid frames · check sensor, connection and firmware"
            return dict(status=status, source=self.source, mode=self.mode, active=self.active,
                        recording=bool(self.recording), recording_path=str(self.record_path or ""),
                        recording_blocks=self.record_blocks, notice=self.notice, blocks=self.blocks,
                        samples=self.samples, invalid=self.invalid, crc_errors=self.crc_errors,
                        bus_errors=self.bus_errors, timing_errors=self.timing_errors,
                        sequence_gaps=self.sequence_gaps, bad_frames=self.bad_frames,
                        dropped=self.device_dropped, restarts=self.restarts, age=age,
                        reconnections=self.reconnections, transport=self.transport, node_status=dict(self.node_status),
                        temperature=frame.temperature_c if frame else None,
                        sequence=frame.sequence if frame else None, boot=frame.boot if frame else None,
                        block_dt=list(self.block_intervals), sample_dt=list(self.sample_intervals),
                        trace_t=times, trace_p=pressure, frequency=self.analysis.frequency.copy(),
                        spectrum=self.analysis.spectrum.copy(), water_frequency=freq,
                        waterfall=waterfall, ready=self.analysis.ready,
                        window=self.analysis.window_seconds, filled=len(self.analysis.segment))


ENGINE = Acquisition()
