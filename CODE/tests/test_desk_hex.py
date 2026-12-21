"""HEX_PLAN H1: speaker set, preset, settings."""
import os, sys, tempfile, unittest
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import hex_layout as hx
import spatial_layout as sl
import speaker_sets as ss
from spatial_panner import VBAPPanner
from spatial_params import ParameterSet
from spatial_scene import SpatialSceneV2


def _angles(spks, origin=(0.0, 0.0, 0.0)):
    return [np.degrees(np.arctan2(s.x - origin[0], s.y - origin[1])) for s in spks]


class DeskHexH1(unittest.TestCase):
    def test_angles_distance_and_height(self):
        ps = ParameterSet()
        ps.set("dh_radius_m", 1.3)
        o = (0.2, -0.1, 0.4)
        spks = sl.make_preset_layout("desk_hex", ps, listener_pos=o)
        self.assertEqual([s.id for s in spks], ["FL", "FR", "SL", "SR", "RL", "RR"])
        np.testing.assert_allclose(_angles(spks, o), [-30, 30, -90, 90, -150, 150], atol=1e-9)
        for s in spks:
            self.assertAlmostEqual(np.hypot(s.x - o[0], s.y - o[1]), 1.3)
            self.assertAlmostEqual(s.z, o[2])
            self.assertFalse(s.small)

    def test_descriptor(self):
        self.assertEqual((ss.QUAD.n_columns, ss.HEX.n_columns), (4, 6))
        self.assertEqual(sorted(i for _, g in ss.HEX.level_groups for i in g), sorted(ss.HEX.ids))

    def test_save_load_round_trip(self):
        a = SpatialSceneV2()
        a.layout_preset = "desk_hex"
        a.params.set("dh_column_map", "013245")
        a.params.set("dh_level_side_db", -3.0)
        a.speakers = sl.make_preset_layout("desk_hex", a.params)
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "hex.json")
            sl.save_layout_json(path, a)
            b = SpatialSceneV2()
            sl.load_layout_json(path, b)
        self.assertEqual(b.layout_preset, "desk_hex")
        self.assertEqual([s.id for s in b.speakers], list(ss.HEX.ids))
        np.testing.assert_allclose([(s.x, s.y, s.z) for s in b.speakers],
                                   [(s.x, s.y, s.z) for s in a.speakers], atol=1e-3)   # files keep 4 decimals
        self.assertEqual(b.params["dh_column_map"], "013245")
        self.assertEqual(b.params["dh_level_side_db"], -3.0)

    def test_settings(self):
        ps = ParameterSet()
        self.assertEqual(ps["dh_radius_m"], 1.0)
        for k in ("common", "front", "side", "rear"):
            self.assertEqual(ps[f"dh_level_{k}_db"], 0.0)
        self.assertEqual(ps["dh_rear_ambience_db"], -24.0)
        self.assertEqual(ps["dh_column_map"], "012345")
        ps.set("dh_column_map", "013245")
        self.assertEqual(ps["dh_column_map"], "013245")
        with self.assertRaises(ValueError):
            ps.set("dh_column_map", "001234", strict=True)

    def test_pan_law_matches_vbap(self):
        pan = VBAPPanner(sl.make_preset_layout("desk_hex", ParameterSet()))
        az = np.arange(-180.0, 180.0, 1.0)
        pos = np.stack([np.sin(np.radians(az)), np.cos(np.radians(az)), np.zeros_like(az)], axis=1)
        got = np.asarray(pan.pan_batch(pos, spread_deg=0.0))
        want = np.array([hx.pan_gains(a) for a in az])
        if got.shape[0] != len(az):
            got = got.T
        np.testing.assert_allclose(got, want, atol=1e-5)


if __name__ == "__main__":
    unittest.main()
