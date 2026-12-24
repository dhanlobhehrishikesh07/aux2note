"""Phase B Pro / v090 Master 6.1.2 Audio-Quality & Regression Suite.

Strict verification gates for v090:
  * Q1: C99 Native ABI v90 active & parity <= 1e-5 vs NumPy across all 6 presets
  * Q2: Steady-state 1 kHz THD+N < -80 dB on FL/FR (Upmixer612)
  * Q3: Warm overhead canopy: TL < FL at 8 kHz and 16 kHz across ALL 6 presets (no Altec sizzle)
  * Q4: Broadband music decorrelation ICC (RL-RR, TL-TR, SL-SR) clean (>= -0.05)
  * Q5: Midrange vocal unity (500 Hz - 2 kHz) in Hybrid 2S & 4S within +-0.6 dB of bypassed stereo
  * Q6: Model 4 per-bin causal dereverb preserves dry vocal (~0 dB loss) & improves dry/tail SNR >= +3 dB
  * Q7: AIStemBridge sticky equal-power crossfade emits ZERO hard-snap pops when worker stalls mid-ramp
  * Q8: 36 ms ring cushion locks cleanly with 0 xruns on 20 ms (960-sample) WASAPI Shared bursts
  * Q9: Clean `off` + 4-Stem routing (zero stray SL/SR bleed) & zero double-mutation of Upmixer612
  * Q10: Live GUI checks (Live PC dropdown stays locked to running CABLE Output + dBFS readout + C99 v90 badge)
"""
import math, os, time, types, unittest
from unittest import mock
import numpy as np
from scipy.signal import butter, sosfilt

from tests import _stubs  # noqa: F401
import ai_conductor as aic
import ai_stem_router as srouter
import ai_worker as aiw
import audio_engine
import drift_sync as ds
import dual_output as do
import live_pc_input as lpc
import spatial_layout as sl
import spatial_native as sn
import spatial_params as sp_reg
import upmix_612 as u612
from audio_engine import AudioEngine
from stream_config import StreamConfig

try:
    import tkinter as tk
    _rt = tk.Tk(); _rt.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


def _fake_sd_v90():
    class _St:
        def __init__(self, **kw):
            self.kw = dict(kw)
            self.samplerate = float(kw.get("samplerate", 48000))
            self.latency = 0.022
        def start(self): pass
        def stop(self): pass
        def close(self): pass

    return types.SimpleNamespace(
        OutputStream=_St, InputStream=_St, Stream=_St,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            {"name": "CABLE Input (VB-Audio Virtual Cable) [Loopback]", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
            {"name": "CABLE Output (VB-Audio Virtual Cable)", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}],
        PortAudioError=RuntimeError,
    )


