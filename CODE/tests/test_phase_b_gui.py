"""Live Tkinter 7-tab GUI end-to-end tests for Phase B (v087: C99 + Multi-Model Hybrid AI)."""
import types
import unittest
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
        ],
        query_hostapis=lambda: [{"name": "Windows WASAPI"}], PortAudioError=RuntimeError,
    )


@unittest.skipUnless(HAVE_TK, "Tk or display not available")
class PhaseBFullGuiTests(unittest.TestCase):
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

    def test_phase_b_all_seven_tabs_hybrid_ai_integration(self):
        import audio_engine, tab_lab, ui_theme
        from stream_config import StreamConfig
        fake_sd = _fake_sd()
        with mock.patch.object(audio_engine, "sd", fake_sd), mock.patch.dict("sys.modules", {"sounddevice": fake_sd}):
            # 1. Audio tab: AI Engine section visible + start isolated worker
            self.app.select_tab("audio"); self._settle()
            atab = self.app.tab_widgets["audio"]
            self.assertTrue(atab.ai_box.winfo_viewable())
            eng = self.app.engine
            eng.active_config = StreamConfig(sample_rate=48000, block_size=256, in_device=None, out_device=0, channels_in=0, channels_out=6)
            eng.is_active = True
            atab.refresh_usb_devices(); atab.attach_usb_612()
            atab.refresh_ai_models()
            self.assertGreaterEqual(len(atab._ai_models), 2)
            atab.start_ai_worker_ui()
            self.assertTrue(eng._ai_bridge.is_running)
            self.assertEqual(str(eng.spatial_scene.params["ai_mode"]), "hybrid_2stem")

            # 2. Top bar shows AI:2S badge
            self.app.update_telemetry(); self.app.cancel_timers()
            self.assertIn("AI:2S", self.app.status_lbl.cget("text"))

            # 3. Mixer tab HybridAIStrip <-> Layout tab bidirectional mirroring
            self.app.select_tab("mixer"); self._settle()
            mtab = self.app.tab_widgets["mixer"]
            self.assertTrue(mtab.ai_strip.winfo_viewable())
            mtab.ai_strip.vars["ai_vocal_elev_deg"].set(22.0)
            mtab.ai_strip._on_slider("ai_vocal_elev_deg")
            ltab = self.app.tab_widgets["layout"]
            self.assertAlmostEqual(float(ltab.reg_vars["ai_vocal_elev_deg"].get()), 22.0, places=2)

            # Layout -> Mixer mode switch
            self.app.select_tab("layout"); self._settle()
            ltab.reg_vars["ai_mode"].set("conductor_0ms")
            ltab._apply_registry_param("ai_mode")
            self.assertEqual(str(eng.spatial_scene.params["ai_mode"]), "conductor_0ms")
            self.assertIn("Conductor", mtab.ai_strip.mode_var.get())

            # 4. 3D Stage HUD reflects AI mode
            self.app.select_tab("spatial"); self._settle()
            stab = self.app.tab_widgets["spatial"]; stab.redraw_stage()
            sp_txt = [stab.canvas.itemcget(i, "text") for i in stab.canvas.find_all() if stab.canvas.type(i) == "text"]
            self.assertTrue(any("AI:CONDUCTOR_0MS" in t for t in sp_txt))

            # 5. Debug tab Report includes Layer 2 AI & C99 native lines
            self.app.select_tab("debug"); self._settle()
            rep = self.app.debug_center.show_report()
            self.assertIn("6.1.2 AI (Layer 2)", rep)
            self.assertIn("c99=", rep)

            # 6. Lab tab preset registered
            self.app.select_tab("lab"); self._settle()
            self.assertIn("hybrid_ai_612", tab_lab.TYPE_BY_KEY)

            # 7. UI scaling 0.8x .. 2.0x stays clean
            for sc_val in (0.8, 1.5, 2.0, 1.0):
                ui_theme.set_scale(sc_val); self._settle(2)

            atab.stop_ai_worker_ui()
            self.assertFalse(eng._ai_bridge.is_running)
            eng.close_stream()


if __name__ == "__main__":
    unittest.main()
