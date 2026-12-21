"""Desk Hex Phase H8: Layout tab and Mixer tab screens (preset, radius, column map,
Common / Front / Side / Rear sliders with Reset, 'stored only' text, 6 speakers drawn)."""
import unittest

from tests import _stubs  # noqa: F401
import spatial_layout as sl
import speaker_sets as ssets
from stream_config import StreamConfig
from tests.fake_stream import make_engine

try:
    import tkinter as tk
    import tab_layout
    import tab_mixer
    _HAS_TK = True
except Exception:
    _HAS_TK = False


class _DummyApp:
    def __init__(self, engine):
        self.engine = engine
        self.tab_widgets = {}
        self.tracks_tab = None
        self.logs = []

    def log(self, msg, level="INFO"):
        self.logs.append((level, msg))

    def open_master_fx(self):
        pass

    def open_track_fx(self, track):
        pass

    def sync_master_gain(self):
        pass


@unittest.skipUnless(_HAS_TK, "tkinter not available")
class HexUiH8Tests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
            self.root.withdraw()
        except tk.TclError:
            self.skipTest("no display available for Tk")
        self.engine = make_engine(48000, 256)
        self.app = _DummyApp(self.engine)
        self.layout = tab_layout.Tab(self.root, self.app)
        self.mixer = tab_mixer.Tab(self.root, self.app)
        self.app.tab_widgets["layout"] = self.layout
        self.app.tab_widgets["mixer"] = self.mixer

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass

    def test_layout_tab_has_desk_hex_preset_radius_column_map_and_six_speakers(self):
        vals = list(self.layout.preset_combo["values"])
        self.assertIn("Desk Hex (6.0)", vals)
        self.assertIn("dh_radius_m", self.layout.reg_vars)
        self.assertIn("dh_column_map", self.layout.reg_vars)

        self.layout.preset_var.set("Desk Hex (6.0)")
        self.layout._apply_preset()
        sc = self.engine.spatial_scene
        self.assertEqual(sc.layout_preset, "desk_hex")
        self.assertEqual(tuple(s.id for s in sc.speakers), ssets.HEX_SET.speaker_ids)

        self.layout.reg_vars["dh_radius_m"].set("1.5")
        self.layout._apply_registry_param("dh_radius_m")
        for s in sc.speakers:
            self.assertAlmostEqual(float((s.x ** 2 + s.y ** 2) ** 0.5), 1.5, places=5)

        self.layout.reg_vars["dh_column_map"].set("0,1,3,2,4,5")
        self.layout._apply_registry_param("dh_column_map")
        self.assertEqual(sc.params["dh_column_map"], "0,1,3,2,4,5")

    def test_hex_level_sliders_mirror_reset_and_stored_only_status(self):
        keys = tuple(k for k, _ in ssets.HEX_LEVEL_SLIDERS)
        self.assertEqual(tuple(self.mixer.hex_levels_strip.vars), keys)
        self.assertEqual(tuple(self.layout.hex_level_vars), keys)

        self.mixer.hex_levels_strip.vars["dh_level_side_db"].set(-5.5)
        self.mixer.hex_levels_strip._on_slider("dh_level_side_db")
        self.assertAlmostEqual(float(self.layout.hex_level_vars["dh_level_side_db"].get()), -5.5, places=6)
        self.assertAlmostEqual(float(self.engine.spatial_scene.params["dh_level_side_db"]), -5.5, places=6)

        self.layout.hex_level_vars["dh_level_rear_db"].set(-3.0)
        self.layout._on_hex_level_slider("dh_level_rear_db")
        self.assertAlmostEqual(float(self.mixer.hex_levels_strip.vars["dh_level_rear_db"].get()), -3.0, places=6)

        self.mixer.hex_levels_strip._reset("dh_level_side_db")
        self.assertAlmostEqual(float(self.engine.spatial_scene.params["dh_level_side_db"]), 0.0, places=6)
        self.assertAlmostEqual(float(self.layout.hex_level_vars["dh_level_side_db"].get()), 0.0, places=6)

        self.mixer.hex_levels_strip.update_status()
        self.assertIn("stored only", self.mixer.hex_levels_strip.status_lbl.cget("text"))
        self.layout._update_hex_level_label()
        self.assertIn("stored only", self.layout.hex_level_status_lbl.cget("text"))

        sc = self.engine.spatial_scene
        sc.params["output_mode"] = "multi_speakers"
        sc.layout_preset = "desk_hex"
        sc.speakers = sl.make_preset_layout("desk_hex", params=sc.params)
        self.engine.active_config = StreamConfig(sample_rate=48000, block_size=256, channels_out=6)
        self.engine.is_active = True
        self.mixer.hex_levels_strip.update_status()
        self.layout._update_hex_level_label()
        self.assertIn("active: all six speakers", self.mixer.hex_levels_strip.status_lbl.cget("text"))
        self.assertIn("active: all six speakers", self.layout.hex_level_status_lbl.cget("text"))


if __name__ == "__main__":
    unittest.main()
