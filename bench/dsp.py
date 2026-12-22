"""Bounded waveform history and one-second-hop, gap-aware Hann periodograms."""
from collections import deque

import numpy as np

from .protocol import Frame


def periodogram(values, sample_rate=100.0):
    values = np.asarray(values, dtype=float)
    if len(values) < 2 or not np.all(np.isfinite(values)):
        raise ValueError("Spectrum requires finite, contiguous samples")
    window = np.hanning(len(values) + 1)[:-1]
    transformed = np.fft.rfft((values - values.mean()) * window)
    density = np.abs(transformed) ** 2 / (sample_rate * np.sum(window ** 2))
    density[1:-1 if len(values) % 2 == 0 else None] *= 2
    return np.fft.rfftfreq(len(values), 1 / sample_rate), density


class Analysis:
    def __init__(self, window_seconds=60):
        self.window_seconds = window_seconds
        self.history = deque(maxlen=600)
        self.segment = deque(maxlen=window_seconds)
        self.rows = deque(maxlen=600)
        self.origin = None
        self.previous = None
        self.frequency = np.fft.rfftfreq(window_seconds * 100, 0.01)
        self.spectrum = np.full(len(self.frequency), np.nan)
        self.water_frequency = self.frequency[self.frequency <= 25]
        self.latest_time = 0.0
        self.ready = False

    def set_window(self, seconds):
        if seconds not in (10, 30, 60, 120, 300):
            raise ValueError("Unsupported FFT window")
        frames = list(self.history)
        self.__init__(seconds)
        for frame in frames:
            self.ingest(frame)

    def ingest(self, frame: Frame):
        if self.previous is not None and (
            frame.boot != self.previous.boot or frame.start_us <= self.previous.start_us
        ):
            # A new device clock is a new analysis timeline, never splice across it.
            self.__init__(self.window_seconds)
        if self.origin is None:
            self.origin = frame.start_us
        boundary_ok = self.previous is None or (
            frame.sequence == (self.previous.sequence + 1) & 0xffffffff
            and abs(frame.start_us - int(self.previous.times_us[-1]) - 10000) <= 2000
        )
        local_ok = np.all(frame.quality == 0) and np.all(np.abs(np.diff(frame.offsets.astype(np.int64)) - 10000) <= 2000)
        self.history.append(frame)
        if not boundary_ok:
            self.segment.clear()
        if local_ok:
            self.segment.append(frame)
        else:
            self.segment.clear()
        end = (int(frame.times_us[-1]) + 10000 - self.origin) / 1e6
        # Keep missing time visible as blank waterfall rows, without unbounded work.
        if self.rows:
            previous_end = self.rows[-1][0]
            for missing in range(1, min(600, max(0, round(end - previous_end) - 1)) + 1):
                self.rows.append((end - min(600, max(0, round(end - previous_end) - 1)) + missing - 1,
                                  np.full(len(self.water_frequency), np.nan, dtype=np.float32)))
        self.ready = len(self.segment) == self.window_seconds
        self.spectrum = np.full(len(self.frequency), np.nan)
        if self.ready:
            values = np.concatenate([block.counts.astype(float) / block.scale for block in self.segment])
            _, density = periodogram(values)
            self.spectrum = 10 * np.log10(np.maximum(density, 1e-20))
        self.rows.append((end, self.spectrum[:len(self.water_frequency)].astype(np.float32)))
        self.latest_time = end
        self.previous = frame

    def trace(self, seconds=60):
        times, values = [], []
        previous = None
        for frame in self.history:
            if self.latest_time - (int(frame.times_us[-1]) - self.origin) / 1e6 > seconds:
                continue
            if previous is not None and (
                frame.sequence != (previous.sequence + 1) & 0xffffffff
                or abs(frame.start_us - int(previous.times_us[-1]) - 10000) > 2000
            ):
                times.append(np.array([np.nan])); values.append(np.array([np.nan]))
            times.append((frame.times_us - self.origin) / 1e6 - self.latest_time)
            values.append(frame.pressure)
            previous = frame
        return (np.concatenate(times), np.concatenate(values)) if times else (np.array([]), np.array([]))

    def waterfall(self, low=0.02, high=20.0, history_seconds=300):
        selected = (self.water_frequency >= low) & (self.water_frequency <= high)
        freq = self.water_frequency[selected]
        # Render a regular elapsed-time grid; skipped blocks remain blank.
        image = np.full((history_seconds, len(freq)), np.nan, dtype=np.float32)
        for end, row in self.rows:
            index = history_seconds - 1 - round(self.latest_time - end)
            if 0 <= index < history_seconds:
                image[index] = row[selected]
        return freq, image
