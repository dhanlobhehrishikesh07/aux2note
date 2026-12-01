"""Phase 1 tests (Aux2Note Spatial Audio v3):
  * Speaker and listener data models (fields, serialization, orientation_quaternion).
  * Layout presets: stereo (30 deg span from registry), 5.1, 7.1.4, quad, cube, custom.
  * Derived metrics: distance, azimuth, elevation, delay_i = (r_max - r_i)/c,
    gain_i = (r_i / r_ref)^exp using Parameter Registry settings.
  * Acceptance test: click propagation + time alignment makes all speaker arrivals
    coincide at the listener within 1 sample (and equalizes 1/r level).
  * Layout validity warnings: coincident (<0.05 m), too close (<0.30 m),
    sphere hole > 90 deg, listener outside speaker hull.
  * Editing helpers: snap modes (grid & ring) and L<->R mirror symmetry.
  * Save/load standalone layout JSON round-trip.
"""

import math
import os
import tempfile
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
import spatial_layout as sl
import spatial_math as sm
import spatial_params as sp
from spatial_scene import ListenerSpec, SpeakerSpec, SpatialSceneV2


class LayoutPresetAndModelTests(unittest.TestCase):
    def test_all_presets_build_expected_speaker_counts_and_geometry(self):
        expected_counts = {
            "stereo": 2,
            "5.1": 6,
            "7.1.4": 12,
            "quad": 4,
            "cube": 8,
            "custom": 2,
        }
        ps = sp.ParameterSet()
        for name, n_want in expected_counts.items():
            spks = sl.make_preset_layout(name, params=ps, radius_m=2.0)
            self.assertEqual(len(spks), n_want, name)
            # Every speaker aims toward origin and has valid unit aim_vector
            for s in spks:
                self.assertAlmostEqual(sm.norm(s.aim_vector), 1.0, places=5)

        # Stereo respects speaker_span_deg from Parameter Registry (default 30 deg -> +/- 15 deg)
        st = sl.make_preset_layout("stereo", params=ps, radius_m=2.0)
        m = sl.compute_speaker_metrics(st, ListenerSpec(), ps)
        self.assertAlmostEqual(m[0].azimuth_deg, -15.0, places=4)
        self.assertAlmostEqual(m[1].azimuth_deg, +15.0, places=4)

        ps2 = sp.ParameterSet({"speaker_span_deg": 60.0})
        st60 = sl.make_preset_layout("stereo", params=ps2, radius_m=2.0)
        m60 = sl.compute_speaker_metrics(st60, ListenerSpec(), ps2)
        self.assertAlmostEqual(m60[0].azimuth_deg, -30.0, places=4)
        self.assertAlmostEqual(m60[1].azimuth_deg, +30.0, places=4)

    def test_speaker_and_listener_schema_fields(self):
        s = SpeakerSpec("L", -1.0, 2.0, 0.5, delay_ms=1.25, gain_db=-1.5, eq=[{"f": 100, "g": -2}], polarity=-1, enabled=True)
        sd = s.to_dict()
        for field in ("id", "x", "y", "z", "aim_vector", "delay_ms", "gain_db", "eq", "polarity", "enabled"):
            self.assertIn(field, sd)
        s2 = SpeakerSpec.from_dict(sd)
        self.assertEqual(s2.to_dict(), sd)

        lis = ListenerSpec(0.2, -0.3, 1.1)
        lis.set_ypr(yaw_deg=45.0, pitch_deg=10.0, roll_deg=-5.0)
        ld = lis.to_dict()
        for field in ("x", "y", "z", "orientation_quaternion"):
            self.assertIn(field, ld)
        lis2 = ListenerSpec().from_dict(ld)
        np.testing.assert_allclose(lis2.position, lis.position, atol=1e-4)
        np.testing.assert_allclose(lis2.orientation_quaternion, lis.orientation_quaternion, atol=1e-5)