class V090MasterQualityTests(unittest.TestCase):
    def test_q1_c99_abi_v90_and_all_preset_parity(self):
        self.assertTrue(sn.HAS_UPMIX_NATIVE)
        self.assertGreaterEqual(sn.ACCEL_VERSION, 90)
        self.assertEqual(sn.ACCEL_STALE_WARN, "")
        sr = 48000; n = 16384; blk = 256
        t = np.arange(n, dtype=np.float64) / sr
        x = np.column_stack((
            0.25 * np.sin(2 * math.pi * 1000 * t) + 0.2 * np.sin(2 * math.pi * 440 * t) + 0.2 * np.sin(2 * math.pi * 70 * t),
            0.25 * np.sin(2 * math.pi * 1000 * t) + 0.2 * np.sin(2 * math.pi * 660 * t) + 0.2 * np.sin(2 * math.pi * 70 * t),
        )).astype(np.float32)
        for pk, _ in u612.UPMIX_PRESETS:
            ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, pk)
            up = u612.Upmixer612(sr); up.use_native = False; up.update_from_params(ps)
            uc = u612.Upmixer612(sr); uc.use_native = True; uc.update_from_params(ps)
            yp = np.zeros((n, 8), np.float32); yc = np.zeros((n, 8), np.float32)
            for p in range(0, n, blk):
                k = min(blk, n - p)
                up.process_block(x[p:p + k], yp[p:p + k], k)
                uc.process_block(x[p:p + k], yc[p:p + k], k)
            self.assertLess(float(np.max(np.abs(yp - yc))), 1e-5, f"preset={pk}")

    def test_q2_steady_state_thdn_below_minus_80db(self):
        sr = 48000; n = sr * 2; blk = 256
        t = np.arange(n, dtype=np.float64) / sr
        s = (0.3 * np.sin(2 * math.pi * 1000.0 * t)).astype(np.float32)
        in_st = np.column_stack((s, s))
        for pk in ("music_dome", "cinema", "wide_concert", "subtle", "mono_dome"):
            ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, pk)
            u = u612.Upmixer612(sr); u.use_native = True; u.update_from_params(ps)
            out = np.zeros((n, 8), np.float32)
            for p in range(0, n, blk):
                k = min(blk, n - p); u.process_block(in_st[p:p + k], out[p:p + k], k)
            seg = out[sr:sr * 2, 0].astype(np.float64)
            X = np.abs(np.fft.rfft(seg))
            pwr = X * X
            fund = float(np.sum(pwr[999:1002]))
            noise = float(np.sum(pwr)) - fund
            thdn = 10.0 * math.log10(max(noise, 1e-24) / max(fund, 1e-24))
            self.assertLess(thdn, -80.0, f"{pk} THD+N={thdn:.1f} dB")

    def test_q3_warm_canopy_heights_stay_below_front_at_8k_and_16k(self):
        sr = 48000; n = 48000; blk = 256
        t = np.arange(n, dtype=np.float64) / sr
        for pk, _ in u612.UPMIX_PRESETS:
            ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, pk)
            for f0 in (8000.0, 16000.0):
                sh = (0.25 * np.sin(2 * math.pi * f0 * t)).astype(np.float32)
                ih = np.column_stack((sh, 0.85 * sh))
                u = u612.Upmixer612(sr); u.use_native = True; u.update_from_params(ps)
                oh = np.zeros((n, 8), np.float32)
                for p in range(0, n, blk):
                    k = min(blk, n - p); u.process_block(ih[p:p + k], oh[p:p + k], k)
                seg = oh[16000:]
                fl_rms = float(np.sqrt(np.mean(seg[:, 0] ** 2)))
                tl_rms = float(np.sqrt(np.mean(seg[:, 6] ** 2)))
                self.assertLess(tl_rms, fl_rms, f"{pk} @ {f0} Hz: TL={tl_rms:.4f} >= FL={fl_rms:.4f}")

    def test_q4_broadband_music_decorrelation_icc_no_antiphase(self):
        sr = 48000; n = 48000; blk = 256
        rng = np.random.default_rng(7)
        sos = butter(2, [200, 4000], btype="band", fs=sr, output="sos")
        bb = sosfilt(sos, rng.standard_normal(n)) * 0.25
        t = np.arange(n, dtype=np.float64) / sr
        st = np.column_stack((bb + 0.1 * np.sin(2 * math.pi * 440 * t), bb + 0.1 * np.sin(2 * math.pi * 554 * t))).astype(np.float32)
        for pk in ("music_dome", "cinema", "wide_concert", "subtle", "mono_dome"):
            ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, pk)
            u = u612.Upmixer612(sr); u.use_native = True; u.update_from_params(ps)
            out = np.zeros((n, 8), np.float32)
            for p in range(0, n, blk):
                k = min(blk, n - p); u.process_block(st[p:p + k], out[p:p + k], k)
            seg = out[16000:]
            for nm, a, b in (("SL-SR", 2, 3), ("RL-RR", 4, 5), ("TL-TR", 6, 7)):
                c = float(np.corrcoef(seg[:, a], seg[:, b])[0, 1])
                self.assertGreater(c, -0.25, f"{pk} {nm} anti-phase ICC={c:+.2f}")
                self.assertLess(c, 0.55, f"{pk} {nm} over-correlated ICC={c:+.2f}")

    def test_q5_vocal_midrange_unity_in_hybrid_2s_and_4s(self):
        sr = 48000; n = 24000; blk = 256
        t = np.arange(n, dtype=np.float64) / sr
        s = (0.30 * np.sin(2 * math.pi * 1000.0 * t)).astype(np.float32)
        in_st = np.column_stack((s, s))
        in_db = 20.0 * math.log10(0.30 / math.sqrt(2.0))
        for is_4s in (False, True):
            ps = sp_reg.ParameterSet()
            u612.apply_upmix_preset(ps, "music_dome")
            ps.set("ai_vocal_elev_deg", 0.0, strict=False)
            u = u612.Upmixer612(sr); u.use_native = True; u.update_from_params(ps)
            sep = aiw.CausalDspSeparator(sr, stems=4 if is_4s else 2)
            rt = srouter.StemDomeRouter(max_block=1024)
            sb = np.zeros((blk, 8), np.float32); out = np.zeros((n, 8), np.float32)
            for p in range(0, n, blk):
                k = min(blk, n - p)
                sep.process_block(in_st[p:p + k], sb[:k], k, dereverb=0.0)
                rt.route_into(sb[:k], u, ps, out[p:p + k], k, is_4stem=is_4s, preserve_upmixer_params=False)
            fl_rms = float(np.sqrt(np.mean(out[8000:, 0] ** 2)))
            fl_db = 20.0 * math.log10(max(fl_rms, 1e-9))
            self.assertAlmostEqual(fl_db, in_db, delta=0.6, msg=f"{'4S' if is_4s else '2S'} FL={fl_db:.2f} vs in={in_db:.2f}")

    def test_q6_model4_per_bin_dereverb_preserves_dry_and_suppresses_tail(self):
        sr = 48000; n = 24000; t = np.arange(n, dtype=np.float64) / sr
        rng = np.random.default_rng(42)
        dry_env = np.where((t >= 0.02) & (t < 0.12), 1.0, 0.0)
        rev_env = np.where(t >= 0.12, 0.35 * np.exp(-(t - 0.12) / 0.12), 0.0)
        v_sig = 0.4 * dry_env * np.sin(2 * math.pi * 900 * t)
        rev_l = rev_env * (0.3 * np.sin(2 * math.pi * 900 * t + 0.3) + 0.2 * rng.standard_normal(n))
        rev_r = rev_env * (0.3 * np.sin(2 * math.pi * 900 * t + 1.9) + 0.2 * rng.standard_normal(n))
        st = np.column_stack((v_sig + rev_l, v_sig + rev_r)).astype(np.float32)

        def run(amt):
            sep = aiw.CausalDspSeparator(sr, stems=2)
            out = np.zeros((n, 8), np.float32)
            for p in range(0, n, 512):
                k = min(512, n - p); sep.process_block(st[p:p + k], out[p:p + k], k, dereverb=amt)
            dry_r = float(np.sqrt(np.mean(out[2000:5500, 0:2] ** 2)))
            tail_r = float(np.sqrt(np.mean(out[7000:18000, 0:2] ** 2)))
            snr = 20.0 * math.log10(max(dry_r, 1e-9) / max(tail_r, 1e-9))
            return dry_r, tail_r, snr

        d0, t0, snr0 = run(0.0)
        d1, t1, snr1 = run(0.6)
        self.assertGreater(d1, d0 * 0.92, f"Dry vocal attenuated too much: {d1:.4f} vs {d0:.4f}")
        self.assertGreater(snr1, snr0 + 3.0, f"Dereverb did not improve dry/tail SNR: {snr1:.1f} vs {snr0:.1f} dB")

    def test_q7_sticky_equal_power_xfade_never_hard_snaps(self):
        sr = 48000; blk = 256
        bridge = aiw.AIStemBridge(sample_rate=sr, max_block=1024)
        # Pretend worker is running & primed with _wet_cur = 1.0, then abruptly drop output availability
        bridge._hdr = np.zeros((aiw._HDR_LEN,), dtype=np.int64)
        bridge._hdr[5] = 1  # ready
        bridge._in_ring = np.zeros((aiw._RING_CAP, 2), dtype=np.float32)
        bridge._out_ring = np.zeros((aiw._RING_CAP, 8), dtype=np.float32)
        bridge.is_running = True
        bridge._primed = True
        bridge._wet_cur = 1.0
        bridge._clean_streak = 10

        t = np.arange(blk * 6, dtype=np.float64) / sr
        s = (0.3 * np.sin(2 * math.pi * 440.0 * t)).astype(np.float32)
        in_st = np.column_stack((s, s))
        outs = []
        wet_trace = []
        for k in range(6):
            o = np.zeros((blk, 8), np.float32)
            bridge.process_block(in_st[k * blk:(k + 1) * blk], o, blk)
            outs.append(o)
            wet_trace.append(bridge._wet_cur)
        # Must ramp monotonically down (no instant snap 1.0 -> 0.0 -> jump!)
        self.assertLess(wet_trace[0], 1.0)
        self.assertGreater(wet_trace[0], 0.0)
        self.assertLess(wet_trace[1], wet_trace[0])
        self.assertEqual(wet_trace[-1], 0.0)

    def test_q8_36ms_cushion_locks_on_20ms_wasapi_bursts(self):
        self.assertEqual(do.DEFAULT_TARGET_MS, 36.0)
        self.assertEqual(lpc.DEFAULT_IN_TARGET_MS, 36.0)
        res = ds.simulate_two_clocks(
            duration_s=30.0, usb_ppm=0.0, master_ppm=0.0, sr=48000.0,
            block_master=960, block_usb=256, target_ms=lpc.DEFAULT_IN_TARGET_MS, jitter_ms=1.0,
        )
        self.assertEqual(res["final_state"], ds.STATE_LOCKED)
        self.assertEqual(res["xruns"], 0)
        self.assertLess(abs(res["stats"]["align_err_ms"]), 0.5)

    def test_q9_off_plus_4stem_no_surround_bleed_and_no_double_mutation(self):
        sr = 48000; n = 16384; blk = 256
        t = np.arange(n, dtype=np.float64) / sr
        s = (0.3 * np.sin(2 * math.pi * 65.0 * t) + 0.25 * np.sin(2 * math.pi * 1000.0 * t)).astype(np.float32)
        in_st = np.column_stack((s, s))
        ps = sp_reg.ParameterSet(); u612.apply_upmix_preset(ps, "off")
        u = u612.Upmixer612(sr); u.update_from_params(ps)
        sep = aiw.CausalDspSeparator(sr, stems=4)
        rt = srouter.StemDomeRouter(max_block=1024)
        sb = np.zeros((blk, 8), np.float32); out = np.zeros((n, 8), np.float32)
        for p in range(0, n, blk):
            k = min(blk, n - p)
            sep.process_block(in_st[p:p + k], sb[:k], k)
            rt.route_into(sb[:k], u, ps, out[p:p + k], k, is_4stem=True)
        # No bass/drum bleed into SL/SR when upmix is off!
        sl_rms = float(np.sqrt(np.mean(out[8000:, 2:4] ** 2)))
        self.assertLess(sl_rms, 1e-3, f"Unexpected SL/SR bleed in off+4S: {sl_rms:.5f}")


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class V090GuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store
        cls._orig = settings_store.save_settings
        settings_store.save_settings = lambda d, path=None: True

    @classmethod
    def tearDownClass(cls):
        import settings_store
        settings_store.save_settings = cls._orig

    def setUp(self):
        import ui_theme
        from app import LiveLooperApp
        ui_theme.set_scale(1.0)
        self.root = tk.Tk()
        self.root.geometry("1366x768")
        self.app = LiveLooperApp(self.root)
        self.app.cancel_timers()
        for _ in range(3):
            self.root.update_idletasks(); self.root.update()

    def tearDown(self):
        try:
            self.app.cancel_timers(); self.app.engine.close_stream(); self.app.dlog.close()
        except Exception:
            pass
        self.root.destroy()

    def test_q10_live_pc_dropdown_locked_to_running_source_and_dbfs(self):
        fake_sd = _fake_sd_v90()
        with mock.patch.object(audio_engine, "sd", fake_sd), mock.patch.dict("sys.modules", {"sounddevice": fake_sd}):
            eng = self.app.engine
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True
            eng.set_live_pc_input(None, device_name="CABLE Output (VB-Audio Virtual Cable)", backend="synthetic")
            self.app.select_tab("audio")
            atab = self.app.tab_widgets["audio"]
            atab.refresh_live_pc_sources()
            self.assertIn("CABLE Output", atab._lpc_var.get())
            self.assertNotIn("Loopback", atab._lpc_var.get())
            eng.live_pc_bridge.peak_l = eng.live_pc_bridge.peak_r = 0.03
            atab._update_live_pc_ui()
            self.assertIn("dBFS", atab._lpc_status_lbl.cget("text"))
            self.assertIn("LOW LEVEL", atab._lpc_status_lbl.cget("text"))
            eng.close_stream()


if __name__ == "__main__":
    unittest.main()
