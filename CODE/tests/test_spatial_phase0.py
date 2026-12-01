"""Phase 0 tests (Aux2Note Spatial Audio v3):
  * spatial_math.py: coordinate round-trips (< 1e-9), quaternions vs matrices,
    SLERP, 4x4 homogeneous transforms, specular reflection, speed of sound,
    and analytic Woodworth ITD at +90 deg.
  * spatial_params.py: full Parameter Registry schema, validation, clamping,
    and ParameterSet serialization.
  * spatial_scene.py: v2 scene model, v1 -> v2 migration (`panner = "legacy"`),
    and source kinematics velocity check against exact analytic circular orbit.
  * Golden spatial audio test: v1-migrated scene matches golden legacy audio
    within tolerance 1e-5.
"""

import math
import os
import unittest
import numpy as np

from tests import _stubs  # noqa: F401
import spatial_math as sm
import spatial_params as sp
import spatial_scene as ss
import spatial_audio as sa
from tools.golden_spatial import CASES as GOLDEN_CASES, OUT as GOLDEN_PATH, render_case


class SpatialMathTests(unittest.TestCase):
    def test_speed_of_sound_and_woodworth_itd_at_90_deg(self):
        c20 = sm.speed_of_sound(20.0)
        self.assertAlmostEqual(c20, 343.42, places=6)
        self.assertAlmostEqual(sm.speed_of_sound(0.0), 331.3, places=6)

        # Analytic check: source at +90 deg -> positive ITD ≈ 0.654 ms (~0.66 ms)
        itd_right = sm.woodworth_itd(+90.0, elevation_deg=0.0, temperature_c=20.0)
        expected = (0.0875 / 343.42) * (1.0 + math.pi / 2.0)
        self.assertAlmostEqual(itd_right, expected, places=12)
        self.assertAlmostEqual(itd_right * 1000.0, 0.655, delta=0.015)

        # Symmetry: -90 deg gives exact negative, 0 deg gives 0
        self.assertAlmostEqual(sm.woodworth_itd(-90.0), -itd_right, places=12)
        self.assertAlmostEqual(sm.woodworth_itd(0.0), 0.0, places=12)
        # At +90 deg overhead (+90 el) ITD is 0
        self.assertAlmostEqual(sm.woodworth_itd(90.0, elevation_deg=90.0), 0.0, places=12)

    def test_spherical_cartesian_round_trip_under_1e_9(self):
        for az in (-179.5, -135.0, -90.0, -30.0, 0.0, 30.0, 90.0, 142.3, 180.0):
            for el in (-75.0, -30.0, 0.0, 22.5, 60.0, 89.0):
                for dist in (0.25, 1.0, 4.75, 12.0):
                    x, y, z = sm.spherical_to_cartesian(az, el, dist)
                    az2, el2, d2 = sm.cartesian_to_spherical(x, y, z)
                    x2, y2, z2 = sm.spherical_to_cartesian(az2, el2, d2)
                    self.assertLess(abs(d2 - dist), 1e-9)
                    self.assertLess(abs(el2 - el), 1e-9)
                    self.assertLess(abs(sm.wrap_deg(az2 - az)), 1e-9)
                    self.assertLess(sm.distance((x, y, z), (x2, y2, z2)), 1e-9)

    def test_cylindrical_cartesian_round_trip_under_1e_9(self):
        for rho in (0.1, 1.5, 5.2):
            for phi in (-150.0, -90.0, 0.0, 45.0, 90.0, 180.0):
                for z in (-2.0, 0.0, 3.3):
                    x, y, zc = sm.cylindrical_to_cartesian(rho, phi, z)
                    r2, p2, z2 = sm.cartesian_to_cylindrical(x, y, zc)
                    self.assertLess(abs(r2 - rho), 1e-9)
                    self.assertLess(abs(sm.wrap_deg(p2 - phi)), 1e-9)
                    self.assertLess(abs(z2 - z), 1e-9)

    def test_quaternion_rotation_matches_matrix_rotation(self):
        rng = np.random.RandomState(42)
        for _ in range(25):
            axis = rng.randn(3)
            angle = rng.uniform(-math.pi, math.pi)
            q = sm.quat_from_axis_angle(axis, angle)
            R = sm.quat_to_matrix3(q)
            # Orthogonality & right-handedness
            np.testing.assert_allclose(R.T @ R, np.eye(3), atol=1e-12)
            self.assertAlmostEqual(float(np.linalg.det(R)), 1.0, places=12)
            # Round-trip matrix -> quat -> matrix
            q_back = sm.matrix3_to_quat(R)
            np.testing.assert_allclose(sm.quat_to_matrix3(q_back), R, atol=1e-12)
            # Vector rotation equivalence
            v = rng.randn(3) * 5.0
            vq = sm.quat_rotate_vec(q, v)
            vm = R @ v
            np.testing.assert_allclose(vq, vm, atol=1e-12)

    def test_yaw_pitch_roll_convention(self):
        # Yaw +90 deg turns front (+Y) to right (+X)
        q_yaw90 = sm.quat_from_ypr(yaw_deg=90.0)
        v = sm.quat_rotate_vec(q_yaw90, (0.0, 1.0, 0.0))
        np.testing.assert_allclose(v, (1.0, 0.0, 0.0), atol=1e-12)
        # Pitch +90 deg turns front (+Y) to up (+Z)
        q_pitch90 = sm.quat_from_ypr(pitch_deg=90.0)
        v2 = sm.quat_rotate_vec(q_pitch90, (0.0, 1.0, 0.0))
        np.testing.assert_allclose(v2, (0.0, 0.0, 1.0), atol=1e-12)

    def test_slerp_endpoints_midpoint_and_shortest_arc(self):
        q0 = sm.quat_identity()
        q1 = sm.quat_from_axis_angle((0.0, 0.0, 1.0), math.pi / 2.0)
        np.testing.assert_allclose(sm.quat_slerp(q0, q1, 0.0), q0, atol=1e-12)
        np.testing.assert_allclose(sm.quat_slerp(q0, q1, 1.0), q1, atol=1e-12)
        qmid = sm.quat_slerp(q0, q1, 0.5)
        expected_mid = sm.quat_from_axis_angle((0.0, 0.0, 1.0), math.pi / 4.0)
        np.testing.assert_allclose(sm.quat_to_matrix3(qmid), sm.quat_to_matrix3(expected_mid), atol=1e-12)
        # Antipodal quaternion -q1 represents same rotation: SLERP must take shortest arc
        qmid_neg = sm.quat_slerp(q0, -q1, 0.5)
        np.testing.assert_allclose(sm.quat_to_matrix3(qmid_neg), sm.quat_to_matrix3(expected_mid), atol=1e-12)

    def test_homogeneous_transform_and_world_listener_round_trip(self):
        pos = (1.5, -2.0, 1.2)
        q = sm.quat_from_ypr(yaw_deg=90.0, pitch_deg=15.0, roll_deg=-10.0)
        M = sm.make_transform(pos, q)
        Minv = sm.invert_transform(M)
        np.testing.assert_allclose(M @ Minv, np.eye(4), atol=1e-12)

        p_world = (4.0, 1.0, 2.5)
        p_loc = sm.world_to_listener(p_world, pos, q)
        p_back = sm.listener_to_world(p_loc, pos, q)
        np.testing.assert_allclose(p_back, p_world, atol=1e-12)

        # Pure yaw +90 deg at origin: a world point at +X (right) is now directly in FRONT (+Y) of listener!
        p_front = sm.world_to_listener((3.0, 0.0, 0.0), (0.0, 0.0, 0.0), sm.quat_from_ypr(yaw_deg=90.0))
        np.testing.assert_allclose(p_front, (0.0, 3.0, 0.0), atol=1e-12)

        # Batch transform matches single transform
        pts = np.array([[1.0, 2.0, 3.0], [-4.0, 0.5, 1.2]], dtype=np.float64)
        batch = sm.transform_points(M, pts)
        for i in range(len(pts)):
            np.testing.assert_allclose(batch[i], sm.transform_point(M, pts[i]), atol=1e-12)

    def test_specular_reflection_formula(self):
        # 45 deg ray hitting floor (normal +Z) bounces upward with same length
        d = (1.0, 0.0, -1.0)
        r = sm.reflect(d, (0.0, 0.0, 5.0))   # non-unit normal normalized automatically
        np.testing.assert_allclose(r, (1.0, 0.0, 1.0), atol=1e-12)
        self.assertAlmostEqual(sm.norm(r), sm.norm(d), places=12)


