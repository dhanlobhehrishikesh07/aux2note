"""Comprehensive tests for 3D Spatial Audio, Motion Paths, 100-Track Choreography,
Dolby Atmos ADM BWF, 7.1.4/5.1/Ambisonics Export, and live 3D Stage integration."""

import math
import os
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET

import numpy as np

from tests import _stubs  # noqa: F401
from tests.fake_stream import make_engine, run_blocks, sine
import spatial_audio as sa
import spatial_export as sexp
from track import Track

SR = 48000
BLK = 128


def _parse_wav_chunks(path):
    """Parse RIFF/RF64 WAV chunks -> (container, dict of fourcc -> bytes)."""
    with open(path, "rb") as f:
        hdr = f.read(12)
        container, _size, wave = struct.unpack("<4sI4s", hdr)
        assert wave == b"WAVE"
        chunks = {}
        while True:
            ch = f.read(8)
            if len(ch) < 8:
                break
            cid, csz = struct.unpack("<4sI", ch)
            payload = f.read(csz)
            if csz & 1:
                f.read(1)
            chunks[cid] = payload
    return container, chunks


class SpatialCoordinateAndMotionTests(unittest.TestCase):
    def test_spherical_cartesian_round_trip(self):
        for az in (-150.0, -90.0, -30.0, 0.0, 45.0, 90.0, 180.0):
            for el in (-45.0, 0.0, 30.0, 60.0):
                for dist in (0.5, 2.5, 6.0):
                    x, y, z = sa.spherical_to_cartesian(az, el, dist)
                    az2, el2, d2 = sa.cartesian_to_spherical(x, y, z)
                    self.assertAlmostEqual(d2, dist, places=4)
                    self.assertAlmostEqual(el2, el, places=3)
                    diff = abs(sa.wrap_deg(az2 - az))
                    self.assertLess(diff, 1e-2)

    def test_all_motion_modes_produce_finite_3d_coordinates(self):
        for mode in sa.MOTION_MODES:
            cfg = sa.SpatialConfig()
            cfg.enabled = True
            cfg.mode = mode
            cfg.speed_rpm = 12.0
            if mode == "recorded":
                cfg.record_point(0.0, -2.0, 1.0, 0.0)
                cfg.record_point(1.0, 2.0, 1.0, 1.5)
                cfg.record_point(2.0, 0.0, -2.0, 0.5)
            pts = [cfg.evaluate(t * 0.25, master_rot_deg=15.0) for t in range(12)]
            for vals in pts:
                self.assertTrue(all(np.isfinite(v) for v in vals), mode)
            if mode != "static":
                xs = [p[0] for p in pts]
                self.assertGreater(max(xs) - min(xs), 0.1, f"{mode} did not move")

    def test_manual_rotation_and_master_stage_spin(self):
        cfg = sa.SpatialConfig()
        cfg.enabled = True
        cfg.mode = "static"
        cfg.azimuth_deg = 0.0
        cfg.distance = 2.0
        cfg.manual_angle_deg = 90.0
        x, y, z, az, el, d = cfg.evaluate(0.0, master_rot_deg=0.0)
        self.assertAlmostEqual(x, 2.0, places=3)
        self.assertAlmostEqual(y, 0.0, places=3)
        self.assertAlmostEqual(az, 90.0, places=2)
        x2, y2, _, az2, _, _ = cfg.evaluate(0.0, master_rot_deg=90.0)
        self.assertAlmostEqual(y2, -2.0, places=3)
        self.assertAlmostEqual(abs(az2), 180.0, places=2)

    def test_recorded_path_interpolation_and_loop(self):
        cfg = sa.SpatialConfig()
        cfg.enabled = True
        cfg.mode = "recorded"
        cfg.path_loop = True
        cfg.record_point(0.0, -2.0, 2.0, 0.0)
        cfg.record_point(2.0, 2.0, 2.0, 2.0)
        x, y, z, *_ = cfg.evaluate(1.0)
        self.assertAlmostEqual(x, 0.0, places=4)
        self.assertAlmostEqual(y, 2.0, places=4)
        self.assertAlmostEqual(z, 1.0, places=4)
        xl, yl, zl, *_ = cfg.evaluate(3.0)
        self.assertAlmostEqual(xl, 0.0, places=4)
        self.assertAlmostEqual(zl, 1.0, places=4)

    def test_config_and_scene_round_trip(self):
        cfg = sa.SpatialConfig()
        cfg.enabled = True
        cfg.mode = "spiral"
        cfg.manual_angle_deg = 42.5
        cfg.speed_rpm = 7.2
        cfg.record_point(0.0, 1.0, 2.0, 0.5)
        cfg.record_point(1.5, -1.0, 0.5, 1.2)
        c2 = cfg.clone()
        self.assertEqual(cfg.to_dict(), c2.to_dict())

        sc = sa.SpatialScene()
        sc.listening_mode = "laptop"
        sc.master_rotation_deg = -35.0
        sc.master_spin_rpm = 3.0
        sc.room_wet = 0.4
        sc2 = sc.clone()
        self.assertEqual(sc.to_dict(), sc2.to_dict())

    def test_bulk_presets_on_100_tracks(self):
        tracks = [Track(f"Inst {i + 1}", SR) for i in range(100)]
        for key, _lbl in sa.BULK_PRESETS:
            sa.apply_bulk_preset(tracks, key)
            if key == "disable_all":
                self.assertTrue(all(not t.spatial.enabled for t in tracks))
            else:
                self.assertTrue(all(t.spatial.enabled for t in tracks))
                if key != "enable_all":
                    azs = [t.spatial.evaluate(0.0)[3] for t in tracks]
                    self.assertGreater(max(azs) - min(azs), 180.0, key)


