"""Desk Hex Phases H6 & H7: engine + mixer, 6ch FX, linked limiter, ambience, declick, levels."""
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
import quad_mixer
import spatial_export as se
import spatial_layout as sl
import speaker_sets as ssets
from stream_config import StreamConfig
from tests.fake_stream import make_engine
from track import Track

SR = 48000
BLK = 256


def make_hex_engine(rate=SR, block=BLK, channels_out=6):
    eng = make_engine(rate, block)
    sc = eng.spatial_scene
    sc.params["output_mode"] = "multi_speakers"
    sc.params["dh_column_map"] = "0,1,2,3,4,5"   # logical columns
    sc.params["panner"] = "vbap"
    sc.params["vbap_spread_deg"] = 0.0
    sc.layout_preset = "desk_hex"
    sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
    eng.active_config = StreamConfig(sample_rate=rate, block_size=block, channels_out=channels_out)
    eng.is_active = True
    eng.lookahead_enabled = False
    eng.quad_sync()
    return eng


def run_blocks(eng, n_blocks, indata=None, channels=6):
    out = np.zeros((n_blocks * eng.block_size, channels), dtype=np.float32)
    zero_in = np.zeros((eng.block_size, 1), dtype=np.float32)
    for b in range(n_blocks):
        inp = zero_in if indata is None else indata[b * eng.block_size:(b + 1) * eng.block_size]
        eng._callback(inp, out[b * eng.block_size:(b + 1) * eng.block_size], eng.block_size, None, None)
    return out


