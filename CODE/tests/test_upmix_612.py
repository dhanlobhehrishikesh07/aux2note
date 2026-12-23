"""Phase A2/A3 verification tests for Pure-Math 6.1.2 STFT Upmixer (`upmix_612.py`)."""
import math, time, unittest
import numpy as np
from tests import _stubs  # noqa: F401
import spatial_export as sexp, spatial_layout as sl, spatial_params as sp_reg, upmix_612 as u612
from track import Track


def _run_signal(upmixer, stereo, block_size=256):
    n = stereo.shape[0]; out = np.zeros((n, 8), dtype=np.float32); pos = 0
    while pos < n:
        k = min(block_size, n - pos)
        upmixer.process_block(stereo[pos:pos + k], out[pos:pos + k], k)
        pos += k
    return out


class Upmix612MathTests(unittest.TestCase):
    def test_off_mode_is_bit_exact_bypass(self):
        sr = 48000; x = (np.random.default_rng(1).standard_normal((2048, 2)) * 0.25).astype(np.float32)
        u = u612.Upmixer612(sr); u.preset = "off"; y = _run_signal(u, x, 256)
        np.testing.assert_array_equal(y[:, :2], x); self.assertEqual(float(np.max(np.abs(y[:, 2:]))), 0.0)

    def test_center_vocal_locks_front_and_ducks_heights(self):
        sr = 48000; n = sr; t = np.arange(n, dtype=np.float64) / sr; rng = np.random.default_rng(7)
        vocal = 0.5 * np.sin(2.0 * math.pi * 1000.0 * t)
        x = np.column_stack((vocal + 0.02 * rng.standard_normal(n), vocal + 0.02 * rng.standard_normal(n))).astype(np.float32)
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "cinema")
        u = u612.Upmixer612(sr); u.update_from_params(ps); steady = _run_signal(u, x, 256)[sr // 4:]
        rms_f = float(np.sqrt(np.mean(steady[:, :2] ** 2))); rms_h = float(np.sqrt(np.mean(steady[:, 6:8] ** 2)))
        self.assertGreater(rms_f, 0.25); self.assertGreater(rms_f, rms_h * 3.0)

    def test_hard_panned_instrument_steers_to_matching_side(self):
        sr = 48000; n = sr // 2; t = np.arange(n, dtype=np.float64) / sr
        x = np.zeros((n, 2), dtype=np.float32); x[:, 0] = (0.5 * np.sin(2.0 * math.pi * 880.0 * t)).astype(np.float32)
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "music_dome")
        u = u612.Upmixer612(sr); u.update_from_params(ps); steady = _run_signal(u, x, 256)[4096:]
        rms_sl = float(np.sqrt(np.mean(steady[:, 2] ** 2))); rms_sr = float(np.sqrt(np.mean(steady[:, 3] ** 2)))
        self.assertGreater(rms_sl, 0.12); self.assertGreater(rms_sl, rms_sr * 5.0)

    def test_diffuse_ambience_fills_rear_and_heights_while_rejecting_50hz_in_heights(self):
        sr = 48000; n = sr; rng = np.random.default_rng(12)
        x_hi = (rng.standard_normal((n, 2)) * 0.2).astype(np.float32)
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "wide_concert")
        u = u612.Upmixer612(sr); u.update_from_params(ps); y_hi = _run_signal(u, x_hi, 256)[8192:]
        self.assertGreater(float(np.sqrt(np.mean(y_hi[:, 4:6] ** 2))), 0.04)
        self.assertGreater(float(np.sqrt(np.mean(y_hi[:, 6:8] ** 2))), 0.04)
        t = np.arange(n, dtype=np.float64) / sr
        x_lo = np.column_stack((0.5 * np.sin(2 * math.pi * 50 * t), 0.5 * np.cos(2 * math.pi * 50 * t))).astype(np.float32)
        u.reset(); y_lo = _run_signal(u, x_lo, 256)[8192:]
        rms_fl = float(np.sqrt(np.mean(y_lo[:, :2] ** 2))); rms_ht = float(np.sqrt(np.mean(y_lo[:, 6:8] ** 2)))
        self.assertGreater(rms_fl, 0.15); self.assertLess(rms_ht, rms_fl * 0.05)

    def test_mono_auto_detection_expands_into_decorrelated_dome(self):
        sr = 48000; n = sr; t = np.arange(n, dtype=np.float64) / sr
        mono = (0.3 * np.sin(2 * math.pi * 520 * t) + 0.2 * np.sin(2 * math.pi * 1560 * t)).astype(np.float32)
        x = np.column_stack((mono, mono))
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "mono_dome")
        u = u612.Upmixer612(sr); u.update_from_params(ps); steady = _run_signal(u, x, 160)[8192:]
        self.assertTrue(u.status_dict()["is_mono"])
        self.assertGreater(float(np.sqrt(np.mean(steady[:, 2:4] ** 2))), 0.05)
        self.assertGreater(float(np.sqrt(np.mean(steady[:, 6:8] ** 2))), 0.03)
        self.assertLess(float(np.corrcoef(steady[:, 2], steady[:, 3])[0, 1]), 0.5)

    def test_arbitrary_block_sizes_and_energy_conservation_across_all_presets(self):
        sr = 48000; x = (np.random.default_rng(99).standard_normal((16384, 2)) * 0.2).astype(np.float32)
        in_rms = float(np.sqrt(np.mean(np.sum(x ** 2, axis=1))))
        for preset in u612.UPMIX_PRESET_KEYS:
            if preset == "off": continue
            ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, preset)
            for bs in (64, 160, 256):
                u = u612.Upmixer612(sr); u.update_from_params(ps)
                y = _run_signal(u, x, bs)[4096:]
                ratio = float(np.sqrt(np.mean(np.sum(y ** 2, axis=1)))) / max(1e-9, in_rms)
                self.assertGreater(ratio, 0.65); self.assertLess(ratio, 1.45)

    def test_offline_render_hex612_bed_upmix_parity(self):
        sr = 48000; t = np.arange(8192, dtype=np.float64) / sr
        sig = (0.35 * np.sin(2 * math.pi * 660 * t) + 0.2 * np.sin(2 * math.pi * 2200 * t)).astype(np.float32)
        tr = Track("PlainMP3", sr); tr.load_from_array(sig, 0); tr.spatial.enabled = False
        from spatial_scene import SpatialSceneV2
        sc = SpatialSceneV2(); sc.params["output_mode"] = "multi_speakers"
        sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
        bed_off = sexp.render_hex612_bed([tr], sr, scene=sc, extra_tail_sec=0.1, block_size=256)
        self.assertLess(float(np.max(np.abs(bed_off[:, 6:8]))), 1e-4)
        u612.apply_upmix_preset(sc.params, "mono_dome")
        bed_on = sexp.render_hex612_bed([tr], sr, scene=sc, extra_tail_sec=0.1, block_size=256)
        self.assertGreater(float(np.sqrt(np.mean(bed_on[2048:7000, 2:4] ** 2))), 0.04)
        self.assertGreater(float(np.sqrt(np.mean(bed_on[2048:7000, 6:8] ** 2))), 0.02)

    def test_realtime_cpu_budget(self):
        sr = 48000; u = u612.Upmixer612(sr); ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "music_dome"); u.update_from_params(ps)
        x = (np.random.default_rng(3).standard_normal((256, 2)) * 0.2).astype(np.float32); y = np.zeros((256, 8), dtype=np.float32)
        for _ in range(10): u.process_block(x, y, 256)
        t0 = time.perf_counter()
        for _ in range(200): u.process_block(x, y, 256)
        self.assertLess((time.perf_counter() - t0) * 1000.0 / 200.0, 2.5)

    def test_v084_stereo_track_import_triggers_true_stereo_pae_and_rich_surround(self):
        import os, tempfile, types, soundfile as sf, audio_engine
        from unittest import mock
        from stream_config import StreamConfig
        sr = 48000; n = sr; t = np.arange(n, dtype=np.float64) / sr; rng = np.random.default_rng(11)
        st = np.column_stack((
            0.25 * np.sin(2*math.pi*440*t) + 0.25 * np.sin(2*math.pi*550*t) + 0.14 * rng.standard_normal(n),
            0.25 * np.sin(2*math.pi*440*t) + 0.25 * np.sin(2*math.pi*700*t) + 0.14 * rng.standard_normal(n),
        )).astype(np.float32)
        with tempfile.TemporaryDirectory() as tmp:
            wav_p = os.path.join(tmp, "stereo_song.wav")
            sf.write(wav_p, st, sr)
            tr = Track("StereoSong", sr)
            info = tr.import_audio(wav_p, at_sample=0)
            self.assertTrue(tr.has_stereo); self.assertEqual(info["channels"], 2)
            eng = audio_engine.AudioEngine(sample_rate=sr, block_size=256)
            sc = eng.spatial_scene; sc.params["output_mode"] = "multi_speakers"; sc.params["dh_column_map"] = "0,1,2,3,4,5"
            sc.params["dh612_latency_mode"] = "aligned"; sc.params["dh612_align_delay_ms"] = 0.0
            sc.layout_preset = "desk_hex_612"; sc.speakers = sl.make_preset_layout("desk_hex_612", params=sc.params)
            u612.apply_upmix_preset(sc.params, "cinema")
            eng.add_track(tr)
            class _Out:
                def __init__(self, **kw): self.samplerate = 48000.0; self.latency = 0.012
                def start(self): pass
                def stop(self): pass
                def close(self): pass
            fake_sd = types.SimpleNamespace(
                OutputStream=_Out, WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
                query_devices=lambda: [{"name": "Realtek", "hostapi": 0, "max_output_channels": 6}, {"name": "AB17X", "hostapi": 0, "max_output_channels": 2}],
                query_hostapis=lambda: [{"name": "Windows WASAPI"}],
            )
            with mock.patch.object(audio_engine, "sd", fake_sd):
                eng.active_config = StreamConfig(sample_rate=sr, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
                eng.is_active = True; eng.set_secondary_output(1, device_name="AB17X"); eng.quad_sync(); eng.play()
                eng._height_smooth.reset(1.0); eng._master_smooth.reset(1.0); eng._play_smooth.reset(1.0)
                ears, usbs = [], []
                for _ in range(80):
                    out = np.zeros((256, 6), dtype=np.float32)
                    eng._callback(np.zeros((256, 1), dtype=np.float32), out, 256, None, None)
                    ears.append(out.copy()); usbs.append(eng._usb_buf[:256].copy())
                eng.close_stream()
            e_all = np.concatenate(ears, axis=0)[4096:]; u_all = np.concatenate(usbs, axis=0)[4096:]
            self.assertFalse(eng.upmix_stats()["is_mono"])
            rms_f = float(np.sqrt(np.mean(e_all[:, 0:2] ** 2)))
            rms_s = float(np.sqrt(np.mean(e_all[:, 2:4] ** 2)))
            rms_r = float(np.sqrt(np.mean(e_all[:, 4:6] ** 2)))
            rms_h = float(np.sqrt(np.mean(u_all[:, 0:2] ** 2)))
            self.assertGreater(rms_s / rms_f, 0.45)
            self.assertGreater(rms_r / rms_f, 0.35)
            self.assertGreater(rms_h / rms_f, 0.35)

    def test_v085_zero_crackle_clean_sine_thdn_and_no_clicks_on_heights(self):
        sr = 48000; n = sr; t = np.arange(n, dtype=np.float64) / sr
        L = 0.25*np.sin(2*math.pi*440*t) + 0.20*np.sin(2*math.pi*880*t) + 0.25*np.sin(2*math.pi*60*t)
        R = 0.25*np.sin(2*math.pi*440*t) + 0.20*np.sin(2*math.pi*1320*t) + 0.25*np.sin(2*math.pi*60*t)
        x = np.column_stack((L, R)).astype(np.float32)
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "cinema")
        u = u612.Upmixer612(sr); u.update_from_params(ps)
        y = _run_signal(u, x, 160)
        steady = y[sr // 4 : 3 * sr // 4]
        ff = np.fft.rfftfreq(len(steady), 1.0 / sr)
        msig = np.zeros_like(ff, dtype=bool)
        for f0 in (60.0, 440.0, 880.0, 1320.0):
            msig |= (np.abs(ff - f0) < 25.0)
        win = np.hanning(len(steady))
        for ch in range(8):
            sig = steady[:, ch].astype(np.float64)
            spec = np.abs(np.fft.rfft(sig * win))
            thdn = 10.0 * math.log10((float(np.sum(spec[~msig] ** 2)) + 1e-18) / (float(np.sum(spec[msig] ** 2)) + 1e-18))
            d2 = np.abs(np.diff(sig, n=2))
            crest = float(np.max(d2)) / (float(np.sqrt(np.mean(d2 ** 2))) + 1e-12)
            self.assertLess(thdn, -45.0, f"ch {ch} THD+N too noisy: {thdn:.1f} dB")
            self.assertLess(crest, 2.2, f"ch {ch} click crest too high: {crest:.2f}")
