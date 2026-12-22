import numpy as np
import pytest
from bench.dsp import Analysis, periodogram


def test_periodogram_frequency_and_physical_scaling():
    t = np.arange(6000) / 100
    x = 1.2 * np.sin(2 * np.pi * 0.2 * t) + 12
    f, p = periodogram(x)
    assert f[np.argmax(p)] == pytest.approx(0.2)
    assert np.sum(p) * (f[1] - f[0]) == pytest.approx(1.2**2 / 2, rel=1e-6)
    with pytest.raises(ValueError):
        periodogram([1, np.nan, 3])


def test_warmup_gap_invalid_and_restart(make_frame):
    analysis = Analysis(10)
    for seq in range(10):
        analysis.ingest(make_frame(seq))
    assert analysis.ready
    assert analysis.frequency[np.nanargmax(analysis.spectrum)] == pytest.approx(0.2)
    analysis.ingest(make_frame(12))
    assert not analysis.ready
    assert len(analysis.segment) == 1
    times, values = analysis.trace()
    assert np.any(np.isnan(values))
    _, image = analysis.waterfall(history_seconds=20)
    assert np.all(np.isnan(image[-3:]))
    for seq in range(13, 22):
        analysis.ingest(make_frame(seq))
    assert analysis.ready
    analysis.ingest(make_frame(22, bad=50))
    assert not analysis.ready
    assert np.isnan(analysis.trace()[1][-50])
    analysis.ingest(make_frame(0, boot=2))
    assert len(analysis.history) == 1
    assert analysis.latest_time == 1


def test_window_change_reuses_history_and_bounds_memory(make_frame):
    analysis = Analysis(10)
    for seq in range(35):
        analysis.ingest(make_frame(seq))
    analysis.set_window(30)
    assert analysis.ready
    assert len(analysis.spectrum) == 1501
    analysis.set_window(60)
    assert not analysis.ready
    assert len(analysis.segment) == 35
