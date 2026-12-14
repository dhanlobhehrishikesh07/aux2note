"""Laptop crosstalk-cancellation mode."""
import unittest

import numpy as np

import spatial_binaural as sb
import spatial_params as sp
from spatial_scene import default_stereo_speakers

SR = 48000


def bank(speakers=None, **values):
    return sb.design_xtc_filters(SR, sp.ParameterSet(values), speakers=speakers)


class LaptopXTCTests(unittest.TestCase):
    def test_separation_across_plausible_laptop_geometries(self):
        for spacing in (20.0, 28.0, 40.0):
            for distance in (40.0, 50.0, 60.0):
                b = bank(xtc_speaker_spacing_cm=spacing, xtc_listen_distance_cm=distance)
                for ear in ("left", "right"):
                    self.assertGreater(b.measure_separation_db(300.0, 6000.0, ear)["min_db"], 15.0)

    def test_measurements_set_the_angle(self):
        b = bank(xtc_speaker_spacing_cm=30.0, xtc_listen_distance_cm=50.0)
        self.assertAlmostEqual(b.speaker_span_deg, 33.4, delta=0.1)

    def test_untouched_default_pair_is_replaced_but_custom_layout_is_kept(self):
        self.assertAlmostEqual(bank(default_stereo_speakers()).speaker_span_deg, 31.3, delta=0.1)
        self.assertAlmostEqual(bank(default_stereo_speakers(40.0, 2.2)).speaker_span_deg, 40.0, delta=0.1)

    def test_boost_is_capped(self):
        mag = np.abs(np.fft.rfft(bank().h_fir.astype(float), 8192))
        peak_db = 20.0 * np.log10(np.max(mag[:, 0] + mag[:, 1]))
        self.assertLess(peak_db, sb.LAPTOP_XTC_MAX_GAIN_DB + 0.5)

    def test_classic_mode_is_unchanged_by_the_laptop_settings(self):
        a = bank(xtc_mode="classic")
        b = bank(xtc_mode="classic", xtc_speaker_spacing_cm=40.0)
        np.testing.assert_array_equal(a.h_fir, b.h_fir)


if __name__ == "__main__":
    unittest.main()
