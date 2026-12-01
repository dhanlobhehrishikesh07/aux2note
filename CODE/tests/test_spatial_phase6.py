"""Phase 6 tests (Aux2Note Spatial Audio v3):
  * Materials table (all 8 published presets, pressure reflection R = sqrt(1 - alpha),
    openings with enabled = False -> R = 0).
  * Acceptance 1: RT60 within 10 percent of the Sabine / Eyring formula for cuboid
    and sphere test rooms (including V/S = R/3 for sphere, auto Eyring when a_mean > 0.2),
    plus critical distance d_c, Schroeder frequency f_S, and cuboid room eigenmodes.
  * Acceptance 2: First reflection delay equals (r' - r) / c for a one-wall cuboid test
    (5 walls disabled as openings, 1 active reflecting wall); order 1 gives 6 images,
    order 2 gives 24 images, order 3 gives 62 images; auto LOD reduces order at high tracks.
  * Sphere ray tracing: specular reflections via spatial_math.reflect, focus echo near
    2R/c for a centered listener + sphere_focus_echo warning.
  * Acceptance 3: 8-line Householder FDN decay measured by Schroeder backward integration
    matches target RT60 within 10 percent across 0.4 s, 0.8 s, 1.5 s, 2.5 s, plus
    high-frequency damping shortens HF decay relative to low frequencies.
  * Room A vs. Room B comparison & warnings:
      - Headphones ignore Room A entirely
      - Speaker mode triggers room_b_drier_than_a, listener_beyond_dc, er_collision_3ms
  * Live engine & offline export integration with VirtualRoomProcessor + real-time speed.
"""

import math
import time
import unittest

import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
from track import Track
import spatial_export as sexp
import spatial_layout as sl
import spatial_math as sm
import spatial_params as sp
import spatial_room as srm
from spatial_scene import ListenerSpec, RoomSpec, SpatialSceneV2, SurfaceSpec

SR = 48000


class MaterialsAndAcousticsFormulaTests(unittest.TestCase):
    def test_materials_table_and_pressure_reflection(self):
        required = {"concrete", "glass", "plaster", "wood_floor", "carpet", "curtain", "foam", "open_window"}
        self.assertTrue(required.issubset(set(srm.MATERIALS_TABLE.keys())))
        for name in required:
            alpha = srm.material_absorption(name)
            self.assertEqual(len(alpha), 6)
            s = SurfaceSpec("w", name, alpha=alpha)
            R = srm.surface_pressure_reflection(s)
            np.testing.assert_allclose(R, np.sqrt(1.0 - np.asarray(alpha)), atol=1e-9)

        # Disabled surface (opening) gives zero reflection
        s_off = SurfaceSpec("window", "glass", alpha=srm.material_absorption("glass"), enabled=False)
        np.testing.assert_allclose(srm.surface_pressure_reflection(s_off), np.zeros(6), atol=1e-12)

    def test_cuboid_and_sphere_rt60_critical_distance_schroeder_and_modes(self):
        """Phase 6 Acceptance: RT60 within 10% of Sabine/Eyring formulas for test rooms."""
        ps = sp.ParameterSet({"temperature_c": 20.0, "rt60_formula": "auto"})

        # 1) Hard cuboid room (plaster, a_mid = 0.045 <= 0.2 -> Sabine)
        r_hard = srm.make_room_with_material("cuboid", "plaster", L=8.0, W=6.0, H=3.0)
        V_h, S_h = 8.0 * 6.0 * 3.0, 2.0 * (48.0 + 24.0 + 18.0)
        sum_h = srm.analyze_room(r_hard, ps)
        self.assertEqual(sum_h.formula_used, "sabine")
        self.assertAlmostEqual(sum_h.volume_m3, V_h, places=6)
        self.assertAlmostEqual(sum_h.surface_area_m2, S_h, places=6)
        rt_500 = 0.161 * V_h / (S_h * 0.04)
        rt_1k = 0.161 * V_h / (S_h * 0.05)
        rt_expected_h = 0.5 * (rt_500 + rt_1k)
        self.assertLess(abs(sum_h.rt60_mid_sec - rt_expected_h) / rt_expected_h, 1e-6)

        # Critical distance & Schroeder frequency exact formulas
        self.assertAlmostEqual(sum_h.critical_distance_m, 0.057 * math.sqrt(V_h / sum_h.rt60_mid_sec), places=6)
        self.assertAlmostEqual(sum_h.schroeder_freq_hz, 2000.0 * math.sqrt(sum_h.rt60_mid_sec / V_h), places=4)

        # Lowest cuboid axial mode: f(1, 0, 0) = c / (2 * L)
        c = sm.speed_of_sound(20.0)
        self.assertGreater(len(sum_h.modes), 10)
        m0 = sum_h.modes[0]
        self.assertEqual((m0.nx, m0.ny, m0.nz), (1, 0, 0))
        self.assertEqual(m0.kind, "axial")
        self.assertAlmostEqual(m0.freq_hz, c / (2.0 * 8.0), places=5)

        # 2) Absorptive room (carpet/foam, a_mid > 0.2 -> Eyring default)
        r_dead = srm.make_room_with_material("cuboid", "carpet", L=6.0, W=5.0, H=2.6)
        sum_d = srm.analyze_room(r_dead, ps)
        self.assertEqual(sum_d.formula_used, "eyring")
        V_d, S_d = srm.room_volume_and_area(r_dead)
        a_mid_d = 0.5 * (0.57 + 0.69)
        rt_exp_d = 0.161 * V_d / (-S_d * math.log(1.0 - a_mid_d))
        self.assertLess(abs(sum_d.rt60_mid_sec - rt_exp_d) / rt_exp_d, 0.03)

        # 3) Sphere room: V / S = R / 3 and focus echo at 2R / c
        R_sph = 4.0
        r_sph = srm.make_room_with_material("sphere", "concrete", R=R_sph)
        V_s, S_s = srm.room_volume_and_area(r_sph)
        self.assertAlmostEqual(V_s / S_s, R_sph / 3.0, places=9)
        sum_s = srm.analyze_room(r_sph, ps)
        rt_exp_s = 0.161 * (R_sph / 3.0) / 0.02
        self.assertLess(abs(sum_s.rt60_mid_sec - rt_exp_s) / rt_exp_s, 0.01)
        self.assertAlmostEqual(sum_s.focus_echo_ms, (2.0 * R_sph / c) * 1000.0, places=4)