class ParameterRegistryTests(unittest.TestCase):
    EXPECTED_KEYS = {
        "output_mode", "temperature_c", "humidity_pct", "stage_radius_m",
        "panner", "vbap_norm", "vbap_spread_deg",
        "distance_law_exp", "ref_distance_m", "min_distance_m",
        "doppler_enabled", "doppler_strength", "max_delay_ms",
        "frac_delay_order", "hrtf_source", "itd_scale",
        "xtc_beta", "speaker_span_deg",
        "directivity_a", "width_deg",
        "room_b_enabled", "er_order", "late_enabled", "wet",
        "roomA_comp_enabled", "comp_max_cut_db", "comp_max_boost_db",
        "xover_hz", "lfe_gain_db",
        "limiter_ceiling_dbtp", "limiter_lookahead_ms",
        "head_tracking", "head_smooth_hz",
    }

    def test_all_guide_section_24_parameters_present_with_metadata(self):
        self.assertTrue(self.EXPECTED_KEYS.issubset(set(sp.PARAM_BY_KEY.keys())))
        for spec in sp.PARAM_REGISTRY:
            meta = spec.to_meta_dict()
            for field in ("key", "label", "unit", "min", "max", "default", "description", "math_note"):
                self.assertIn(field, meta)
            self.assertTrue(spec.label and spec.description and spec.math_note, spec.key)
            # Default itself must pass strict validation
            self.assertEqual(spec.validate(spec.default, strict=True), spec.default, spec.key)

    def test_validation_clamping_and_strict_mode(self):
        ps = sp.ParameterSet()
        # Clamping in non-strict mode
        ps["temperature_c"] = 999.0
        self.assertEqual(ps["temperature_c"], 45.0)
        ps["wet"] = -0.5
        self.assertEqual(ps["wet"], 0.0)
        ps["er_order"] = 10
        self.assertEqual(ps["er_order"], 3)
        ps["frac_delay_order"] = "7"
        self.assertEqual(ps["frac_delay_order"], 7)
        # Invalid enum falls back to default in non-strict mode
        ps["panner"] = "nonsense"
        self.assertEqual(ps["panner"], "vbap")
        # Strict mode raises on bad value
        with self.assertRaises(ValueError):
            ps.set("panner", "nonsense", strict=True)
        with self.assertRaises(ValueError):
            ps.set("temperature_c", 999.0, strict=True)

    def test_parameter_set_round_trip_and_diff(self):
        ps = sp.ParameterSet()
        self.assertEqual(ps.diff_from_defaults(), {})
        ps["doppler_enabled"] = True
        ps["xover_hz"] = 100.0
        self.assertEqual(ps.diff_from_defaults(), {"doppler_enabled": True, "xover_hz": 100.0})
        ps2 = sp.ParameterSet().from_dict(ps.to_dict())
        self.assertEqual(ps2.to_dict(), ps.to_dict())