class HexEngineH6H7Tests(unittest.TestCase):
    def test_mode_activation_conditions(self):
        eng = make_hex_engine(channels_out=6)
        self.assertIsNotNone(eng._quad)
        self.assertEqual(eng._quad.n_channels, 6)
        self.assertEqual(eng._quad.speaker_set, ssets.HEX_SET)
        self.assertEqual(len(eng._quad_fx), 6)

        eng.spatial_scene.layout_preset = "custom"
        self.assertTrue(eng.quad_sync())
        self.assertEqual(eng._quad.n_channels, 6)

        eng.active_config = StreamConfig(sample_rate=SR, block_size=BLK, channels_out=4)
        self.assertFalse(eng.quad_sync())
        self.assertIsNone(eng._quad)

        eng.active_config = StreamConfig(sample_rate=SR, block_size=BLK, channels_out=6)
        eng.spatial_scene.params["output_mode"] = "headphones"
        self.assertFalse(eng.quad_sync())
        self.assertIsNone(eng._quad)

    def test_engine_matches_render_hex_bed_within_1e5_and_reuses_gains(self):
        eng = make_hex_engine()
        sc = eng.spatial_scene
        for sp, d, g in zip(sc.speakers, [0.0, 0.5, 1.0, 1.5, 0.25, 0.75], [0.0, -1.0, -2.0, -1.5, -0.5, -2.5]):
            sp.delay_ms = d
            sp.gain_db = g
        eng.quad_sync()

        n = BLK * 16
        t_ax = np.arange(n) / float(SR)
        s1 = (0.2 * np.sin(2.0 * np.pi * 330.0 * t_ax)).astype(np.float32)
        s2 = (0.15 * np.sin(2.0 * np.pi * 520.0 * t_ax)).astype(np.float32)

        t1 = Track("Static", SR)
        t1.load_from_array(s1, 0)
        t1.spatial.enabled = True
        t1.spatial.mode = "static"
        t1.spatial.azimuth_deg = -90.0
        t1.spatial.distance = 1.0
        t1.spatial.height_amp = 0.0

        t2 = Track("Orbit", SR)
        t2.load_from_array(s2, 0)
        t2.spatial.enabled = True
        t2.spatial.mode = "orbit_cw"
        t2.spatial.orbit_radius = 1.2
        t2.spatial.speed_rpm = 30.0
        t2.spatial.height_amp = 0.0

        eng.add_track(t1)
        eng.add_track(t2)
        eng.is_playing = True
        live = run_blocks(eng, 16)
        ref = se.render_hex_bed([t1, t2], SR, scene=sc, extra_tail_sec=0.0, block_size=BLK)
        err = float(np.max(np.abs(live.astype(np.float64) - ref.astype(np.float64))))
        self.assertLess(err, 1e-5, f"engine vs render_hex_bed max err={err}")
        self.assertEqual(eng._quad.gain_updates, 1 + 16)

    def test_plain_tracks_and_monitor_go_to_fl_fr_and_ambience_to_sides_and_rears(self):
        eng = make_hex_engine()
        n = BLK * 8
        t_ax = np.arange(n) / float(SR)
        sig = (0.2 * np.sin(2.0 * np.pi * 440.0 * t_ax)).astype(np.float32)

        t = Track("Plain", SR)
        t.load_from_array(sig, 0)
        t.spatial.enabled = False
        eng.add_track(t)
        eng.is_playing = True
        out_off = run_blocks(eng, 4)
        self.assertGreater(float(np.max(np.abs(out_off[:, 0]))), 0.05)
        self.assertGreater(float(np.max(np.abs(out_off[:, 1]))), 0.05)
        self.assertLess(float(np.max(np.abs(out_off[:, 2:]))), 1e-6)

        eng.spatial_scene.params["dh_rear_ambience_db"] = -6.0
        out_on = run_blocks(eng, 4)
        tail = out_on[BLK:]
        ratio_sl = float(np.max(np.abs(tail[:, 2]))) / float(np.max(np.abs(tail[:, 0])))
        ratio_rl = float(np.max(np.abs(tail[:, 4]))) / float(np.max(np.abs(tail[:, 0])))
        ratio_sr = float(np.max(np.abs(tail[:, 3]))) / float(np.max(np.abs(tail[:, 1])))
        ratio_rr = float(np.max(np.abs(tail[:, 5]))) / float(np.max(np.abs(tail[:, 1])))
        for r in (ratio_sl, ratio_rl, ratio_sr, ratio_rr):
            self.assertAlmostEqual(r, 10.0 ** (-6.0 / 20.0), delta=1e-3)

        eng2 = make_hex_engine()
        eng2.input_monitor_enabled = True
        ind = (0.25 * np.sin(2.0 * np.pi * 500.0 * np.arange(BLK * 2) / SR)).astype(np.float32).reshape(-1, 1)
        mon = run_blocks(eng2, 2, indata=ind)
        self.assertGreater(float(np.max(np.abs(mon[:, 0]))), 0.1)
        self.assertGreater(float(np.max(np.abs(mon[:, 1]))), 0.1)
        self.assertLess(float(np.max(np.abs(mon[:, 2:]))), 1e-6)

    def test_linked_limiter_preserves_six_channel_ratios(self):
        lim = quad_mixer.LinkedLimiter(BLK, n_channels=6)
        ratios = np.array([1.0, 0.5, 0.25, 0.75, 0.1, 0.4], dtype=np.float32)
        t_ax = np.arange(BLK, dtype=np.float32) / float(SR)
        wave = 1.8 * np.sin(2.0 * np.pi * 300.0 * t_ax)
        q = wave[:, None] * ratios[None, :]
        acted = lim.apply(q)
        self.assertTrue(acted)
        self.assertLessEqual(float(np.max(np.abs(q))), 1.0 + 1e-6)
        mask = np.abs(q[:, 0]) > 0.1
        for c in range(1, 6):
            np.testing.assert_allclose(q[mask, c] / q[mask, 0], ratios[c] / ratios[0], atol=1e-5)

    def test_six_master_fx_chains_are_independent(self):
        eng = make_hex_engine()
        eng.master_fx_l.reverb.enabled = True
        eng.master_fx_l.reverb.mix = 0.5
        eng.sync_master_fx()
        self.assertEqual(len(eng._quad_fx), 6)
        n = BLK * 8
        sig = np.zeros(n, dtype=np.float32)
        sig[:BLK] = 0.3 * np.sin(2.0 * np.pi * 440.0 * np.arange(BLK) / SR)
        t = Track("SLOnly", SR)
        t.load_from_array(sig, 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = -90.0
        t.spatial.distance = 1.0
        t.spatial.height_amp = 0.0
        eng.add_track(t)
        eng.is_playing = True
        out = run_blocks(eng, 8)
        self.assertGreater(float(np.max(np.abs(out[BLK * 2:, 2]))), 1e-4)
        for c in (0, 1, 3, 4, 5):
            self.assertLess(float(np.max(np.abs(out[:, c]))), 1e-6, f"FX bled into col {c}")

    def test_hex_level_sliders_move_only_their_own_pair(self):
        eng = make_hex_engine()
        n = BLK * 16
        t_ax = np.arange(n) / float(SR)
        sig = (0.15 * np.sin(2.0 * np.pi * 400.0 * t_ax)).astype(np.float32)
        for sid, az in ssets.HEX_SET.default_azimuths:
            t = Track(sid, SR)
            t.load_from_array(sig, 0)
            t.spatial.enabled = True
            t.spatial.mode = "static"
            t.spatial.azimuth_deg = az
            t.spatial.distance = 1.0
            t.spatial.height_amp = 0.0
            eng.add_track(t)
        eng.spatial_scene.params["dh_level_side_db"] = -12.0
        eng.is_playing = True
        out = run_blocks(eng, 12)
        steady = out[BLK * 8:]
        pks = np.max(np.abs(steady), axis=0)
        for c in (0, 1, 4, 5):
            self.assertAlmostEqual(float(pks[c]), 0.15, delta=2e-3)
        for c in (2, 3):
            self.assertAlmostEqual(float(pks[c]), 0.15 * (10.0 ** (-12.0 / 20.0)), delta=2e-3)

    def test_click_free_mode_switch_hex_to_stereo_and_back(self):
        eng = make_hex_engine()
        n = BLK * 16
        t_ax = np.arange(n) / float(SR)
        sig = (0.3 * np.sin(2.0 * np.pi * 220.0 * t_ax)).astype(np.float32)
        t = Track("S", SR)
        t.load_from_array(sig, 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = -90.0
        t.spatial.distance = 1.0
        t.spatial.height_amp = 0.0
        eng.add_track(t)
        eng.is_playing = True
        b1 = run_blocks(eng, 4)
        eng.spatial_scene.params["output_mode"] = "speakers"
        eng.quad_sync()
        b2 = run_blocks(eng, 4)
        jump = float(np.max(np.abs(b2[0] - b1[-1])))
        self.assertLess(jump, 0.05, f"boundary click jump={jump}")

    def test_default_map_matches_jack_wiring(self):
        from spatial_params import ParameterSet
        from output_router import OutputRouter
        x = np.tile(np.arange(1, 7, dtype=np.float32), (4, 1))     # FL FR SL SR RL RR
        OutputRouter(4).route(x, 4, ParameterSet()["dh_column_map"], n_channels=6)
        # physical: green (side), green, pink (front), pink, blue (rear), blue
        self.assertEqual(x[0].tolist(), [3, 4, 1, 2, 6, 5])


class HexCallbackProfileSmokeTests(unittest.TestCase):
    def test_profile_callback_setup_hex_runs(self):
        from tools.profile_callback import setup_hex
        eng = make_engine(SR, BLK)
        setup_hex(eng, SR, BLK, n_tracks=20, fx=False)
        self.assertIsNotNone(eng._quad)
        self.assertEqual(eng._quad.n_channels, 6)
        out = run_blocks(eng, 4)
        self.assertEqual(out.shape, (4 * BLK, 6))
        self.assertGreater(float(np.max(np.abs(out))), 1e-4)


if __name__ == "__main__":
    unittest.main()
