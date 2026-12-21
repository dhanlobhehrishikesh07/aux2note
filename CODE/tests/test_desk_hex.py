"""Desk Hex Phase H1: speaker_sets descriptor, desk_hex preset, Desk Hex params."""
import json
import math
import os
import tempfile
import unittest

import numpy as np

import desk_quad as dq
import hex_layout as hx
import spatial_layout as sl
import spatial_math as sm
import spatial_params as sp
import speaker_sets as ssets
from spatial_panner import VBAPPanner
from spatial_scene import ListenerSpec, SpatialSceneV2


class DeskHexH1Tests(unittest.TestCase):
    def test_descriptor_metadata_and_quad_unchanged(self):
        self.assertEqual(ssets.QUAD_SET.n_channels, 4)
        self.assertEqual(ssets.QUAD_SET.speaker_ids, ("FL", "FR", "RL", "RR"))
        self.assertEqual(dq.SPEAKER_IDS, ("FL", "FR", "RL", "RR"))
        self.assertEqual(ssets.HEX_SET.n_channels, 6)
        self.assertEqual(ssets.HEX_SET.speaker_ids, ("FL", "FR", "SL", "SR", "RL", "RR"))
        self.assertEqual(ssets.HEX_SET.ring, ("FL", "FR", "SR", "RR", "RL", "SL"))
        self.assertTrue(ssets.HEX_SET.full_range)
        self.assertTrue(ssets.HEX_SET.whole_sample_delay)
        self.assertFalse(ssets.QUAD_SET.full_range)
        self.assertEqual(ssets.speaker_set_for_channels(4), ssets.QUAD_SET)
        self.assertEqual(ssets.speaker_set_for_channels(6), ssets.HEX_SET)
        with self.assertRaises(ValueError):
            ssets.speaker_set_for_channels(5)

    def test_registry_params_present_and_validated(self):
        expected = {
            "dh_radius_m": 1.0,
            "dh_level_common_db": 0.0,
            "dh_level_front_db": 0.0,
            "dh_level_side_db": 0.0,
            "dh_level_rear_db": 0.0,
            "dh_rear_ambience_db": -24.0,
            "dh_column_map": "0,1,2,3,4,5",
        }
        ps = sp.ParameterSet()
        for k, default in expected.items():
            self.assertIn(k, sp.PARAM_BY_KEY)
            spec = sp.PARAM_BY_KEY[k]
            self.assertEqual(spec.group, "Desk Hex")
            self.assertTrue(spec.description and spec.math_note)
            self.assertEqual(ps[k], default)
            self.assertEqual(spec.validate(spec.default, strict=True), default)
        # Column map validation
        ps["dh_column_map"] = "0,1,3,2,4,5"
        self.assertEqual(ps["dh_column_map"], "0,1,3,2,4,5")
        ps["dh_column_map"] = "0,1,1,3,4,5"          # duplicate -> falls back to default
        self.assertEqual(ps["dh_column_map"], "0,1,2,3,4,5")
        with self.assertRaises(ValueError):
            ps.set("dh_column_map", "0,1,2,3", strict=True)

    def test_desk_hex_preset_angles_equal_distance_and_full_range(self):
        self.assertIn("desk_hex", sl.PRESET_KEYS)
        ps = sp.ParameterSet()
        ps["dh_radius_m"] = 1.25
        spks = sl.make_preset_layout("desk_hex", params=ps, listener_pos=(0.2, -0.1, 1.1))
        self.assertEqual(len(spks), 6)
        self.assertEqual(tuple(s.id for s in spks), ssets.HEX_SET.speaker_ids)
        expected_az = {"FL": -30.0, "FR": 30.0, "SL": -90.0, "SR": 90.0, "RL": -150.0, "RR": 150.0}
        for s in spks:
            self.assertFalse(s.small, f"{s.id} must be full range")
            dx, dy, dz = s.x - 0.2, s.y - (-0.1), s.z - 1.1
            self.assertAlmostEqual(dz, 0.0, places=9)
            self.assertAlmostEqual(math.hypot(dx, dy), 1.25, places=9)
            az = math.degrees(math.atan2(dx, dy))
            self.assertAlmostEqual(az, expected_az[s.id], places=6)

    def test_hex_layout_pan_gains_equals_vbap_at_spread_zero(self):
        spks = sl.make_preset_layout("desk_hex")
        panner = VBAPPanner(spks, ListenerSpec())
        for az in np.linspace(-180.0, 180.0, 361):
            u = np.array(sm.spherical_to_cartesian(float(az), 0.0, 1.0), dtype=np.float64)
            g_vbap = panner.pan(u, spread_deg=0.0)
            g_hex = hx.pan_gains(float(az))
            np.testing.assert_allclose(g_vbap, g_hex, atol=1e-12)

    def test_layout_save_load_round_trip(self):
        sc = SpatialSceneV2()
        sc.layout_preset = "desk_hex"
        sc.params["dh_radius_m"] = 1.4
        sc.params["dh_level_common_db"] = -3.0
        sc.params["dh_level_front_db"] = -1.5
        sc.params["dh_level_side_db"] = -2.0
        sc.params["dh_level_rear_db"] = -0.5
        sc.params["dh_rear_ambience_db"] = -12.0
        sc.params["dh_column_map"] = "0,1,3,2,5,4"
        sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hex_layout.json")
            sl.save_layout_json(path, sc)
            loaded = sl.load_layout_json(path)
        self.assertEqual(loaded.layout_preset, "desk_hex")
        self.assertEqual(tuple(s.id for s in loaded.speakers), ssets.HEX_SET.speaker_ids)
        for k in ssets.HEX_ALL_KEYS:
            self.assertEqual(loaded.params[k], sc.params[k], k)

    def test_hex_group_gains_formula(self):
        f_db, s_db, r_db = ssets.hex_group_gains_db(-6.0, -2.0, -3.5, 0.0)
        self.assertAlmostEqual(f_db, -8.0)
        self.assertAlmostEqual(s_db, -9.5)
        self.assertAlmostEqual(r_db, -6.0)
        # Common shifts all pairs equally
        f2, s2, r2 = ssets.hex_group_gains_db(-12.0, -2.0, -3.5, 0.0)
        self.assertAlmostEqual(f2 - s2, f_db - s_db)
        self.assertAlmostEqual(s2 - r2, s_db - r_db)

    def test_quad_presets_unchanged(self):
        for preset in dq.DESK_QUAD_PRESETS:
            spks = sl.make_preset_layout(preset)
            self.assertEqual(tuple(s.id for s in spks), ("FL", "FR", "RL", "RR"))
            self.assertFalse(spks[0].small)
            self.assertTrue(spks[2].small)


if __name__ == "__main__":
    unittest.main()
