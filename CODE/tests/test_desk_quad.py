"""Desk Quad Phase A tests (docs/DESK_QUAD_PLAN.md sections 4, 7, 11, 12, 13).

  * Rear / front azimuths match 180 - atan((S_c/2)/d_r) and atan((S_f/2)/d_f) to 0.1 deg.
  * The plan's section 11 table (distances, azimuths, delays, trims) is reproduced.
  * Presets: Rectangle, Wide Front, Close Rear, Custom; mirror symmetry; Casio pair `small`.
  * casio_column_map for both orientations; the layout itself never swaps channels.
  * quad_group_gains_db: front = common + altec, rear = common + ctk, Common shifts both equally.
  * Registry group "Desk Quad": defaults validate strictly, ranges clamp, levels never above 0 dB.
  * Warnings, measurement sheet conversion, layout JSON round-trip.
"""

import json
import math
import os
import random
import tempfile
import unittest

from tests import _stubs  # noqa: F401
import desk_quad as dq
import spatial_layout as sl
import spatial_params as sp
from spatial_scene import SpatialSceneV2

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "presets", "desk_quad_measurements.template.json")


def _metrics(geo, ps=None):
    ps = ps or sp.ParameterSet()
    spks = dq.build_desk_quad_layout(geo, ps)
    return {m.speaker_id: m for m in sl.compute_speaker_metrics(spks, None, ps)}, spks


class AzimuthFormulaTests(unittest.TestCase):
    def test_rear_and_front_azimuth_match_formula_to_0p1_deg(self):
        for s_c in (0.50, 0.60, 0.66, 0.70):
            for d_r in (0.35, 0.50, 0.70, 1.00):
                geo = dq.DeskQuadGeometry(
                    front_spacing_m=s_c, front_distance_m=d_r, front_height_m=1.0,
                    rear_spacing_m=s_c, rear_distance_m=d_r, rear_height_m=1.0, ear_height_m=1.0)
                m, _ = _metrics(geo)
                want_rear = 180.0 - math.degrees(math.atan((s_c / 2.0) / d_r))
                want_front = math.degrees(math.atan((s_c / 2.0) / d_r))
                self.assertAlmostEqual(abs(m["RL"].azimuth_deg), want_rear, delta=0.1)
                self.assertAlmostEqual(abs(m["RR"].azimuth_deg), want_rear, delta=0.1)
                self.assertAlmostEqual(abs(m["FL"].azimuth_deg), want_front, delta=0.1)
                self.assertAlmostEqual(abs(m["FR"].azimuth_deg), want_front, delta=0.1)

    def test_plan_table_values(self):
        # Plan section 4 table: S_c 60 cm, d_r 70 cm -> 157; S_c 70, d_r 35 -> 135
        self.assertAlmostEqual(dq.rear_azimuth_deg(0.60, 0.70), 156.8, delta=0.2)
        self.assertAlmostEqual(dq.rear_azimuth_deg(0.70, 0.35), 135.0, delta=0.1)
        # Rule 2 table: S_f = 2 d tan(theta): 70 cm at 30 deg -> 81 cm; 60 cm at 25 deg -> 56 cm
        self.assertAlmostEqual(dq.front_spacing_for_angle(0.70, 30.0), 0.808, delta=0.001)
        self.assertAlmostEqual(dq.front_spacing_for_angle(0.60, 25.0), 0.560, delta=0.001)


