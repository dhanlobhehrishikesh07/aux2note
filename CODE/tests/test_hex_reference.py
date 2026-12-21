"""Desk Hex Phase H4: offline render_hex_bed vs independent tests/reference_hex.py."""
import math
import unittest

import numpy as np

import spatial_export as se
import spatial_layout as sl
import spatial_math as sm
import speaker_sets as ssets
from spatial_scene import SpatialSceneV2
from tests.reference_hex import reference_hex_render
from track import Track

SR = 48000


def make_scene():
    sc = SpatialSceneV2()
    sc.layout_preset = "desk_hex"
    sc.params["output_mode"] = "multi_speakers"
    sc.params["panner"] = "vbap"
    sc.params["vbap_spread_deg"] = 0.0
    sc.params["distance_law_exp"] = 1.0
    sc.params["ref_distance_m"] = 1.0
    sc.params["min_distance_m"] = 0.1
    sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
    return sc


def spk_dicts(spks):
    return [
        {
            "x": s.x, "y": s.y, "z": s.z,
            "delay_ms": s.delay_ms, "gain_db": s.gain_db,
            "polarity": s.polarity, "enabled": s.enabled,
        }
        for s in spks
    ]


def make_track(sig, az_deg=0.0, dist=1.0, mode="static", speed_rpm=0.0):
    t = Track("T", SR)
    t.load_from_array(sig.astype(np.float32), 0)
    t.spatial.enabled = True
    t.spatial.mode = mode
    t.spatial.azimuth_deg = float(az_deg)
    t.spatial.distance = float(dist)
    t.spatial.orbit_radius = float(dist)
    t.spatial.speed_rpm = float(speed_rpm)
    t.spatial.spread = 0.0
    t.spatial.height_amp = 0.0
    return t


class HexReferenceH4Tests(unittest.TestCase):
    def test_source_at_each_speaker_angle_gives_only_that_speaker(self):
        sc = make_scene()
        n = 2048
        sig = (0.4 * np.sin(2.0 * np.pi * 440.0 * np.arange(n) / SR)).astype(np.float32)
        for sid, az in ssets.HEX_SET.default_azimuths:
            t = make_track(sig, az_deg=az, dist=1.0)
            out = se.render_hex_bed([t], SR, scene=sc, extra_tail_sec=0.0, block_size=256)
            col = ssets.HEX_SET.column_of[sid]
            for c in range(6):
                if c == col:
                    np.testing.assert_allclose(out[:, c], sig, atol=1e-6)
                else:
                    self.assertLess(float(np.max(np.abs(out[:, c]))), 1e-6, f"bleed into col {c} for {sid}")

    def test_360_sweep_keeps_constant_power(self):
        sc = make_scene()
        n = SR  # 1 second = 1 full revolution at 60 rpm
        dc = np.ones(n, dtype=np.float32) * 0.5
        t = make_track(dc, az_deg=0.0, dist=1.0, mode="orbit_cw", speed_rpm=60.0)
        out = se.render_hex_bed([t], SR, scene=sc, extra_tail_sec=0.0, block_size=256)
        # Check power at block centres (exact VBAP constant power = 0.5^2 = 0.25)
        centres = np.arange(128, n - 256, 256)
        power = np.sum(out[centres].astype(np.float64) ** 2, axis=1)
        np.testing.assert_allclose(power, 0.25, atol=1e-3)
        # All 6 speakers receive substantial energy during a 360-deg sweep
        col_energy = np.sum(out.astype(np.float64) ** 2, axis=0)
        self.assertTrue(np.all(col_energy > 0.05 * col_energy.max()))

    def test_agrees_with_independent_reference_within_1e5_static_moving_delays_trims(self):
        sc = make_scene()
        delays_ms = [0.0, 0.5, 1.25, 2.0, 0.75, 1.5]
        gains_db = [0.0, -2.0, -3.5, -1.0, -4.0, -0.5]
        pols = [1, 1, -1, 1, 1, -1]
        for sp, d, g, p in zip(sc.speakers, delays_ms, gains_db, pols):
            sp.delay_ms = d
            sp.gain_db = g
            sp.polarity = p

        n = 8192
        t_ax = np.arange(n) / float(SR)
        s1 = (0.3 * np.sin(2.0 * np.pi * 330.0 * t_ax)).astype(np.float32)
        s2 = (0.25 * np.sin(2.0 * np.pi * 510.0 * t_ax)).astype(np.float32)
        s2[2048:4096] = 0.0  # silent gap tests gain-hold behavior

        t1 = make_track(s1, az_deg=-15.0, dist=1.3, mode="static")
        t2 = make_track(s2, az_deg=20.0, dist=1.1, mode="orbit_cw", speed_rpm=45.0)

        for blk in (64, 256, 333):
            out = se.render_hex_bed(
                [t1, t2], SR, scene=sc, extra_tail_sec=0.0, block_size=blk, master_gain=0.85
            )
            n_blocks = (n + blk - 1) // blk
            pos1, pos2 = [], []
            for b in range(n_blocks):
                lo = b * blk
                nb = min(blk, n - lo)
                t_mid = (lo + 0.5 * nb) / float(SR)
                pos1.append(t1.spatial.evaluate(t_mid)[:3])
                pos2.append(t2.spatial.evaluate(t_mid)[:3])
            ref = reference_hex_render(
                [s1, s2],
                [pos1, pos2],
                spk_dicts(sc.speakers),
                SR,
                blk,
                master_gain=0.85,
            )
            err = float(np.max(np.abs(out.astype(np.float64) - ref)))
            self.assertLess(err, 1e-5, f"blk={blk} max err={err}")

    def test_no_filter_or_bass_fold_even_if_low_freq_and_bass_mgmt_enabled(self):
        sc = make_scene()
        sc.params["bass_mgmt_enabled"] = True
        sc.speakers[2].small = True  # Even if someone marks SL small, hex path has NO fold/filter
        n = 4096
        s60 = (0.5 * np.sin(2.0 * np.pi * 60.0 * np.arange(n) / SR)).astype(np.float32)
        t = make_track(s60, az_deg=-90.0, dist=1.0)
        out = se.render_hex_bed([t], SR, scene=sc, extra_tail_sec=0.0, block_size=256)
        # SL is col 2; exact unfiltered copy, no bleed into FL/FR
        np.testing.assert_allclose(out[:, 2], s60, atol=1e-6)
        self.assertLess(float(np.max(np.abs(out[:, 0]))), 1e-6)
        self.assertLess(float(np.max(np.abs(out[:, 1]))), 1e-6)

    def test_wrong_speaker_count_raises(self):
        sc = make_scene()
        sc.speakers = sc.speakers[:4]
        with self.assertRaises(ValueError):
            se.render_hex_bed([], SR, scene=sc)


if __name__ == "__main__":
    unittest.main()