class SpatialSceneAndMigrationTests(unittest.TestCase):
    def test_v2_scene_round_trip(self):
        sc = ss.SpatialSceneV2()
        sc.listener.position = (0.5, -0.3, 1.1)
        sc.listener.set_orientation(sm.quat_from_ypr(yaw_deg=35.0))
        sc.params["panner"] = "ambisonic"
        sc.params["xover_hz"] = 95.0
        sc.room_b.L, sc.room_b.W, sc.room_b.H = 8.0, 6.0, 3.5
        d = sc.to_dict()
        self.assertEqual(d["spatial_version"], 2)
        sc2 = ss.SpatialSceneV2().from_dict(d)
        self.assertEqual(sc2.to_dict(), d)

    def test_v1_scene_migration_preserves_settings_and_uses_legacy_panner(self):
        v1 = {
            "enabled": True,
            "listening_mode": "laptop",
            "master_rotation_deg": 45.0,
            "master_spin_rpm": 2.5,
            "room_wet": 0.35,
            "room_size": 0.7,
            "stage_radius": 6.5,
        }
        sc = ss.SpatialSceneV2().from_dict(v1)
        self.assertEqual(sc.spatial_version, 2)
        self.assertEqual(sc.params["panner"], "legacy")
        self.assertEqual(sc.params["output_mode"], "stereo_speakers")
        self.assertEqual(sc.listening_mode, "laptop")
        self.assertAlmostEqual(sc.room_wet, 0.35, places=6)
        self.assertAlmostEqual(sc.params["wet"], 0.35, places=6)
        self.assertAlmostEqual(sc.room_size, 0.7, places=6)
        self.assertAlmostEqual(sc.stage_radius, 6.5, places=6)
        self.assertAlmostEqual(sc.master_rotation_deg, 45.0, places=6)
        self.assertAlmostEqual(sc.master_spin_rpm, 2.5, places=6)
        self.assertFalse(sc.params["doppler_enabled"])
        self.assertFalse(sc.params["roomA_comp_enabled"])

    def test_source_kinematics_velocity_matches_analytic_circular_orbit(self):
        # Pure horizontal circle: R = 3.0 m, 10 RPM -> omega = 2*pi*(10/60) = pi/3 rad/s
        # Exact speed ||v|| = omega * R = pi m/s, tangential to circle and perpendicular to position!
        cfg = sa.SpatialConfig()
        cfg.enabled = True
        cfg.mode = "orbit_cw"
        cfg.azimuth_deg = 0.0
        cfg.elevation_deg = 0.0
        cfg.orbit_radius = 3.0
        cfg.distance = 3.0
        cfg.orbit_eccentricity = 0.0
        cfg.orbit_tilt_deg = 0.0
        cfg.height_amp = 0.0
        cfg.speed_rpm = 10.0

        omega = 2.0 * math.pi * (10.0 / 60.0)
        kin = cfg.evaluate_kinematics(t_sec=1.25, listener_pos=(0.0, 0.0, 0.0))
        speed = sm.norm(kin.velocity)
        self.assertAlmostEqual(speed, omega * 3.0, places=4)
        # Velocity is perpendicular to radius vector
        self.assertAlmostEqual(sm.dot(kin.position, kin.velocity), 0.0, places=4)
        # Facing points directly back toward listener at origin: facing == -normalize(position)
        expected_facing = -sm.normalize(kin.position)
        np.testing.assert_allclose(kin.facing, expected_facing, atol=1e-9)

        # Static source has zero velocity
        cfg.mode = "static"
        kin_static = cfg.evaluate_kinematics(t_sec=0.5)
        np.testing.assert_allclose(kin_static.velocity, (0.0, 0.0, 0.0), atol=1e-9)