class ImageSourceAndSphereRayTests(unittest.TestCase):
    def test_one_wall_first_reflection_delay_equals_r_prime_minus_r_over_c(self):
        """Phase 6 Acceptance: first reflection delay equals (r' - r)/c for a one-wall test."""
        # Room: W = 6 m (x in [-3, +3]), L = 8 m (y in [-4, +4]), H = 3 m (z in [0, 3])
        # Enable ONLY the right wall (x = +3.0 m) as concrete; disable the other 5 walls!
        surfs = [
            SurfaceSpec("left", "concrete", alpha=srm.material_absorption("concrete"), enabled=False),
            SurfaceSpec("right", "concrete", alpha=srm.material_absorption("concrete"), enabled=True),
            SurfaceSpec("front", "concrete", alpha=srm.material_absorption("concrete"), enabled=False),
            SurfaceSpec("back", "concrete", alpha=srm.material_absorption("concrete"), enabled=False),
            SurfaceSpec("floor", "concrete", alpha=srm.material_absorption("concrete"), enabled=False),
            SurfaceSpec("ceiling", "concrete", alpha=srm.material_absorption("concrete"), enabled=False),
        ]
        room = RoomSpec("cuboid", L=8.0, W=6.0, H=3.0, surfaces=surfs)
        src = (1.0, 2.0, 1.2)
        lis = ListenerSpec(0.0, 0.0, 1.2)
        c = sm.speed_of_sound(20.0)

        taps = srm.compute_cuboid_image_sources(room, src, lis, max_order=1, temperature_c=20.0)
        self.assertEqual(len(taps), 1)
        tap = taps[0]
        # Mirror of x=1.0 across right wall x=+3.0 is x' = 2*3.0 - 1.0 = 5.0 -> image at (5.0, 2.0, 1.2)
        np.testing.assert_allclose(tap.image_pos, (5.0, 2.0, 1.2), atol=1e-9)
        r_direct = sm.distance(src, lis.position)
        r_prime = sm.distance((5.0, 2.0, 1.2), lis.position)
        expected_excess_delay = (r_prime - r_direct) / c
        self.assertAlmostEqual(tap.delay_sec, r_prime / c, places=9)
        self.assertAlmostEqual(tap.relative_delay_sec, expected_excess_delay, places=9)
        # Gain = (1/r') * sqrt(1 - 0.02)
        self.assertAlmostEqual(tap.gain, (1.0 / r_prime) * math.sqrt(0.98), places=6)

        # Also check impulse arrival sample through VirtualRoomProcessor.render_early_reflections_stereo!
        vroom = srm.VirtualRoomProcessor(SR)
        n = 4096
        imp = np.zeros(n, dtype=np.float32)
        imp[100] = 1.0
        er_l, er_r = vroom.render_early_reflections_stereo(imp, taps, crossfade_ms=80.0)
        er_mag = np.sqrt(er_l ** 2 + er_r ** 2)
        pk_idx = int(np.argmax(er_mag))
        expected_idx = 100 + int(round(expected_excess_delay * SR))
        self.assertLessEqual(abs(pk_idx - expected_idx), 1)

    def test_cuboid_image_counts_by_order_and_auto_lod(self):
        room = srm.make_room_with_material("cuboid", "plaster", L=6.0, W=5.0, H=3.0)
        lis = ListenerSpec(0.0, 0.0, 1.2)
        src = (0.5, 1.2, 1.2)
        self.assertEqual(len(srm.compute_cuboid_image_sources(room, src, lis, max_order=1)), 6)
        self.assertEqual(len(srm.compute_cuboid_image_sources(room, src, lis, max_order=2)), 24)
        self.assertEqual(len(srm.compute_cuboid_image_sources(room, src, lis, max_order=3)), 62)

        # Auto LOD scales order down with track count
        self.assertEqual(srm.effective_er_order(3, 4, auto_lod=True), 3)
        self.assertEqual(srm.effective_er_order(3, 16, auto_lod=True), 2)
        self.assertEqual(srm.effective_er_order(3, 40, auto_lod=True), 1)
        self.assertEqual(srm.effective_er_order(3, 100, auto_lod=True), 0)
        self.assertEqual(srm.effective_er_order(3, 100, auto_lod=False), 3)

    def test_sphere_ray_tracing_detects_focus_echo_near_2R_over_c(self):
        R = 3.5
        c = sm.speed_of_sound(20.0)
        room = srm.make_room_with_material("sphere", "concrete", R=R)
        lis = ListenerSpec(0.0, 0.0, 0.0)
        # Source very close to center -> all rays hit shell at distance ~R and focus right back to origin at 2R/c!
        taps = srm.trace_sphere_reflections(room, (0.05, 0.05, 0.0), lis, n_rays=128, max_bounces=2, temperature_c=20.0)
        self.assertGreater(len(taps), 0)
        first_bounce = [t for t in taps if t.order == 1]
        self.assertGreater(len(first_bounce), 0)
        expected_s = (2.0 * R) / c
        self.assertAlmostEqual(first_bounce[0].delay_sec, expected_s, delta=0.002)


