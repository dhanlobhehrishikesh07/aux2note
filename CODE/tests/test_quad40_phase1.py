"""Quad 4.0 Phase 1: the stream opens 4 channels only for the quad setup."""
from types import SimpleNamespace

import numpy as np

from tests.fake_stream import make_engine, sine      # first: stubs sounddevice
import audio_engine
from stream_config import StreamConfig, build_ladder, wanted_channels_out


def scene(mode="multi_speakers", ids=("FL", "FR", "RL", "RR"), off=()):
    return SimpleNamespace(params={"output_mode": mode},
                           speakers=[SimpleNamespace(id=i, enabled=i not in off) for i in ids])


def test_channel_choice():
    assert wanted_channels_out(scene(), 4) == (4, None)
    assert wanted_channels_out(scene(), 8) == (4, None)
    assert wanted_channels_out(scene(ids=("RR", "FL", "RL", "FR")), 4)[0] == 4
    for bad in (wanted_channels_out(scene(), 2),
                wanted_channels_out(scene(off=("RR",)), 4),
                wanted_channels_out(scene(ids=("FL", "FL", "RL", "RR")), 4),
                wanted_channels_out(scene(ids=("L", "R", "RL", "RR")), 4)):
        assert bad[0] == 2 and bad[1]
    for mode in ("headphones", "laptop", "stereo_speakers"):
        assert wanted_channels_out(scene(mode), 4) == (2, None)


def test_stereo_ladder_unchanged_and_quad_falls_back_last():
    for excl in (True, False):
        two = build_ladder(StreamConfig(exclusive=excl, split=excl), False, 48000)
        four = build_ladder(StreamConfig(exclusive=excl, split=excl, channels_out=4), False, 48000)
        assert all(s.channels_out == 2 and "ch" not in s.short_label() for s in two)
        assert [s.channels_out for s in four] == [4] * len(two) + [2] * len(two)


def _open(monkeypatch, max_ok):
    logs, opened = [], []

    class Stream:
        def __init__(self, **kw):
            if kw["channels"][1] > max_ok:
                raise OSError("Invalid number of channels")
            opened.append(kw["channels"])

        def start(self): pass
        def stop(self): pass
        def close(self): pass

    monkeypatch.setattr(audio_engine.sd, "Stream", Stream, raising=False)
    e = make_engine()
    e._log = lambda msg, *a: logs.append(msg)
    step = e.open_stream(1, 10, StreamConfig(exclusive=False, channels_out=4))
    e.close_stream()
    return step, opened, "\n".join(logs)


def test_open_four_channels(monkeypatch):
    step, opened, log = _open(monkeypatch, 4)
    assert step.channels_out == 4 and opened == [(1, 4)]
    assert "Output channels opened: 4 (device 10)" in log and "FALLING BACK" not in log


def test_open_falls_back_to_stereo_with_log(monkeypatch):
    step, opened, log = _open(monkeypatch, 2)
    assert step.channels_out == 2 and opened == [(1, 2)]
    assert "FALLING BACK TO STEREO" in log


def _run(channels, test_signal=False):
    e = make_engine()
    e.input_monitor_enabled = True
    if test_signal:
        e._test = audio_engine.TestSignal("sine", e.sample_rate)
    out = []
    for b in range(8):
        block = np.full((64, channels), 0.7, dtype=np.float32)   # stale data
        e._callback(sine(64, start=b * 64).reshape(-1, 1), block, 64, None, None)
        out.append(block)
    return np.concatenate(out)


def test_front_matches_stereo_and_rear_is_silent():
    for test_signal in (False, True):
        two, four = _run(2, test_signal), _run(4, test_signal)
        assert np.abs(two).max() > 0.01
        assert np.array_equal(four[:, :2], two)
        assert not four[:, 2:].any()