class PlanSection11Tests(unittest.TestCase):
    def setUp(self):
        self.ps = sp.ParameterSet()
        self.base = dq.DeskQuadGeometry.from_params(self.ps)

    def _check(self, m, sid, dist_cm, az, delay_ms, trim_db):
        self.assertAlmostEqual(m[sid].distance_m * 100.0, dist_cm, delta=0.1, msg=sid)
        self.assertAlmostEqual(m[sid].azimuth_deg, az, delta=0.1, msg=sid)
        self.assertAlmostEqual(m[sid].applied_delay_ms, delay_ms, delta=0.001, msg=sid)
        self.assertAlmostEqual(m[sid].applied_gain_db, trim_db, delta=0.01, msg=sid)

    def test_rectangle(self):
        m, _ = _metrics(self.base.for_preset(dq.PRESET_RECT))
        self._check(m, "FL", 78.0, -25.2, 0.096, -2.15)
        self._check(m, "FR", 78.0, +25.2, 0.096, -2.15)
        self._check(m, "RL", 81.3, -154.8, 0.0, -1.79)
        self._check(m, "RR", 81.3, +154.8, 0.0, -1.79)

    def test_wide_front(self):
        geo = self.base.for_preset(dq.PRESET_WIDE)
        self.assertAlmostEqual(geo.front_spacing_m * 100.0, 80.8, delta=0.1)
        m, _ = _metrics(geo)
        self._check(m, "FL", 81.4, -30.0, 0.0, -1.78)
        self._check(m, "RL", 81.3, -154.8, 0.004, -1.79)

    def test_close_rear(self):
        m, _ = _metrics(self.base.for_preset(dq.PRESET_CLOSE))
        self._check(m, "RL", 57.6, -140.5, 0.596, -4.80)
        self._check(m, "FL", 78.0, -25.2, 0.0, -2.15)

    def test_equal_distances_give_zero_delay_and_equal_trims(self):
        geo = dq.DeskQuadGeometry(
            front_spacing_m=0.6, front_distance_m=0.7, front_height_m=1.0,
            rear_spacing_m=0.6, rear_distance_m=0.7, rear_height_m=1.0, ear_height_m=1.0)
        m, _ = _metrics(geo)
        for sid in dq.SPEAKER_IDS:
            self.assertEqual(m[sid].applied_delay_ms, 0.0)
            self.assertEqual(m[sid].applied_gain_db, m["FL"].applied_gain_db)


class PresetTests(unittest.TestCase):
    def test_all_four_presets_build_through_make_preset_layout(self):
        ps = sp.ParameterSet()
        for key in dq.DESK_QUAD_PRESETS:
            self.assertIn(key, sl.PRESET_KEYS)
            spks = sl.make_preset_layout(key, params=ps)
            self.assertEqual([s.id for s in spks], list(dq.SPEAKER_IDS))
            self.assertEqual([s.small for s in spks], [False, False, True, True])
            fl, fr, rl, rr = spks
            self.assertAlmostEqual(fl.x, -fr.x, places=9)      # mirror-symmetric
            self.assertAlmostEqual(rl.x, -rr.x, places=9)
            self.assertGreater(fl.y, 0.0)                      # front ahead
            self.assertLess(rl.y, 0.0)                         # rear behind

    def test_listener_offset_moves_all_speakers(self):
        ps = sp.ParameterSet()
        a = sl.make_preset_layout("desk_quad_rect", params=ps)
        b = sl.make_preset_layout("desk_quad_rect", params=ps, listener_pos=(1.0, 2.0, 0.5))
        for sa, sb in zip(a, b):
            self.assertAlmostEqual(sb.x - sa.x, 1.0, places=9)
            self.assertAlmostEqual(sb.y - sa.y, 2.0, places=9)
            self.assertAlmostEqual(sb.z - sa.z, 0.5, places=9)

    def test_custom_uses_each_value_as_entered(self):
        ps = sp.ParameterSet({"dq_front_spacing_cm": 50.0, "dq_front_distance_cm": 90.0,
                              "dq_rear_spacing_cm": 70.0, "dq_rear_distance_cm": 60.0})
        fl, fr, rl, rr = sl.make_preset_layout("desk_quad_custom", params=ps)
        self.assertAlmostEqual(fr.x - fl.x, 0.50, places=9)
        self.assertAlmostEqual(fl.y, 0.90, places=9)
        self.assertAlmostEqual(rr.x - rl.x, 0.70, places=9)
        self.assertAlmostEqual(rl.y, -0.60, places=9)

    def test_rectangle_ignores_front_entries_and_copies_rear(self):
        ps = sp.ParameterSet({"dq_front_spacing_cm": 50.0, "dq_front_distance_cm": 90.0,
                              "dq_rear_spacing_cm": 60.0, "dq_rear_distance_cm": 80.0})
        fl, fr, rl, rr = sl.make_preset_layout("desk_quad_rect", params=ps)
        self.assertAlmostEqual(fr.x - fl.x, 0.60, places=9)
        self.assertAlmostEqual(fl.y, 0.80, places=9)

    def test_unknown_desk_quad_preset_raises(self):
        with self.assertRaises(ValueError):
            dq.DeskQuadGeometry().for_preset("desk_quad_nope")

    def test_old_presets_unchanged(self):
        quad = sl.make_preset_layout("quad", radius_m=2.0)
        self.assertEqual([s.id for s in quad], ["FL", "FR", "RL", "RR"])