class TimeAlignmentAndClickModelTests(unittest.TestCase):
    def test_derived_delay_and_gain_match_analytic_formulas(self):
        ps = sp.ParameterSet({"temperature_c": 20.0, "ref_distance_m": 1.0, "distance_law_exp": 1.0})
        c = sm.speed_of_sound(20.0)
        lis = ListenerSpec(0.0, 0.0, 0.0)
        # Asymmetric distances: 1.0 m, 2.0 m, 3.5 m
        spks = [
            SpeakerSpec("Near", -1.0, 0.0, 0.0),
            SpeakerSpec("Mid", 0.0, 2.0, 0.0),
            SpeakerSpec("Far", 3.5, 0.0, 0.0),
        ]
        metrics = sl.compute_speaker_metrics(spks, lis, ps)
        # Near: r=1.0, r_max=3.5 -> delay = (3.5 - 1.0)/c * 1000 ms, gain = 1.0/1.0 = 1.0 (0 dB)
        self.assertAlmostEqual(metrics[0].distance_m, 1.0, places=6)
        self.assertAlmostEqual(metrics[0].azimuth_deg, -90.0, places=5)
        self.assertAlmostEqual(metrics[0].auto_delay_ms, (2.5 / c) * 1000.0, places=6)
        self.assertAlmostEqual(metrics[0].auto_gain_lin, 1.0, places=6)
        self.assertAlmostEqual(metrics[0].auto_gain_db, 0.0, places=6)
        # Far: r=3.5 -> delay = 0 ms, gain = 3.5 (20*log10(3.5) dB)
        self.assertAlmostEqual(metrics[2].auto_delay_ms, 0.0, places=6)
        self.assertAlmostEqual(metrics[2].auto_gain_lin, 3.5, places=6)
        self.assertAlmostEqual(metrics[2].auto_gain_db, 20.0 * math.log10(3.5), places=5)

    def test_click_time_alignment_coincides_within_one_sample(self):
        """Phase 1 Acceptance: time alignment makes all speaker arrivals coincide
        at the listener within 1 sample, even for an off-center listener and uneven distances."""
        ps = sp.ParameterSet({"temperature_c": 20.0, "ref_distance_m": 1.0, "distance_law_exp": 1.0})
        spks = [
            SpeakerSpec("L", -1.2, 1.4, 0.0),
            SpeakerSpec("R", +2.6, 1.9, 0.2),
            SpeakerSpec("Ls", -1.8, -1.1, 0.4),
            SpeakerSpec("Rs", +0.9, -2.8, -0.1),
            SpeakerSpec("Top", 0.3, 0.4, 2.2),
        ]
        lis = ListenerSpec(0.35, -0.25, 0.1)

        # Unaligned first: large spread (> 100 samples at 48 kHz)
        unaligned = sl.simulate_aligned_click(spks, lis, sample_rate=48000, params=ps, use_auto_alignment=False)
        self.assertGreater(unaligned["max_spread_samples"], 50.0)

        # Apply auto-alignment onto speakers and simulate with stored delay_ms & gain_db
        sl.apply_auto_alignment(spks, lis, ps)
        aligned = sl.simulate_aligned_click(spks, lis, sample_rate=48000, params=ps, use_auto_alignment=False)
        self.assertLess(aligned["max_spread_samples"], 1.0, f"spread={aligned['max_spread_samples']}")
        # All peak samples coincide within <= 1 sample
        peak_vals = list(aligned["peak_samples"].values())
        self.assertLessEqual(max(peak_vals) - min(peak_vals), 1)
        # All 1/r compensated amplitudes equal ~1.0 at the listener
        for sid, amp in aligned["amplitudes_at_listener"].items():
            self.assertAlmostEqual(amp, 1.0, places=2, msg=sid)
        # Summed impulse concentrates energy at the single aligned arrival time (sum ≈ 5.0)
        self.assertAlmostEqual(float(np.sum(aligned["summed_signal"])), 5.0, places=2)


class LayoutWarningTests(unittest.TestCase):
    def test_surround_presets_have_no_errors_or_hull_warnings(self):
        ps = sp.ParameterSet()
        for preset in ("quad", "5.1", "7.1.4", "cube"):
            spks = sl.make_preset_layout(preset, params=ps, radius_m=2.0)
            warns = sl.check_layout_warnings(spks, ListenerSpec())
            codes = [w.code for w in warns]
            self.assertEqual(codes, [], f"Unexpected warnings for {preset}: {warns}")

    def test_coincident_and_too_close_warnings(self):
        spks = [
            SpeakerSpec("A", 1.0, 1.0, 0.0),
            SpeakerSpec("B", 1.01, 1.0, 0.0),   # 0.01 m -> coincident_speakers
            SpeakerSpec("C", -1.0, 1.0, 0.0),
            SpeakerSpec("D", -1.0, 1.20, 0.0),  # 0.20 m -> too_close (< 0.30 m)
            SpeakerSpec("E", 0.0, -2.0, 0.0),
        ]
        codes = {w.code for w in sl.check_layout_warnings(spks, ListenerSpec())}
        self.assertIn("coincident_speakers", codes)
        self.assertIn("too_close", codes)

    def test_sphere_hole_gt_90_and_listener_outside_hull(self):
        # 3 front-only speakers: huge rear hole (>90 deg) AND listener at origin is outside hull!
        spks = [
            SpeakerSpec("L", -1.0, 2.0, 0.0),
            SpeakerSpec("C", 0.0, 2.2, 0.0),
            SpeakerSpec("R", +1.0, 2.0, 0.0),
        ]
        codes = {w.code for w in sl.check_layout_warnings(spks, ListenerSpec(0.0, 0.0, 0.0))}
        self.assertIn("sphere_hole_gt_90", codes)
        self.assertIn("listener_outside_hull", codes)

        # Move listener outside a quad ring -> listener_outside_hull fires
        quad = sl.make_preset_layout("quad", radius_m=2.0)
        codes_out = {w.code for w in sl.check_layout_warnings(quad, ListenerSpec(0.0, 4.0, 0.0))}
        self.assertIn("listener_outside_hull", codes_out)


