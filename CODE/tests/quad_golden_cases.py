"""Deterministic quad-mode engine runs frozen with the Phase D2a engine (before D2b).

`tests/golden/engine_quad_D2a.npz` was written by `python -m tests.quad_golden_cases write` with the
unchanged D2a `audio_engine.py`.  Every case stays below the soft limiter knee (0.8) and uses flat
master FX, so the D2b linked limiter and the four master FX clones must reproduce it with
`array_equal` (error 0.000e+00) while `quad_rear_ambience_db` is off.
"""
import os
import sys

import numpy as np

from tests import _stubs  # noqa: F401
from tests.test_quad_engine import (make_quad_engine, run, static_track, orbit_track, BLK, SR)
from tests.fake_stream import sine
from track import Track

NBLOCKS = 48
GOLDEN = os.path.join(os.path.dirname(__file__), "golden", "engine_quad_D2a.npz")


def _plain(name, freq, amp, pan):
    t = Track(name, SR)
    t.load_from_array(sine(SR // 2, SR, freq=freq, amp=amp), 0)
    t.pan = pan
    return t


def _case_tracks(name):
    if name == "three_d_vbap":
        return [orbit_track("orbit", 120.0, 2.0, 440.0), static_track("rear", 180.0, 1.2, freq=90.0, amp=0.3)], "vbap", 1.0
    if name == "mixed_plain_and_3d":
        return [orbit_track("orbit", 60.0, 2.0, 330.0), _plain("plain", 220.0, 0.2, -0.4),
                static_track("fl", -45.0, 1.5, freq=1100.0, amp=0.15)], "vbap", 0.5
    if name == "legacy_panner":
        return [orbit_track("orbit", 90.0, 1.6, 500.0), _plain("plain", 150.0, 0.25, 0.6)], "legacy", 1.0
    raise KeyError(name)


CASES = ("three_d_vbap", "mixed_plain_and_3d", "legacy_panner")


def run_case(name):
    tracks, panner, mg = _case_tracks(name)
    e = make_quad_engine(tracks, panner=panner)
    e.master_gain = mg
    return run(e, NBLOCKS)


def write():
    np.savez_compressed(GOLDEN, **{n: run_case(n) for n in CASES})
    print("wrote", GOLDEN)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "write":
        write()