class CasioColumnMapTests(unittest.TestCase):
    def test_maps(self):
        self.assertEqual(dq.casio_column_map("back_panel_to_listener"), (0, 1, 2, 3))
        self.assertEqual(dq.casio_column_map("keys_to_listener"), (0, 1, 3, 2))

    def test_each_map_is_a_permutation_and_only_swaps_rear(self):
        for o in dq.CASIO_ORIENTATIONS:
            m = dq.casio_column_map(o)
            self.assertEqual(sorted(m), [0, 1, 2, 3])
            self.assertEqual(m[:2], (0, 1))

    def test_unknown_orientation_raises(self):
        with self.assertRaises(ValueError):
            dq.casio_column_map("sideways")

    def test_layout_never_swaps_channels(self):
        for o in dq.CASIO_ORIENTATIONS:
            ps = sp.ParameterSet({"casio_orientation": o})
            fl, fr, rl, rr = sl.make_preset_layout("desk_quad_rect", params=ps)
            self.assertLess(rl.x, 0.0)
            self.assertGreater(rr.x, 0.0)


class LevelSliderTests(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(dq.quad_group_gains_db(0.0, -4.8, 0.0), (-4.8, 0.0))
        ps = sp.ParameterSet()
        front, rear = dq.quad_level_gains(ps)
        self.assertEqual(rear, 1.0)                                  # exactly unity at defaults
        self.assertAlmostEqual(front, 10 ** (-4.8 / 20.0), places=12)

    def test_common_moves_both_and_keeps_difference(self):
        rng = random.Random(7)
        for _ in range(200):
            a, k = rng.uniform(-40, 0), rng.uniform(-40, 0)
            c1, c2 = rng.uniform(-30, 0), rng.uniform(-30, 0)
            f1, r1 = dq.quad_group_gains_db(c1, a, k)
            f2, r2 = dq.quad_group_gains_db(c2, a, k)
            self.assertAlmostEqual(f2 - f1, c2 - c1, places=12)
            self.assertAlmostEqual(r2 - r1, c2 - c1, places=12)
            self.assertAlmostEqual((f2 - r2) - (f1 - r1), 0.0, places=12)

    def test_ctk_only_moves_rear_and_altec_only_moves_front(self):
        f0, r0 = dq.quad_group_gains_db(-6.0, -3.0, -2.0)
        f1, r1 = dq.quad_group_gains_db(-6.0, -3.0, -9.0)
        self.assertEqual(f1, f0)
        self.assertAlmostEqual(r1 - r0, -7.0, places=12)
        f2, r2 = dq.quad_group_gains_db(-6.0, -10.0, -2.0)
        self.assertEqual(r2, r0)
        self.assertAlmostEqual(f2 - f0, -7.0, places=12)

    def test_clamping_at_range_ends(self):
        self.assertEqual(dq.quad_group_gains_db(+10.0, +10.0, +10.0), (0.0, 0.0))     # never above 0 dB
        self.assertEqual(dq.quad_group_gains_db(-999.0, -999.0, -999.0), (-100.0, -100.0))
        self.assertEqual(dq.quad_group_gains_db(-60.0, -40.0, -40.0), (-100.0, -100.0))

    def test_db_to_gain(self):
        self.assertEqual(dq.db_to_gain(0.0), 1.0)
        self.assertAlmostEqual(dq.db_to_gain(-6.0206), 0.5, places=4)
        self.assertAlmostEqual(dq.db_to_gain(-20.0), 0.1, places=12)

    def test_power_ratio_default(self):
        self.assertAlmostEqual(10.0 * math.log10(6.0 / 2.0), 4.771, places=3)
        self.assertAlmostEqual(sp.PARAM_BY_KEY["quad_level_altec_db"].default, -4.8, places=6)


class RegistryTests(unittest.TestCase):
    def test_group_present_with_all_keys_and_metadata(self):
        self.assertIn("Desk Quad", sp.GROUPS)
        for key in dq.ALL_KEYS:
            spec = sp.PARAM_BY_KEY[key]
            self.assertEqual(spec.group, "Desk Quad", key)
            self.assertTrue(spec.label and spec.description and spec.math_note, key)
            self.assertEqual(spec.validate(spec.default, strict=True), spec.default, key)

    def test_level_ranges_never_above_zero(self):
        for key in dq.LEVEL_KEYS:
            self.assertEqual(sp.PARAM_BY_KEY[key].max, 0.0)
        self.assertEqual(sp.PARAM_BY_KEY["quad_level_common_db"].min, -60.0)
        self.assertEqual(sp.PARAM_BY_KEY["quad_level_altec_db"].min, -40.0)
        self.assertEqual(sp.PARAM_BY_KEY["quad_level_ctk_db"].min, -40.0)

    def test_orientation_default_and_validation(self):
        ps = sp.ParameterSet()
        self.assertEqual(ps["casio_orientation"], "back_panel_to_listener")
        ps["casio_orientation"] = "keys_to_listener"
        self.assertEqual(ps["casio_orientation"], "keys_to_listener")
        ps["casio_orientation"] = "nonsense"
        self.assertEqual(ps["casio_orientation"], "back_panel_to_listener")
        with self.assertRaises(ValueError):
            ps.set("casio_orientation", "nonsense", strict=True)

    def test_level_values_clamp(self):
        ps = sp.ParameterSet()
        ps["quad_level_ctk_db"] = 12.0
        self.assertEqual(ps["quad_level_ctk_db"], 0.0)
        ps["quad_level_common_db"] = -500.0
        self.assertEqual(ps["quad_level_common_db"], -60.0)

    def test_geometry_from_params_converts_cm_to_m(self):
        g = dq.DeskQuadGeometry.from_params(sp.ParameterSet({"dq_rear_spacing_cm": 62.0}))
        self.assertAlmostEqual(g.rear_spacing_m, 0.62, places=12)


class WarningTests(unittest.TestCase):
    def codes(self, **kw):
        return {w.code for w in dq.desk_quad_warnings(dq.DeskQuadGeometry(**kw))}

    def test_unmeasured_spacing_info(self):
        self.assertIn("casio_spacing_unmeasured", self.codes())
        self.assertNotIn("casio_spacing_unmeasured", self.codes(casio_spacing_measured=True))

    def test_rear_too_close(self):
        self.assertIn("rear_too_close", self.codes(rear_distance_m=0.25))
        self.assertNotIn("rear_too_close", self.codes(rear_distance_m=0.30))

    def test_front_angle_wide(self):
        self.assertIn("front_angle_wide", self.codes(front_spacing_m=1.6, front_distance_m=0.7))
        self.assertNotIn("front_angle_wide", self.codes(front_spacing_m=1.4, front_distance_m=0.7))

    def test_height_mismatch(self):
        self.assertIn("height_mismatch", self.codes(front_height_m=1.30, rear_height_m=0.90))
        self.assertNotIn("height_mismatch", self.codes(front_height_m=1.05, rear_height_m=0.90))

    def test_altec_cable_reach(self):
        self.assertIn("altec_cable_reach", self.codes(front_spacing_m=0.9, altec_cable_m=0.8))
        self.assertNotIn("altec_cable_reach", self.codes(front_spacing_m=0.9, altec_cable_m=0.0))
        self.assertNotIn("altec_cable_reach", self.codes(front_spacing_m=0.6, altec_cable_m=0.8))

    def test_default_rectangle_has_only_the_info_warning(self):
        geo = dq.DeskQuadGeometry.from_params(sp.ParameterSet()).for_preset(dq.PRESET_RECT)
        self.assertEqual({w.code for w in dq.desk_quad_warnings(geo)}, {"casio_spacing_unmeasured"})


class MeasurementSheetTests(unittest.TestCase):
    def test_template_is_valid_json_and_only_sets_what_is_known(self):
        with open(TEMPLATE, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        self.assertEqual(data["casio_orientation"], "back_panel_to_listener")
        self.assertEqual(data["levels_db"], {"common": 0.0, "altec": -4.8, "ctk": 0.0})
        upd = dq.load_measurements_file(TEMPLATE)
        self.assertEqual(upd["temperature_c"], 20.0)
        self.assertEqual(upd["quad_level_altec_db"], -4.8)
        for k in ("dq_front_spacing_cm", "dq_rear_spacing_cm", "dq_ear_height_cm"):
            self.assertNotIn(k, upd)            # null = not measured

    def test_filled_sheet_converts(self):
        upd = dq.measurements_to_params({
            "ear_height_cm": 118,
            "altec_left": {"forward_cm": 72, "sideways_cm": -33, "height_cm": 104},
            "altec_right": {"forward_cm": 68, "sideways_cm": 35, "height_cm": 106},
            "altec_cable_length_cm": 150,
            "casio_spacing_cm": 64, "casio_spacing_measured": True,
            "casio_distance_behind_cm": 66, "casio_grille_height_cm": 92,
            "casio_orientation": "keys_to_listener",
            "temperature_c": 25.0,
            "levels_db": {"common": -6, "altec": -5, "ctk": -1},
        })
        self.assertEqual(upd["dq_ear_height_cm"], 118.0)
        self.assertAlmostEqual(upd["dq_front_spacing_cm"], 68.0)
        self.assertAlmostEqual(upd["dq_front_distance_cm"], 70.0)
        self.assertAlmostEqual(upd["dq_front_height_cm"], 105.0)
        self.assertEqual(upd["dq_rear_spacing_cm"], 64.0)
        self.assertTrue(upd["casio_spacing_measured"])
        self.assertEqual(upd["casio_orientation"], "keys_to_listener")
        self.assertEqual(upd["quad_level_common_db"], -6.0)
        self.assertEqual(upd["dq_altec_cable_cm"], 150.0)
        ps = sp.ParameterSet()
        ps.update(upd)
        self.assertEqual(ps["dq_rear_distance_cm"], 66.0)

    def test_bad_orientation_and_non_object_are_rejected_quietly_or_loudly(self):
        self.assertNotIn("casio_orientation", dq.measurements_to_params({"casio_orientation": "x"}))
        with self.assertRaises(ValueError):
            dq.measurements_to_params([1, 2, 3])


class LayoutJsonRoundTripTests(unittest.TestCase):
    def test_desk_quad_settings_survive_layout_json(self):
        sc = SpatialSceneV2()
        sc.layout_preset = "desk_quad_wide"
        sc.params.update({"casio_orientation": "keys_to_listener", "quad_level_common_db": -7.5,
                          "quad_level_altec_db": -3.0, "quad_level_ctk_db": -1.0,
                          "dq_rear_spacing_cm": 61.0, "casio_spacing_measured": True})
        sc.speakers = sl.make_preset_layout("desk_quad_wide", params=sc.params)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "quad.json")
            sl.save_layout_json(path, sc)
            sc2 = sl.load_layout_json(path)
        self.assertEqual(sc2.layout_preset, "desk_quad_wide")
        self.assertEqual(sc2.params["casio_orientation"], "keys_to_listener")
        self.assertEqual(sc2.params["quad_level_common_db"], -7.5)
        self.assertEqual(sc2.params["quad_level_altec_db"], -3.0)
        self.assertEqual(sc2.params["dq_rear_spacing_cm"], 61.0)
        self.assertTrue(sc2.params["casio_spacing_measured"])
        self.assertEqual([s.id for s in sc2.speakers], list(dq.SPEAKER_IDS))

    def test_old_layout_without_desk_quad_keys_still_loads_with_defaults(self):
        sc = SpatialSceneV2()
        old = sl.layout_to_dict(sc)
        for k in dq.ALL_KEYS:
            old["params"].pop(k, None)
        sc2 = sl.apply_layout_dict(SpatialSceneV2(), old)
        self.assertEqual(sc2.params["casio_orientation"], "back_panel_to_listener")
        self.assertEqual(sc2.params["quad_level_altec_db"], -4.8)


if __name__ == "__main__":
    unittest.main()
