"""Live Tkinter GUI end-to-end tests for PLAN_612 across all 7 tabs (v082)."""
import csv, json, os, tempfile, types, unittest
from unittest import mock
import numpy as np
from tests import _stubs  # noqa: F401
try:
    import tkinter as tk
    _r = tk.Tk(); _r.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


def _fake_sd():
    class _Out:
        def __init__(self, **kw):
            self.kw = dict(kw); self.samplerate = float(kw.get("samplerate", 48000)); self.latency = 0.014
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    return types.SimpleNamespace(
        OutputStream=_Out, Stream=_Out,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}], PortAudioError=RuntimeError,
    )


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class Hex612FullGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store
        cls._orig_save = settings_store.save_settings; cls._saved_dicts = []
        settings_store.save_settings = lambda d, path=None: (cls._saved_dicts.append(settings_store.sanitize(d)), True)[1]

    @classmethod
    def tearDownClass(cls):
        import settings_store; settings_store.save_settings = cls._orig_save

    def setUp(self):
        import ui_theme; from app import LiveLooperApp
        self.__class__._saved_dicts.clear(); ui_theme.set_scale(1.0)
        self.root = tk.Tk(); self.root.geometry("1366x768")
        self.app = LiveLooperApp(self.root); self.app.cancel_timers(); self._settle()

    def tearDown(self):
        try: self.app.cancel_timers(); self.app.engine.close_stream(); self.app.dlog.close()
        except Exception: pass
        self.root.destroy()

    def _settle(self, n=3):
        for _ in range(n): self.root.update_idletasks(); self.root.update()

    def test_all_seven_tabs_612_integration_and_scaling(self):
        import audio_engine, tab_audio, tab_lab, ui_theme, spatial_export_dialog
        from stream_config import StreamConfig
        from track import Track

        self.app.select_tab("audio"); self._settle()
        atab = self.app.tab_widgets["audio"]
        self.assertIsInstance(atab, tab_audio.Tab); self.assertTrue(atab.usb_box.winfo_viewable())

        fake_sd = _fake_sd()
        with mock.patch.object(audio_engine, "sd", fake_sd), mock.patch.dict("sys.modules", {"sounddevice": fake_sd}):
            atab.refresh_usb_devices()
            self.assertTrue(any("AB17X" in lbl for lbl in atab._usb_labels))
            eng = self.app.engine
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, channels_in=0, channels_out=6)
            eng.is_active = True
            atab.attach_usb_612()
            self.assertIsNotNone(eng.dual_bridge); self.assertEqual(eng._stream_channels_out(), 8)
            atab._open_calibrate_d_guide()
            atab._delay_d_var.set(20.0); atab._on_delay_d_change()
            self.assertAlmostEqual(float(eng.spatial_scene.params["dh612_align_delay_ms"]), 20.0)

            self.app._save_settings(self.app.audio_panel.get_settings())
            last_saved = self.__class__._saved_dicts[-1]
            self.assertTrue(last_saved["usb_enabled"]); self.assertIn("AB17X", last_saved["usb_device"])
            self.assertAlmostEqual(last_saved["dh612_align_delay_ms"], 20.0)

            self.app.update_telemetry(); self.app.cancel_timers()
            self.assertIn("6.1.2 8ch", self.app.status_lbl.cget("text"))
            eng.playhead = 48000; self.assertEqual(eng.heard_playhead, 48000 - eng.active_ear_delay_samples())
            eng.spatial_scene.params['dh_sub_align_mode'] = 'off'; self.assertEqual(eng.heard_playhead, 48000 - 960)
            eng.spatial_scene.params['dh_sub_align_mode'] = 'auto'

            atab.run_single_speaker_test("SUB", "usb_sub", 0, 60.0)
            self.assertEqual(eng._speaker_test.code, "SUB"); eng.set_speaker_test(None)

            self.app.select_tab("debug"); self._settle(); dc = self.app.debug_center
            self.assertIn("usb612", dc.card_vars)
            eng.telemetry.record_usb_stats({"state": "LOCKED", "ppm": 42.5, "align_err_ms": 0.12, "fill_ms": 20.0, "xruns": 0})
            eng.telemetry.record_usb_stats({"state": "LOCKED", "ppm": 43.0, "align_err_ms": 0.10, "fill_ms": 20.1, "xruns": 0})
            dc.update_cards(); dc.draw_usb_sync()
            rep = dc.show_report(); self.assertIn("USB drift (6.1.2)", rep); self.assertIn("6.1.2 mode / D (ms)", rep)
            with tempfile.TemporaryDirectory() as tmp:
                csv_p = dc.export_usb_sync_csv(out_path=os.path.join(tmp, "sync.csv"))
                with open(csv_p, encoding="utf-8") as fh:
                    rows = list(csv.reader(fh))
                self.assertEqual(rows[0], ["sample_idx", "ppm", "align_err_ms", "fill_ms"]); self.assertEqual(len(rows), 3)

            self.app.select_tab("mixer"); self._settle(); mtab = self.app.tab_widgets["mixer"]
            self.assertTrue(mtab._is_hex612_ui())
            mtab.hex612_levels_strip.vars["dh_level_height_db"].set(-4.5)
            mtab.hex612_levels_strip._on_slider("dh_level_height_db")
            ltab = self.app.tab_widgets["layout"]
            self.assertAlmostEqual(float(ltab.hex612_extra_vars["dh_level_height_db"].get()), -4.5, places=5)
            eng.channel_peaks = np.full(8, 0.4, dtype=np.float32); eng.sub_peak = 0.5
            mtab.hex612_levels_strip.update_meters(True)

            self.app.select_tab("tracks")
            t = Track("Lead", 48000); t.load_from_array(np.zeros(4800, dtype=np.float32), 0)
            eng.add_track(t); self.app.tracks_tab.add_track_strip(t); self._settle()
            strip = self.app.tracks_tab.track_strips[t.id]
            self.assertFalse(t.send_to_heights); strip.header.heights_chk.invoke(); self.assertTrue(t.send_to_heights)

            self.app.select_tab("layout"); self._settle()
            for k in ("dh_height_az_deg", "dh612_latency_mode", "dh612_align_delay_ms", "dh_sub_sum_mode", "dh_sub_polarity", "dh_usb_trim_db"):
                self.assertIn(k, ltab.reg_vars)
            ltab.redraw_viewport()
            c_txt = [ltab.canvas.itemcget(i, "text") for i in ltab.canvas.find_all() if ltab.canvas.type(i) == "text"]
            self.assertTrue(any("SUB (.1 USB)" in txt for txt in c_txt))

            self.app.select_tab("spatial"); self._settle(); stab = self.app.tab_widgets["spatial"]
            stab.redraw_stage()
            sp_txt = [stab.canvas.itemcget(i, "text") for i in stab.canvas.find_all() if stab.canvas.type(i) == "text"]
            self.assertTrue(any("Head Tracking & XTC bypassed" in txt for txt in sp_txt))

            self.app.select_tab("lab"); self._settle()
            self.assertIn("drift_612", tab_lab.TYPE_BY_KEY)
            rec = eng.start_capture(max_seconds=2, capture_output=True); self.assertTrue(rec.capture_usb)
            eng._callback(np.zeros((256, 1), dtype=np.float32), np.zeros((256, 6), dtype=np.float32), 256, None, None)
            with tempfile.TemporaryDirectory() as tmp:
                paths = rec.to_files(tmp, extra_meta={"usb_612": {"state": "LOCKED"}})
                self.assertTrue(os.path.isfile(paths["usb_output"]))
                with open(paths["meta"], encoding="utf-8") as fh:
                    meta = json.load(fh)
                self.assertTrue(meta["capture_usb"]); self.assertEqual(meta["usb_612"]["state"], "LOCKED")
            eng.stop_capture()

            dlg = spatial_export_dialog.SpatialExportDialog.open_for(self.root, self.app); self._settle()
            self.assertTrue(dlg.fmt_vars["bed_612"].get()); dlg._on_close()

            for sc_val in (0.8, 1.5, 2.0, 1.0):
                ui_theme.set_scale(sc_val); self._settle(2)

            eng.close_stream()


if __name__ == "__main__":
    unittest.main()
