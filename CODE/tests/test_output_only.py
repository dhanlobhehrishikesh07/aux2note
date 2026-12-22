"""Output-only (no input device) mode: settings, stream ladder, engine OutputStream,
WASAPI 6ch with 0 inputs, latency float handling, panel dropdown & round-trip."""
import types
import unittest
from unittest import mock

import numpy as np

from tests import _stubs  # noqa: F401
import audio_engine
import settings_store as ss
from audio_engine import AudioEngine
from stream_config import StreamConfig, WASAPI_NAME, build_ladder, check_same_hostapi


def make_out_only_fake_sd(out_max_ch=6, api_name=WASAPI_NAME):
    state = {"out_attempts": [], "duplex_attempts": [], "streams": []}

    class WasapiSettings:
        def __init__(self, exclusive=False):
            self.exclusive = exclusive

    class OutputStream:
        def __init__(self, **kw):
            state["out_attempts"].append(kw)
            self.kw = kw
            self.started = False
            self.latency = 0.015  # single float, NOT a 2-tuple (real sounddevice.OutputStream)
            state["streams"].append(self)

        def start(self):
            self.started = True

        def stop(self):
            self.started = False

        def close(self):
            pass

    class Stream:
        def __init__(self, **kw):
            state["duplex_attempts"].append(kw)
            raise AssertionError("duplex Stream should not be opened in output-only mode")

    devices = [
        {"hostapi": 0, "name": "Speakers (Realtek(R) Audio)", "max_input_channels": 0, "max_output_channels": out_max_ch},
    ]
    fake = types.SimpleNamespace(
        OutputStream=OutputStream,
        Stream=Stream,
        WasapiSettings=WasapiSettings,
        PortAudioError=RuntimeError,
        query_devices=lambda *a, **k: devices,
        query_hostapis=lambda *a, **k: [{"name": api_name}],
    )
    return fake, state


class OutputOnlyConfigTests(unittest.TestCase):
    def test_build_config_with_none_input_is_output_only_no_split(self):
        cfg = ss.build_config(WASAPI_NAME, True, 48000, 160, None, 6, split=True, out_channels=6)
        self.assertTrue(cfg.output_only)
        self.assertEqual(cfg.channels_in, 0)
        self.assertEqual(cfg.channels_out, 6)
        self.assertIsNone(cfg.in_device)
        self.assertEqual(cfg.out_device, 6)
        self.assertFalse(cfg.split)
        self.assertIn("6ch out-only", cfg.mode_label())
        self.assertIn("6ch out-only", cfg.short_label())

    def test_duplex_labels_unchanged(self):
        cfg = StreamConfig()
        self.assertFalse(cfg.output_only)
        self.assertEqual(cfg.mode_label(), "WASAPI EXCLUSIVE 48000 Hz / 64")
        self.assertEqual(cfg.short_label(), "exclusive 48000/64")

    def test_check_same_hostapi_allows_none_input(self):
        fake, _ = make_out_only_fake_sd()
        cfg = ss.build_config(WASAPI_NAME, True, 48000, 160, None, 0, out_channels=6)
        self.assertIsNone(check_same_hostapi(cfg, fake.query_devices(), fake.query_hostapis()))
        fake_mme, _ = make_out_only_fake_sd(api_name="MME")
        why = check_same_hostapi(cfg, fake_mme.query_devices(), fake_mme.query_hostapis())
        self.assertIn("MME", why)

    def test_ladder_keeps_split_off(self):
        cfg = StreamConfig(channels_in=0, channels_out=6, exclusive=True, split=True, out_device=0)
        steps = build_ladder(cfg, False, 48000)
        self.assertTrue(all(not s.split and s.output_only for s in steps))


