"""Desk Hex Phase H3: speaker_test T1..T10 for 6 speakers, CLI, hex_test wrapper."""
import io
import os
import sys
import unittest
from contextlib import redirect_stdout

import numpy as np

import speaker_test as st
from speaker_sets import HEX_SET
from tools import hex_test
from tools import speaker_test_cli as cli

SR = 48000


def nonzero_cols(arr):
    return tuple(i for i in range(arr.shape[1]) if np.any(arr[:, i] != 0.0))


class HexSpeakerTestH3Tests(unittest.TestCase):
    def test_t1_identify_six_speakers_one_to_six_beeps_only_target_nonzero(self):
        loop = st.build_loop("T1", SR, speaker_set=HEX_SET)
        self.assertEqual(loop.shape[1], 6)
        # Never two speakers sounding simultaneously
        self.assertTrue(np.all((np.abs(loop) > 0.0).sum(axis=1) <= 1))
        # Count distinct beep bursts per speaker column: FL=1, FR=2, SL=3, SR=4, RL=5, RR=6
        for idx, sid in enumerate(HEX_SET.beep_order):
            col = HEX_SET.column_of[sid]
            active = np.abs(loop[:, col]) > 1e-6
            # Compute 20 ms block RMS envelope to count distinct 120 ms beeps (300 ms period)
            win = int(0.02 * SR)
            n_blk = len(loop) // win
            env = np.sqrt(np.mean(loop[:n_blk * win, col].reshape(n_blk, win) ** 2, axis=1)) > 0.05
            bursts = np.where(np.diff(np.concatenate(([0], env.astype(int)))) == 1)[0]
            self.assertEqual(len(bursts), idx + 1, f"{sid} expected {idx + 1} beeps, got {len(bursts)}")

    def test_t2_solo_and_t8_bass_only_target_column_nonzero(self):
        for sid in HEX_SET.speaker_ids:
            loop = st.build_loop("T2", SR, speaker_set=HEX_SET, targets=(sid,))
            self.assertEqual(nonzero_cols(loop), (HEX_SET.column_of[sid],))
            rms = float(np.sqrt(np.mean(loop[:, HEX_SET.column_of[sid]] ** 2)))
            self.assertAlmostEqual(rms, 1.0, places=5)
        b = st.build_loop("T8", SR, speaker_set=HEX_SET, targets=("SL",))
        self.assertEqual(nonzero_cols(b), (HEX_SET.column_of["SL"],))

    def test_t3_pairs_and_t6_polarity(self):
        loop = st.build_loop("T3", SR, speaker_set=HEX_SET, targets=("SL", "SR"), hold_s=1.0)
        self.assertEqual(nonzero_cols(loop), (2, 3))
        np.testing.assert_allclose(loop[:, 2], loop[:, 3], atol=1e-12)

        pol = st.build_loop("T6", SR, speaker_set=HEX_SET, targets=("SL", "SR"), hold_s=1.0)
        self.assertEqual(nonzero_cols(pol), (2, 3))
        half = pol.shape[0] // 2
        # First half in phase, second half inverted
        np.testing.assert_allclose(pol[:half, 2], pol[:half, 3], atol=1e-12)
        np.testing.assert_allclose(pol[half:, 2], -pol[half:, 3], atol=1e-12)

    def test_t4_level_and_t9_clip_all_six_speakers_one_at_a_time(self):
        for tid in ("T4", "T9"):
            loop = st.build_loop(tid, SR, speaker_set=HEX_SET, hold_s=0.5)
            self.assertEqual(loop.shape[1], 6)
            self.assertEqual(nonzero_cols(loop), (0, 1, 2, 3, 4, 5))
            self.assertTrue(np.all((np.abs(loop) > 0.0).sum(axis=1) <= 1))

    def test_t5_delay_and_t10_all_six_active(self):
        c = st.build_loop("T5", SR, speaker_set=HEX_SET)
        self.assertEqual(nonzero_cols(c), (0, 1, 2, 3, 4, 5))
        for k in range(1, 6):
            np.testing.assert_allclose(c[:, k], c[:, 0], atol=1e-12)
        a = st.build_loop("T10", SR, speaker_set=HEX_SET)
        self.assertEqual(nonzero_cols(a), (0, 1, 2, 3, 4, 5))
        # Independent channels (low correlation)
        corr = abs(float(np.corrcoef(a[:, 2], a[:, 3])[0, 1]))
        self.assertLess(corr, 0.05)

    def test_t7_circle_visits_ring_order_and_constant_power(self):
        az = np.linspace(0.0, 360.0, 720, endpoint=False)
        g = st.circle_gains(az, HEX_SET.azimuths_dict, speaker_set=HEX_SET)
        self.assertEqual(g.shape, (720, 6))
        np.testing.assert_allclose(np.sum(g * g, axis=1), 1.0, atol=1e-12)
        # Check exact speaker angles: only that speaker is 1.0
        for sid, ang in HEX_SET.default_azimuths:
            row = st.circle_gains(np.array([ang]), HEX_SET.azimuths_dict, speaker_set=HEX_SET)[0]
            expected = np.zeros(6)
            expected[HEX_SET.column_of[sid]] = 1.0
            np.testing.assert_allclose(row, expected, atol=1e-12)
        # Peak order around 0..360 deg: FR (+30), SR (+90), RR (+150), RL (210), SL (270), FL (330)
        peak_az = [az[int(np.argmax(g[:, HEX_SET.column_of[s]]))] for s in ("FR", "SR", "RR", "RL", "SL", "FL")]
        self.assertEqual(peak_az, sorted(peak_az))

    def test_player_level_and_swapped_column_map(self):
        sig = st.MultiChannelTestSignal("T2", SR, level_dbfs=-20.0, targets=("SL",),
                                        speaker_set=HEX_SET, column_map=(0, 1, 3, 2, 4, 5))
        out = np.zeros((4800, 6), dtype=np.float32)
        for i in range(0, 4800, 256):
            n = min(256, 4800 - i)
            sig.process(out[i:i + n], n)
        # Logical SL (2) mapped to column 3
        self.assertEqual(nonzero_cols(out), (3,))
        # Steady state RMS after 20 ms ramp (~960 samples) near -20 dBFS (0.1)
        rms = float(np.sqrt(np.mean(out[2000:, 3].astype(np.float64) ** 2)))
        self.assertAlmostEqual(20.0 * np.log10(rms), -20.0, delta=0.5)

    def test_cli_offline_hex_and_hex_test_wrapper(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = cli.main(["--offline", "--hex", "--test", "T4", "--targets", "SL", "--seconds", "0.2"])
        self.assertEqual(rc, 0)
        text = buf.getvalue()
        self.assertIn("set hex (6ch)", text)
        self.assertIn("column 2 (SL)", text)
        # hex_test modes all return 6-column float32 arrays
        for mode in ("identify", "noise", "pairs", "circle"):
            arr = hex_test.build(mode)
            self.assertEqual(arr.ndim, 2)
            self.assertEqual(arr.shape[1], 6)
            self.assertEqual(arr.dtype, np.float32)


if __name__ == "__main__":
    unittest.main()