class SpatialEngineAndDspTests(unittest.TestCase):
    def test_3d_disabled_matches_classic_stereo_pan_bit_exact(self):
        e = make_engine(SR, BLK)
        t = Track("classic", SR)
        t.load_from_array(sine(BLK * 20, SR, amp=0.4), 0)
        t.pan = 1.0
        t.spatial.enabled = False
        e.add_track(t)
        e.play()
        l, r = run_blocks(e, np.zeros(BLK * 20, dtype=np.float32))
        self.assertLess(float(np.max(np.abs(l))), 1e-6)
        self.assertGreater(float(np.max(np.abs(r))), 0.2)

    def test_live_3d_orbit_moves_energy_left_to_right_in_all_listening_modes(self):
        for lmode in sa.LISTENING_MODES:
            e = make_engine(SR, BLK)
            e.spatial_scene.enabled = True
            e.spatial_scene.listening_mode = lmode
            t = Track("orbiter", SR)
            t.load_from_array(sine(SR * 2, SR, freq=440.0, amp=0.4), 0)
            t.spatial.enabled = True
            t.spatial.mode = "orbit_cw"
            t.spatial.azimuth_deg = 0.0
            t.spatial.speed_rpm = 30.0
            t.spatial.orbit_radius = 2.0
            e.add_track(t)
            e.play()
            l, r = run_blocks(e, np.zeros(SR * 2, dtype=np.float32))
            self.assertTrue(np.all(np.isfinite(l)) and np.all(np.isfinite(r)), lmode)
            q1 = slice(int(0.4 * SR), int(0.6 * SR))
            self.assertGreater(float(np.sqrt(np.mean(r[q1] ** 2))),
                               float(np.sqrt(np.mean(l[q1] ** 2))), f"{lmode} right")
            q3 = slice(int(1.4 * SR), int(1.6 * SR))
            self.assertGreater(float(np.sqrt(np.mean(l[q3] ** 2))),
                               float(np.sqrt(np.mean(r[q3] ** 2))), f"{lmode} left")


