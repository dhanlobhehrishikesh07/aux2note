"""Quad 4.0 Phase 3: the lookahead mixer renders and plays FL, FR, RL, RR."""
import time

import numpy as np

from tests.test_quad40_phase2 import quad_engine, BLK, SR


def wait_full(e):
    la = e._lookahead
    for _ in range(1000):
        if la._seen_gen == la._gen and la._w - la._r >= la.TARGET_FILL:
            return
        la.wake()
        time.sleep(0.002)
    raise AssertionError("worker did not fill the ring")


def play(e, lookahead, blocks=60, ch=4, on_block=None):
    e.lookahead_enabled = lookahead
    out, hits = [], []
    real = e._lookahead.read_block

    def spy(*a):
        ok = real(*a)
        hits.append(ok)
        return ok
    e._lookahead.read_block = spy

    def one():
        o = np.zeros((BLK, ch), np.float32)
        e._callback(np.zeros((BLK, 1), np.float32), o, BLK, None, None)
        return o
    one()                                   # tells the worker quad or stereo
    e.set_playhead_seconds(0)
    if lookahead:
        e.is_active = True
        e._lookahead.start()
        wait_full(e)
    try:
        for i in range(blocks):
            if on_block:
                on_block(i, e)
            if lookahead:
                wait_full(e)
            out.append(one())
    finally:
        e._lookahead.stop()
    return np.concatenate(out), hits


def test_lookahead_matches_direct_on_all_four_channels():
    for az in (-30, 30, -153, 153):
        direct, _ = play(quad_engine(n_tracks=14, az=az), False)
        ahead, hits = play(quad_engine(n_tracks=14, az=az), True)
        assert all(hits[1:]), "lookahead was not used"
        skip = BLK * 20                     # fade-in
        assert np.abs(direct[skip:] - ahead[skip:]).max() < 0.01, az


def test_51_tracks_19_moving_reach_all_speakers_without_dropouts():
    def build():
        e = quad_engine(n_tracks=51, mode="orbit_cw")
        for i, t in enumerate(e._tracks_view):
            t.gain = 0.03
            t.spatial.enabled = i < 19      # the rest are front only
            t.spatial.speed_rpm = 40.0
        return e
    direct, _ = play(build(), False, blocks=180)    # tracks are 1 s long
    ahead, hits = play(build(), True, blocks=180)
    assert all(hits[1:])
    assert (np.sqrt((ahead ** 2).mean(axis=0)) > 0.005).all()
    diff = np.abs(direct - ahead)[BLK * 20:]
    print("max diff", diff.max(axis=0))
    assert diff.max() < 0.05


def test_layout_edit_invalidates_and_rerenders():
    def edit(i, e):
        if i == 30:
            e.spatial_scene.speakers = [s for s in e.spatial_scene.speakers]
            for s in e.spatial_scene.speakers:
                s.x = -s.x                  # mirror the room
    o, hits = play(quad_engine(n_tracks=14, az=-153), True, on_block=edit)
    before = np.sqrt((o[BLK * 20:BLK * 30] ** 2).mean(axis=0))
    after = np.sqrt((o[BLK * 45:] ** 2).mean(axis=0))
    assert before.argmax() == 2 and after.argmax() == 3, (before, after)


def test_stereo_stream_still_uses_lookahead():
    direct, _ = play(quad_engine(n_tracks=14, az=-30), False, ch=2)
    ahead, hits = play(quad_engine(n_tracks=14, az=-30), True, ch=2)
    assert all(hits[1:])
    assert np.abs(direct[BLK * 20:] - ahead[BLK * 20:]).max() < 0.01