class HouseholderFDNTests(unittest.TestCase):
    def test_fdn_schroeder_rt60_within_10_percent_of_target(self):
        """Phase 6 Acceptance: FDN decay measured by Schroeder integration within 10% of target."""
        for target_rt in (0.4, 0.8, 1.5, 2.5):
            fdn = srm.HouseholderFDN(SR, rt60_lo=target_rt, rt60_hi=target_rt, predelay_ms=0.0)
            # Mutually prime delay lines check
            for i in range(len(fdn.delays)):
                for j in range(i + 1, len(fdn.delays)):
                    self.assertEqual(math.gcd(fdn.delays[i], fdn.delays[j]), 1)

            n_ir = int(SR * (target_rt * 1.3 + 0.25))
            imp = np.zeros(n_ir, dtype=np.float32)
            imp[0] = 1.0
            out_l = np.zeros(n_ir, dtype=np.float32)
            for pos in range(0, n_ir, 256):
                n = min(256, n_ir - pos)
                l_blk, _ = fdn.process_block(imp[pos:pos + n])
                out_l[pos:pos + n] = l_blk

            measured = srm.measure_schroeder_rt60(out_l, SR)
            rel_err = abs(measured - target_rt) / target_rt
            self.assertLess(rel_err, 0.10,
                            f"Target RT60={target_rt:.2f}s, Schroeder measured={measured:.3f}s (err {rel_err*100:.1f}%)")

    def test_fdn_per_band_damping_and_realtime_speed(self):
        # Shorter HF RT60 (0.4 s) vs LF RT60 (1.8 s) -> high-freq energy decays much faster
        fdn = srm.HouseholderFDN(SR, rt60_lo=1.8, rt60_hi=0.4)
        n = int(SR * 1.2)
        imp = np.zeros(n, dtype=np.float32)
        imp[0] = 1.0
        out_l, _ = fdn.process_block(imp)
        # Compare late-tail spectrum [0.5s..1.0s] low (<500 Hz) vs high (>4000 Hz)
        tail = out_l[int(0.5 * SR):int(1.0 * SR)].astype(np.float64)
        spec = np.abs(np.fft.rfft(tail))
        freqs = np.fft.rfftfreq(len(tail), d=1.0 / SR)
        lo_e = float(np.mean(spec[(freqs >= 100) & (freqs <= 500)] ** 2))
        hi_e = float(np.mean(spec[(freqs >= 4000) & (freqs <= 12000)] ** 2))
        self.assertGreater(lo_e, hi_e * 5.0)

        # Real-time speed: shared 8-line FDN block 256 must run well under 1 ms
        x = np.random.RandomState(6).randn(256).astype(np.float32) * 0.05
        fdn.process_block(x)
        ts = []
        for _ in range(50):
            t0 = time.perf_counter()
            fdn.process_block(x)
            ts.append((time.perf_counter() - t0) * 1000.0)
        self.assertLess(float(np.median(ts)), 1.0)