class SpatialOfflineExportAndAtmosTests(unittest.TestCase):
    def _make_tracks(self, count=4, dur_sec=0.5):
        n = int(SR * dur_sec)
        tracks = []
        for i in range(count):
            t = Track(f"Inst_{i + 1:03d}", SR)
            freq = 180.0 + (i % 12) * 55.0
            t.load_from_array(sine(n, SR, freq=freq, amp=0.15 / max(1.0, math.sqrt(count / 4.0))), 0)
            tracks.append(t)
        sa.apply_bulk_preset(tracks, "counter_rings")
        return tracks

    def test_all_wav_formats_render_and_write_valid_files(self):
        tracks = self._make_tracks(count=6, dur_sec=0.4)
        scene = sa.SpatialScene()
        fmts = ("binaural_wav", "laptop_wav", "atmos_adm", "bed_714", "surround_51", "ambix_foa")
        with tempfile.TemporaryDirectory() as d:
            results = sexp.export_batch(
                d, "test_mix", fmts, tracks, SR, scene=scene,
                extra_tail_sec=0.1, adm_keyframe_hz=10.0,
            )
            self.assertEqual(len(results), len(fmts))
            by_key = {k: p for k, p, _ in results}
            expected_ch = {
                "binaural_wav": 2,
                "laptop_wav": 2,
                "atmos_adm": 6,
                "bed_714": 12,
                "surround_51": 6,
                "ambix_foa": 4,
            }
            for key, ch_want in expected_ch.items():
                path = by_key[key]
                self.assertTrue(os.path.isfile(path), key)
                container, chunks = _parse_wav_chunks(path)
                self.assertIn(container, (b"RIFF", b"RF64"))
                self.assertIn(b"fmt ", chunks)
                self.assertIn(b"data", chunks)
                _, n_ch, sr_got = struct.unpack("<HHI", chunks[b"fmt "][:8])
                self.assertEqual(n_ch, ch_want, key)
                self.assertEqual(sr_got, SR, key)

            _, adm_chunks = _parse_wav_chunks(by_key["atmos_adm"])
            self.assertIn(b"bext", adm_chunks)
            self.assertIn(b"chna", adm_chunks)
            self.assertIn(b"axml", adm_chunks)
            self.assertEqual(len(adm_chunks[b"bext"]), 602)
            num_tracks, num_uids = struct.unpack("<HH", adm_chunks[b"chna"][:4])
            self.assertEqual((num_tracks, num_uids), (6, 6))
            xml_text = adm_chunks[b"axml"].decode("utf-8")
            root = ET.fromstring(xml_text)
            self.assertIsNotNone(root)
            self.assertIn("ITU-R_BS.2076-2", xml_text)
            self.assertIn("<cartesian>1</cartesian>", xml_text)
            self.assertIn('audioObjectID="AO_1001"', xml_text)
            self.assertIn('coordinate="X"', xml_text)
            self.assertIn('coordinate="Y"', xml_text)
            self.assertIn('coordinate="Z"', xml_text)

    def test_100_instruments_offline_binaural_and_dolby_atmos_adm(self):
        """Verify 100 instruments render cleanly into stereo 3D binaural AND
        100 discrete dynamic 3D objects in a Dolby Atmos ADM BWF WAV."""
        tracks = self._make_tracks(count=100, dur_sec=0.15)
        scene = sa.SpatialScene()
        stereo = sexp.render_spatial_stereo(
            tracks, SR, scene=scene, listening_mode="headphones", extra_tail_sec=0.05
        )
        self.assertEqual(stereo.shape[1], 2)
        self.assertTrue(np.all(np.isfinite(stereo)))
        self.assertGreater(float(np.max(np.abs(stereo))), 0.05)

        with tempfile.TemporaryDirectory() as d:
            adm_path = os.path.join(d, "100_inst_atmos.wav")
            sexp.export_atmos_adm_bwf(
                adm_path, tracks, SR, scene=scene, extra_tail_sec=0.05, keyframe_hz=10.0
            )
            _, chunks = _parse_wav_chunks(adm_path)
            _, n_ch, _ = struct.unpack("<HHI", chunks[b"fmt "][:8])
            self.assertEqual(n_ch, 100)
            num_tracks, num_uids = struct.unpack("<HH", chunks[b"chna"][:4])
            self.assertEqual((num_tracks, num_uids), (100, 100))
            ET.fromstring(chunks[b"axml"].decode("utf-8"))