class SnapMirrorAndSaveLoadTests(unittest.TestCase):
    def test_snap_modes(self):
        self.assertEqual(sl.snap_position(1.23, -0.44, 0.16, "grid_0.25"), (1.25, -0.5, 0.25))
        self.assertEqual(sl.snap_position(1.23, -0.44, 0.16, "grid_0.1"), (1.2, -0.4, 0.2))
        rx, ry, rz = sl.snap_position(1.0, 1.8, 0.0, "ring_15")
        rho, phi, _ = sm.cartesian_to_cylindrical(rx, ry, rz)
        self.assertAlmostEqual(rho * 4.0, round(rho * 4.0), places=5)
        self.assertAlmostEqual(phi % 15.0, 0.0, places=5)

    def test_mirror_symmetry_moves_partner(self):
        spks = sl.make_preset_layout("7.1.4", radius_m=2.0)
        lis = ListenerSpec(0.0, 0.0, 0.0)
        spk_l = spks[0]  # "L"
        partner = sl.apply_mirror_edit(spks, spk_l, (-1.6, 2.1, 0.3), lis)
        self.assertIsNotNone(partner)
        self.assertEqual(partner.id, "R")
        np.testing.assert_allclose(partner.position, (+1.6, 2.1, 0.3), atol=1e-6)

    def test_save_and_load_layout_json_round_trip(self):
        sc = SpatialSceneV2()
        sc.layout_preset = "7.1.4"
        sc.listener.position = (0.15, -0.2, 0.05)
        sc.listener.set_ypr(yaw_deg=12.0, pitch_deg=-3.0, roll_deg=0.0)
        sc.params["temperature_c"] = 22.5
        sc.params["ref_distance_m"] = 1.5
        sc.speakers = sl.make_preset_layout("7.1.4", params=sc.params, radius_m=2.4, listener_pos=sc.listener.position)
        sl.apply_auto_alignment(sc.speakers, sc.listener, sc.params)

        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "my_studio_714.json")
            sl.save_layout_json(path, sc)
            sc2 = sl.load_layout_json(path)
            self.assertEqual(sc2.layout_preset, "7.1.4")
            self.assertEqual(len(sc2.speakers), 12)
            np.testing.assert_allclose(sc2.listener.position, sc.listener.position, atol=1e-4)
            np.testing.assert_allclose(sc2.listener.orientation_quaternion, sc.listener.orientation_quaternion, atol=1e-5)
            self.assertAlmostEqual(sc2.params["temperature_c"], 22.5, places=4)
            self.assertAlmostEqual(sc2.params["ref_distance_m"], 1.5, places=4)
            for a, b in zip(sc.speakers, sc2.speakers):
                self.assertEqual(a.to_dict(), b.to_dict())

    def test_tab_layout_module_and_camera_projection(self):
        import tab_layout
        cam = tab_layout._LayoutCamera3D()
        pr = cam.project(0.0, 2.0, 0.0, 800, 600)
        self.assertIsNotNone(pr)
        unp = cam.unproject_to_z_plane(pr[0], pr[1], 800, 600, 0.0)
        self.assertIsNotNone(unp)
        self.assertAlmostEqual(unp[0], 0.0, places=3)
        self.assertAlmostEqual(unp[1], 2.0, places=3)
        # Orientation round-trip helper
        q = sm.quat_from_ypr(35.0, -12.0, 8.0)
        y, p, r = tab_layout._quat_to_approx_ypr(q)
        self.assertAlmostEqual(y, 35.0, places=1)
        self.assertAlmostEqual(p, -12.0, places=1)
        self.assertAlmostEqual(r, 8.0, places=1)


if __name__ == "__main__":
    unittest.main()
