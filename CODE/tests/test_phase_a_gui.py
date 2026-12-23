"""Live Tkinter 7-tab GUI end-to-end tests for Phase A (v083: Live PC + 6.1.2 Upmixer)."""
import csv, os, tempfile, types, unittest
from unittest import mock
from tests import _stubs  # noqa: F401
try:
    import tkinter as tk
    _r = tk.Tk(); _r.destroy(); HAVE_TK = True
except Exception:
    HAVE_TK = False


def _fake_sd():
    class _St:
        def __init__(self, **kw):
            self.kw = dict(kw); self.samplerate = float(kw.get("samplerate", 48000)); self.latency = 0.012
        def start(self): pass
        def stop(self): pass
        def close(self): pass
    return types.SimpleNamespace(
        OutputStream=_St, InputStream=_St, Stream=_St,
        WasapiSettings=lambda exclusive=False: types.SimpleNamespace(exclusive=exclusive),
        query_devices=lambda: [
            {"name": "Speakers (Realtek(R) Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 6, "default_samplerate": 48000.0},
            {"name": "Headphones (AB17X USB Audio)", "hostapi": 0, "max_input_channels": 0, "max_output_channels": 2, "default_samplerate": 48000.0},
            {"name": "CABLE Output (VB-Audio Virtual Cable)", "hostapi": 0, "max_input_channels": 2, "max_output_channels": 0, "default_samplerate": 48000.0},
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}], PortAudioError=RuntimeError,
    )


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class PhaseAFullGuiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import settings_store
        cls._orig_save = settings_store.save_settings; cls._saved = []
        settings_store.save_settings = lambda d, path=None: (cls._saved.append(settings_store.sanitize(d)), True)[1]

    @classmethod
    def tearDownClass(cls):
        import settings_store; settings_store.save_settings = cls._orig_save

    def setUp(self):
        import ui_theme; from app import LiveLooperApp
        self.__class__._saved.clear(); ui_theme.set_scale(1.0)
        self.root = tk.Tk(); self.root.geometry("1366x768")
        self.app = LiveLooperApp(self.root); self.app.cancel_timers(); self._settle()

    def tearDown(self):
        try: self.app.cancel_timers(); self.app.engine.close_stream(); self.app.dlog.close()
        except Exception: pass
        self.root.destroy()

    def _settle(self, n=3):
        for _ in range(n): self.root.update_idletasks(); self.root.update()

    def test_phase_a_all_seven_tabs_live_pc_and_upmixer_integration(self):
        import audio_engine, tab_lab, ui_theme
        from stream_config import StreamConfig
        fake_sd = _fake_sd()
        with mock.patch.object(audio_engine, "sd", fake_sd), mock.patch.dict("sys.modules", {"sounddevice": fake_sd}):
            self.app.select_tab("audio"); self._settle()
            atab = self.app.tab_widgets["audio"]
            self.assertTrue(atab.live_pc_box.winfo_viewable())
            eng = self.app.engine
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True
            atab.refresh_usb_devices(); atab.attach_usb_612()
            atab.refresh_live_pc_sources()
            self.assertTrue(any("CABLE Output" in l for l in atab._lpc_labels))
            atab.start_live_pc()
            self.assertIsNotNone(eng.live_pc_bridge)
            self.assertEqual(str(eng.spatial_scene.params["upmix_preset"]), "music_dome")

            last_s = self.__class__._saved[-1]
            self.assertTrue(last_s["live_pc_enabled"]); self.assertIn("CABLE Output", last_s["live_pc_device"])

            self.app.update_telemetry(); self.app.cancel_timers()
            st_txt = self.app.status_lbl.cget("text")
            self.assertIn("6.1.2 8ch", st_txt); self.assertIn("LIVE-PC", st_txt); self.assertIn("UPMIX:MUSIC_DOME", st_txt)

            self.app.select_tab("mixer"); self._settle()
            mtab = self.app.tab_widgets["mixer"]
            self.assertTrue(mtab.upmix_strip.winfo_viewable())
            mtab.upmix_strip.vars["upmix_height_lift"].set(0.80); mtab.upmix_strip._on_slider("upmix_height_lift")
            ltab = self.app.tab_widgets["layout"]
            self.assertAlmostEqual(float(ltab.reg_vars["upmix_height_lift"].get()), 0.80, places=3)

            self.app.select_tab("layout"); self._settle()
            ltab.reg_vars["upmix_preset"].set("cinema"); ltab._apply_registry_param("upmix_preset")
            self.assertEqual(str(eng.spatial_scene.params["upmix_preset"]), "cinema")
            self.assertIn("Cinema", mtab.upmix_strip.preset_var.get())
            ltab.redraw_viewport()
            c_txt = [ltab.canvas.itemcget(i, "text") for i in ltab.canvas.find_all() if ltab.canvas.type(i) == "text"]
            self.assertTrue(any("Upmix: CINEMA" in t for t in c_txt))

            self.app.select_tab("tracks"); self._settle()
            ttab = self.app.tab_widgets["tracks"]; ttab.refresh_live_pc_badge()
            self.assertIn("LIVE PC: ON (CINEMA)", ttab.live_pc_btn.cget("text"))

            self.app.select_tab("spatial"); self._settle()
            stab = self.app.tab_widgets["spatial"]; stab.redraw_stage()
            sp_txt = [stab.canvas.itemcget(i, "text") for i in stab.canvas.find_all() if stab.canvas.type(i) == "text"]
            self.assertTrue(any("UPMIX:CINEMA" in t and "LIVE-PC" in t for t in sp_txt))

            self.app.select_tab("debug"); self._settle(); dc = self.app.debug_center
            eng.telemetry.record_live_pc_stats({"state": "LOCKED", "ppm": -35.0, "align_err_ms": 0.08, "fill_ms": 20.1, "xruns": 0})
            eng.telemetry.record_live_pc_stats({"state": "LOCKED", "ppm": -34.5, "align_err_ms": 0.06, "fill_ms": 20.0, "xruns": 0})
            dc.draw_usb_sync(); rep = dc.show_report()
            self.assertIn("Live PC (3rd clock)", rep); self.assertIn("6.1.2 Upmix (Layer 1)", rep)
            with tempfile.TemporaryDirectory() as tmp:
                cp = dc.export_live_pc_sync_csv(out_path=os.path.join(tmp, "lpc.csv"))
                with open(cp, encoding="utf-8") as fh: rows = list(csv.reader(fh))
                self.assertEqual(rows[0], ["sample_idx", "ppm", "align_err_ms", "fill_ms"]); self.assertEqual(len(rows), 3)

            self.app.select_tab("lab"); self._settle()
            self.assertIn("live_pc_upmix_612", tab_lab.TYPE_BY_KEY)

            for sc_val in (0.8, 1.5, 2.0, 1.0):
                ui_theme.set_scale(sc_val); self._settle(2)

            atab.stop_live_pc(); self.assertIsNone(eng.live_pc_bridge); eng.close_stream()