class OutputOnlyEngineTests(unittest.TestCase):
    def test_open_stream_uses_output_stream_for_wasapi_6ch_shared_and_exclusive(self):
        for excl in (False, True):
            fake, st = make_out_only_fake_sd(out_max_ch=6)
            eng = AudioEngine(sample_rate=48000, block_size=160)
            logs = []
            eng._log = lambda msg, level="INFO": logs.append((level, msg))
            cfg = ss.build_config(WASAPI_NAME, excl, 48000, 160, None, 0, split=True, out_channels=6)
            with mock.patch.object(audio_engine, "sd", fake):
                step = eng.open_stream(None, 0, cfg)
            self.assertTrue(step.output_only)
            self.assertEqual(len(st["out_attempts"]), 1)
            self.assertEqual(len(st["duplex_attempts"]), 0)
            kw = st["out_attempts"][0]
            self.assertEqual(kw["channels"], 6)
            self.assertEqual(kw["device"], 0)
            self.assertEqual(kw["samplerate"], 48000)
            self.assertEqual(kw["blocksize"], 160)
            if excl:
                self.assertIn("extra_settings", kw)
            else:
                self.assertNotIn("extra_settings", kw)
            self.assertAlmostEqual(eng.latency_ms(), 15.0, places=3)
            out = np.zeros((160, 6), dtype=np.float32)
            kw["callback"](out, 160, None, None)
            self.assertEqual(out.shape, (160, 6))
            with self.assertRaises(RuntimeError):
                eng.run_calibration()
            self.assertTrue(any("Output-only mode" in m for _, m in logs))

    def test_output_only_plays_six_channel_desk_hex_audio(self):
        import spatial_layout as sl
        from track import Track
        fake, st = make_out_only_fake_sd(out_max_ch=6)
        eng = AudioEngine(sample_rate=48000, block_size=256)
        eng._log = lambda *a, **k: None
        cfg = ss.build_config(WASAPI_NAME, False, 48000, 256, None, 0, out_channels=6)
        with mock.patch.object(audio_engine, "sd", fake):
            eng.open_stream(None, 0, cfg)
        sc = eng.spatial_scene
        sc.params["output_mode"] = "multi_speakers"
        sc.params["dh_column_map"] = "0,1,2,3,4,5"   # logical columns
        sc.layout_preset = "desk_hex"
        sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
        eng.quad_sync()
        sig = (0.3 * np.sin(2.0 * np.pi * 440.0 * np.arange(1024) / 48000.0)).astype(np.float32)
        t = Track("HexOutOnly", 48000)
        t.load_from_array(sig, 0)
        t.spatial.enabled = True
        t.spatial.mode = "static"
        t.spatial.azimuth_deg = -90.0  # SL = col 2
        t.spatial.distance = 1.0
        t.spatial.height_amp = 0.0
        eng.add_track(t)
        eng.is_playing = True
        cb = st["out_attempts"][0]["callback"]
        out = np.zeros((256, 6), dtype=np.float32)
        cb(out, 256, None, None)
        self.assertGreater(float(np.max(np.abs(out[:, 2]))), 0.1)


class OutputOnlyPanelTests(unittest.TestCase):
    def setUp(self):
        try:
            import tkinter as tk
            self.root = tk.Tk()
            self.root.withdraw()
        except Exception:
            self.skipTest("no Tk / display available")
        from audio_settings_panel import AudioSettingsPanel
        self.p = AudioSettingsPanel(self.root, on_mount=lambda: None)

    def tearDown(self):
        if hasattr(self, "root"):
            self.root.destroy()

    def test_zero_inputs_auto_selects_none_output_only_and_keeps_out_id(self):
        ins = [(1, "ID 1: Mic  [MME]")]
        outs = [
            (2, "ID 2: Speakers  [MME]"),
            (6, "ID 6: Speakers (Realtek(R) Audio)  [Windows WASAPI]"),
        ]
        rows = [
            {"id": 1, "name": "Mic", "is_default_in": True, "is_default_out": False},
            {"id": 6, "name": "Speakers (Realtek(R) Audio)", "is_default_in": False, "is_default_out": True},
        ]
        saved = dict(ss.DEFAULT_SETTINGS, driver=WASAPI_NAME, exclusive=False, out_channels=6)
        self.p.set_devices(ins, outs, rows, saved=saved)
        self.assertEqual(self.p.in_var.get(), ss.NO_INPUT_LABEL)
        self.assertEqual(self.p.device_ids(), (None, 6))
        cfg = self.p.get_config()
        self.assertTrue(cfg.output_only)
        self.assertEqual(cfg.out_device, 6)
        self.assertEqual(cfg.channels_out, 6)
        self.assertFalse(cfg.split)
        self.assertEqual(str(self.p.split_check.cget("state")), "disabled")
        saved2 = self.p.get_settings()
        self.assertEqual(saved2["in_device"], ss.NO_INPUT_LABEL)
        self.p.set_devices(ins + [(9, "ID 9: USB Mic  [Windows WASAPI]")], outs, rows, saved=saved2)
        self.assertEqual(self.p.in_var.get(), ss.NO_INPUT_LABEL)
        self.assertEqual(self.p.device_ids(), (None, 6))
        self.p.set_mounted(True, output_only=True)
        self.assertEqual(str(self.p.calib_btn.cget("state")), "disabled")
        self.assertEqual(self.p.mount_btn.cget("text"), "UNMOUNT AUDIO ENGINE")


if __name__ == "__main__":
    unittest.main()