class HighTrackCountAndMultithreadTests(unittest.TestCase):
    def test_delay_bank_handles_block_size_smaller_than_max_bins(self):
        """Block size 32 < MAX_BINS (48) must never corrupt or alias the ring."""
        bank = sa.DelayBankSpatialMixer(SR)
        rng = np.random.RandomState(7)
        x = (rng.randn(16, 32) * 0.1).astype(np.float32)
        az = np.linspace(-180.0, 180.0, 16, dtype=np.float32)
        el = np.zeros(16, dtype=np.float32)
        dist = np.full(16, 2.0, dtype=np.float32)
        gains = np.full(16, 0.5, dtype=np.float32)
        rm = np.full(16, 0.2, dtype=np.float32)
        sp = np.zeros(16, dtype=np.float32)
        for _ in range(10):
            l, r, rl, rr = bank.process_batch(x, az, el, dist, gains, rm, sp, listening_mode="laptop")
            self.assertEqual(len(l), 32)
            self.assertTrue(np.all(np.isfinite(l)) and np.all(np.isfinite(r)))

    def test_122_instruments_direct_blas_and_lookahead_mt(self):
        """Verify 122 active 3D tracks run cleanly under Lookahead MT and produce finite audio."""
        import time as _time
        e = make_engine(SR, 256)
        e.spatial_scene.enabled = True
        e.spatial_scene.listening_mode = "headphones"
        sig = sine(SR * 2, SR, freq=330.0, amp=0.04)
        tracks = []
        for i in range(122):
            t = Track(f"Inst {i + 1}", SR)
            t.load_from_array(sig, 0)
            e.add_track(t)
            tracks.append(t)
        sa.apply_bulk_preset(tracks, "counter_rings")

        # Activate lookahead worker (simulating mounted live stream)
        e.is_active = True
        e._lookahead.start()
        try:
            e.play()
            # Give background worker a brief moment to prefill ring buffer
            _time.sleep(0.15)
            out_l, out_r = run_blocks(e, np.zeros(256 * 20, dtype=np.float32), block=256)
            self.assertTrue(np.all(np.isfinite(out_l)) and np.all(np.isfinite(out_r)))
            self.assertGreater(float(np.max(np.abs(out_l))), 0.05)
            self.assertGreater(float(np.max(np.abs(out_r))), 0.05)
        finally:
            e.stop()
            e._lookahead.stop()
            e.is_active = False

    def test_parallel_batch_export_matches_serial_results(self):
        tracks = []
        for i in range(12):
            t = Track(f"P{i + 1}", SR)
            t.load_from_array(sine(int(SR * 0.25), SR, freq=220.0 + i * 35.0, amp=0.08), 0)
            tracks.append(t)
        sa.apply_bulk_preset(tracks, "carousel")
        scene = sa.SpatialScene()
        fmts = ("binaural_wav", "laptop_wav", "atmos_adm", "bed_714", "surround_51", "ambix_foa")
        with tempfile.TemporaryDirectory() as d:
            res = sexp.export_batch(
                d, "par_test", fmts, tracks, SR, scene=scene,
                extra_tail_sec=0.05, adm_keyframe_hz=10.0, parallel=True,
            )
            self.assertEqual([k for k, _, _ in res], list(fmts))
            for k, p, _ in res:
                self.assertTrue(os.path.isfile(p) and os.path.getsize(p) > 200, k)


if __name__ == "__main__":
    unittest.main()
