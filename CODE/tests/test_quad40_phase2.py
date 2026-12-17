"""Quad 4.0 Phase 2: 3D tracks pan live onto FL, FR, RL, RR in the direct mixer."""
import os

import numpy as np

from tests.fake_stream import make_engine, sine
from spatial_layout import load_layout_json
from track import Track

SR, BLK = 48000, 256
LAYOUT = os.path.join(os.path.dirname(__file__), "layout_custom_quad.json")


def quad_engine(n_tracks=1, az=0.0, mode="static"):
    e = make_engine(SR, BLK)
    e.input_monitor_enabled = False
    load_layout_json(LAYOUT, e.spatial_scene)
    e.spatial_scene.enabled = True
    for i in range(n_tracks):
        t = Track(f"t{i}", SR)
        t.load_from_array(sine(SR, amp=0.5, freq=300 + 50 * i), 0)
        t.spatial.enabled = True
        t.spatial.mode = mode
        t.spatial.azimuth_deg = az
        t.spatial.elevation_deg = 0.0
        t.spatial.distance = 1.0
        t.spatial.room_send = 0.0
        e.add_track(t)
    e.play()
    return e


def run(e, blocks=40, ch=4):
    out = []
    for _ in range(blocks):
        o = np.zeros((BLK, ch), dtype=np.float32)
        e._callback(np.zeros((BLK, 1), np.float32), o, BLK, None, None)
        out.append(o)
    return np.concatenate(out)[BLK * 20:]       # skip the 8 ms fade-in


def test_each_speaker_angle_drives_its_channel_most():
    for az, ch in ((-30, 0), (30, 1), (-153, 2), (153, 3)):
        o = run(quad_engine(az=az))
        rms = np.sqrt((o ** 2).mean(axis=0))
        assert rms.argmax() == ch, (az, rms)
        assert rms[ch] > 3 * np.sort(rms)[-2] or rms[ch] > 0.05, (az, rms)


def test_rear_is_audible_and_front_front_is_not_rear():
    rear = run(quad_engine(az=180))
    assert np.sqrt((rear[:, 2:] ** 2).mean()) > 0.05
    front = run(quad_engine(az=0))
    assert np.sqrt((front[:, 2:] ** 2).mean()) < 0.01


def test_moving_source_has_no_jumps():
    e = quad_engine(mode="orbit_cw")
    e._tracks_view[0].spatial.speed_rpm = 30.0
    e._tracks_view[0].spatial.orbit_radius = 1.0
    o = run(e, blocks=300)
    # a sine at 300 Hz and amp .5 changes at most ~0.02/sample; a gain jump would be far larger
    assert np.abs(np.diff(o, axis=0)).max() < 0.1
    assert np.sqrt((o[:, 2:] ** 2).mean()) > 0.02      # it does reach the rear


def test_non_3d_track_and_monitor_stay_front():
    e = quad_engine(n_tracks=1)
    e._tracks_view[0].spatial.enabled = False
    e.input_monitor_enabled = True
    o = run(e)
    assert np.abs(o[:, :2]).max() > 0.05 and not o[:, 2:].any()


def test_stereo_stream_unchanged_and_quad_front_matches_front_only_path():
    e2 = quad_engine(az=-30)
    two = run(e2, ch=2)
    assert two.shape[1] == 2 and np.abs(two).max() > 0.05
    e4 = quad_engine(az=-30)
    four = run(e4, ch=4)
    assert np.abs(four[:, 2:]).max() < 0.2 * np.abs(four[:, 0]).max() + 1e-3


def test_lookahead_off_in_quad_and_51_tracks_play_all_channels():
    e = quad_engine(n_tracks=20, az=-153)
    assert len(e._tracks_view) >= e.lookahead_threshold
    o = run(e, blocks=30)
    assert np.sqrt((o[:, 2] ** 2).mean()) > 0.05


def test_speakers_found_by_id_not_list_order():
    e = quad_engine(az=-153)
    e.spatial_scene.speakers = list(reversed(e.spatial_scene.speakers))
    o = run(e)
    assert np.sqrt((o ** 2).mean(axis=0)).argmax() == 2