@unittest.skipUnless(os.path.exists(GOLDEN_PATH), "spatial golden baseline missing")
class GoldenSpatialLegacyTests(unittest.TestCase):
    def test_migrated_v1_legacy_scene_matches_golden_within_1e_5(self):
        ref = np.load(GOLDEN_PATH)
        for case in GOLDEN_CASES:
            with self.subTest(case=case):
                got = render_case(case, use_migrated_v2=True)
                err = float(np.max(np.abs(got - ref[case])))
                self.assertLess(err, 1e-5, f"{case}: max error {err:.3e}")



class ProjectIoV1MigrationTests(unittest.TestCase):
    """Test saving v2 .llproj and loading legacy v1 .llproj files without changing sound."""

    def _import_project_io_with_wav_fallback(self):
        """Import project_io; if soundfile is absent (headless CI), provide a tiny
        scipy.io.wavfile-backed shim solely for this test."""
        try:
            import project_io
            return project_io, None
        except ModuleNotFoundError:
            import sys as _sys
            import types as _types
            from scipy.io import wavfile as _wf

            shim = _types.ModuleType("soundfile")

            def _write(fileobj, data, sr, format="WAV", subtype="FLOAT"):
                _wf.write(fileobj, int(sr), np.asarray(data, dtype=np.float32))

            def _read(fileobj, dtype="float32", always_2d=False):
                sr, arr = _wf.read(fileobj)
                arr = np.asarray(arr, dtype=np.float32)
                return arr, int(sr)

            shim.write = _write
            shim.read = _read
            _sys.modules["soundfile"] = shim
            import project_io
            return project_io, "soundfile"

    def test_v1_llproj_loads_and_migrates_to_v2_with_legacy_panner(self):
        import io as _io
        import json as _json
        import tempfile as _tf
        import zipfile as _zf
        import sys as _sys
        from scipy.io import wavfile as _wf
        from tests.fake_stream import make_engine, sine

        pio, added_mod = self._import_project_io_with_wav_fallback()
        try:
            with _tf.TemporaryDirectory() as td:
                # 1. Craft a genuine v1 .llproj (no spatial_version field anywhere)
                v1_path = os.path.join(td, "legacy_v1.llproj")
                wav_buf = _io.BytesIO()
                _wf.write(wav_buf, 48000, sine(2400, 48000, freq=440.0, amp=0.25))
                v1_json = {
                    "version": 1,
                    "app_version": "2.0",
                    "sample_rate": 48000,
                    "loop_enabled": True,
                    "loop_start": 0,
                    "loop_end": 2400,
                    "master_gain": 0.9,
                    "spatial_scene": {
                        "enabled": True,
                        "listening_mode": "laptop",
                        "master_rotation_deg": 15.0,
                        "master_spin_rpm": 1.0,
                        "room_wet": 0.30,
                        "room_size": 0.6,
                        "stage_radius": 5.5,
                    },
                    "tracks": [{
                        "id": "trk01",
                        "name": "Guitar",
                        "gain": 0.8,
                        "pan": 0.0,
                        "mute": False,
                        "solo": False,
                        "offset": 0,
                        "loop_enabled": False,
                        "audio_file": "track_00_trk01.wav",
                        "spatial": {
                            "enabled": True,
                            "mode": "orbit_cw",
                            "azimuth_deg": 45.0,
                            "elevation_deg": 10.0,
                            "distance": 2.4,
                            "speed_rpm": 5.0,
                        },
                    }],
                }
                with _zf.ZipFile(v1_path, "w") as zf:
                    zf.writestr("track_00_trk01.wav", wav_buf.getvalue())
                    zf.writestr("project.json", _json.dumps(v1_json))

                tracks, transport = pio.load_project(v1_path)
                self.assertEqual(len(tracks), 1)
                self.assertEqual(transport["spatial_version"], 1)
                sc_dict = transport["spatial_scene"]
                self.assertEqual(sc_dict["spatial_version"], 2)
                self.assertEqual(sc_dict["params"]["panner"], "legacy")
                self.assertEqual(sc_dict["params"]["output_mode"], "stereo_speakers")
                self.assertAlmostEqual(sc_dict["room_wet"], 0.30, places=5)
                self.assertTrue(tracks[0].spatial.enabled)
                self.assertEqual(tracks[0].spatial.mode, "orbit_cw")

                # 2. Save a v2 .llproj via save_project and reload it
                v2_path = os.path.join(td, "new_v2.llproj")
                eng = make_engine(48000, 128)
                eng.spatial_scene = ss.SpatialSceneV2().from_dict(sc_dict)
                eng.add_track(tracks[0])
                pio.save_project(v2_path, eng)

                tracks2, transport2 = pio.load_project(v2_path)
                self.assertEqual(transport2["spatial_version"], 2)
                self.assertEqual(transport2["spatial_scene"]["spatial_version"], 2)
                self.assertEqual(transport2["spatial_scene"]["params"]["panner"], "legacy")
                self.assertEqual(len(tracks2), 1)
        finally:
            if added_mod is not None:
                _sys.modules.pop(added_mod, None)


if __name__ == "__main__":
    unittest.main()