class RoomAvsRoomBAndIntegrationTests(unittest.TestCase):
    def test_room_a_vs_room_b_warnings_and_headphone_ignore(self):
        # Reverb-heavy Room A (concrete 6x5x3 m) vs dry Room B (foam 6x5x3 m)
        room_a = srm.make_room_with_material("cuboid", "concrete", L=6.0, W=5.0, H=3.0)
        room_b_dry = srm.make_room_with_material("cuboid", "foam", L=6.0, W=5.0, H=3.0)
        # Speakers at 2.5 m -> beyond Room A's small d_c (~0.45 m) and identical dims -> ER collision within 3 ms!
        spks = sl.make_preset_layout("stereo", radius_m=2.5)
        lis = ListenerSpec(0.0, 0.0, 1.2)

        # 1) Speaker mode: triggers all 3 Room A vs Room B warnings!
        ps_spk = sp.ParameterSet({"output_mode": "stereo_speakers", "room_b_enabled": True})
        cmp_spk = srm.compare_room_a_vs_room_b(room_a, room_b_dry, speakers=spks, listener=lis, params=ps_spk)
        self.assertFalse(cmp_spk.ignored_room_a)
        codes = {w.code for w in cmp_spk.warnings}
        self.assertIn("room_b_drier_than_a", codes)
        self.assertIn("listener_beyond_dc", codes)
        self.assertIn("er_collision_3ms", codes)

        # 2) Headphones mode: ignores Room A completely -> zero Room A warnings!
        ps_hp = sp.ParameterSet({"output_mode": "headphones", "room_b_enabled": True})
        cmp_hp = srm.compare_room_a_vs_room_b(room_a, room_b_dry, speakers=spks, listener=lis, params=ps_hp)
        self.assertTrue(cmp_hp.ignored_room_a)
        self.assertEqual(cmp_hp.warnings, ())

        # 3) Sphere Room B triggers focus echo warning even on headphones
        room_b_sph = srm.make_room_with_material("sphere", "plaster", R=4.0)
        cmp_sph = srm.compare_room_a_vs_room_b(room_a, room_b_sph, speakers=spks, listener=lis, params=ps_hp)
        self.assertIn("sphere_focus_echo", {w.code for w in cmp_sph.warnings})

    def test_live_engine_and_export_with_v3_fdn_room_b(self):
        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.params["panner"] = "vbap"
        e.spatial_scene.params["room_b_enabled"] = True
        e.spatial_scene.params["late_enabled"] = True
        e.spatial_scene.params["wet"] = 0.35
        e.spatial_scene.room_b = srm.make_room_with_material("cuboid", "plaster", L=7.0, W=5.5, H=3.0)

        t = Track("RoomTest", SR)
        t.load_from_array(sine(SR // 4, SR, freq=440.0, amp=0.3), 0)
        t.spatial.enabled = True
        t.spatial.mode = "orbit_cw"
        t.spatial.room_send = 0.5
        e.add_track(t)
        e.play()
        l, r = run_blocks(e, np.zeros(256 * 24, dtype=np.float32), block=256)
        self.assertTrue(np.all(np.isfinite(l)) and np.all(np.isfinite(r)))
        self.assertGreater(float(np.max(np.abs(l))), 0.05)

        sc = e.spatial_scene.clone()
        st = sexp.render_spatial_stereo([t], SR, scene=sc, listening_mode="headphones", extra_tail_sec=0.3)
        self.assertTrue(np.all(np.isfinite(st)))
        # Verify FDN tail rings smoothly past the 0.25 s dry clip into the tail!
        tail_rms = float(np.sqrt(np.mean(st[int(0.32 * SR):int(0.45 * SR)] ** 2)))
        self.assertGreater(tail_rms, 1e-4)


if __name__ == "__main__":
    unittest.main()
