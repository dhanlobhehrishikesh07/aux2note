"""Desk Quad Phase E tests: tools/speaker_probe.py (docs/DESK_QUAD_PLAN.md section 7, Phase E).

All with synthetic recordings (no sound card, no phone):
  * Signals: one speaker per sweep, start marker on all four, levels, schedule.
  * Delay mode: injected delays of 0.5, 1 and 3 ms are recovered within 0.1 ms (the plan's
    "done when"), at 44.1 and 48 kHz, with noise, strong reflections, phone clock drift and a
    late start of the recording; the right speaker gets the right delay.
  * Failure cases give a clear ProbeError (missing speaker, recording started late, silence).
  * Level mode: injected level differences recovered within 0.3 dB; slider suggestions follow
    the "weakest stays at 0 dB, never above 0" rule.
  * Layout JSON: delay_ms written for FL FR RL RR only, everything else kept, backup made,
    loads back through the project's own loader; levels written through the registry.
  * Command line: analyze on a WAV file, dry run, --set validation, offline play, router swap.
  * Mutation checks: a fit without the clock term, picking the strongest instead of the
    earliest peak, and mixing up speakers each make a test fail.
"""

import copy
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

import numpy as np

from tests import _stubs  # noqa: F401
import desk_quad as dq
import spatial_layout as sl
import spatial_params as sp
from spatial_scene import SpatialSceneV2
from tools import speaker_probe as pr

SR = 48000
SPK = pr.SPEAKERS
FAST = pr.ProbeSettings(rounds=4)                 # 16 sweeps: keeps the tests quick
DEFAULT = pr.ProbeSettings.from_params()


def read_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def read_text(path):
    with open(path, "r", encoding="utf-8") as fh:
        return fh.read()


def equalise(arrivals):
    top = max(arrivals.values())
    return {k: top - v for k, v in arrivals.items()}


def sim_delay(inj, settings=FAST, **kw):
    train, _ = pr.build_delay_train(SR, settings)
    return pr.simulate_recording(train, SR, inj, **kw)


def max_err(result, inj):
    want = equalise(inj)
    return max(abs(result.delay_ms[k] - want[k]) for k in SPK)


class SignalTests(unittest.TestCase):
    def test_one_speaker_per_sweep_and_marker_on_all_four(self):
        train, info = pr.build_delay_train(SR, FAST)
        self.assertEqual(train.shape[1], 4)
        n = len(pr.make_sweep(SR, FAST))
        for m in range(FAST.n_sweeps):
            i = int(round((info["first_s"] + m * FAST.period_s) * SR))
            seg = train[i:i + n]
            active = [c for c in range(4) if np.any(seg[:, c] != 0.0)]
            self.assertEqual(active, [m % 4], f"sweep {m}")
        for h in (pr.LEAD_S, pr.LEAD_S + pr.HEADER_GAP_S):
            i = int(round(h * SR))
            self.assertTrue(all(np.any(train[i:i + n, c] != 0.0) for c in range(4)))

    def test_sweep_level_and_peak(self):
        for level in (-40.0, -20.0, -12.0):
            x = pr.make_sweep(SR, FAST, level_dbfs=level)
            rms = 20 * np.log10(np.sqrt(np.mean(x ** 2)))
            self.assertAlmostEqual(rms, level, delta=0.05)
            self.assertLessEqual(float(np.max(np.abs(x))), 0.99)
        x = pr.make_sweep(SR, FAST, level_dbfs=-6.0)               # the peak cap wins over the level
        self.assertAlmostEqual(float(np.max(np.abs(x))), 0.99, places=6)
        self.assertLess(20 * np.log10(np.sqrt(np.mean(x ** 2))), -6.0)

    def test_sweep_stays_in_band(self):
        x = pr.make_sweep(SR, FAST)
        spec = np.abs(np.fft.rfft(x, 8192)) ** 2
        f = np.fft.rfftfreq(8192, 1 / SR)
        inside = spec[(f >= 400) & (f <= 9000)].sum() / spec.sum()
        self.assertGreater(inside, 0.97)

    def test_level_train_one_speaker_at_a_time_and_rms(self):
        s = pr.ProbeSettings(level_hold_s=2.0, level_passes=1)
        train, info = pr.build_level_train(SR, s)
        for idx in range(s.n_segments):
            a = int(round((info["first_s"] + idx * info["segment_s"]) * SR)) + int(0.4 * SR)
            b = a + int(1.0 * SR)
            active = [c for c in range(4) if np.any(train[a:b, c] != 0.0)]
            self.assertEqual(active, [idx % 4])
            rms = 20 * np.log10(np.sqrt(np.mean(train[a:b, idx % 4].astype(np.float64) ** 2)))
            self.assertAlmostEqual(rms, s.level_dbfs, delta=0.3)

    def test_registry_group(self):
        self.assertIn("Speaker Probe", sp.GROUPS)
        for key in pr.PROBE_KEYS:
            spec = sp.PARAM_BY_KEY[key]
            self.assertTrue(spec.description and spec.math_note, key)
            self.assertEqual(spec.validate(spec.default, strict=True), spec.default)
            self.assertEqual(spec.validate(spec.max + 1e6), spec.max)       # clamps
        s = pr.ProbeSettings.from_params()
        self.assertEqual((s.rounds, s.period_s), (8, 1.0))


class DelayRecoveryTests(unittest.TestCase):
    def test_plan_done_when_0p5_1_3_ms_default_settings(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        rec, rate = sim_delay(inj, DEFAULT, snr_db=15.0)
        r = pr.analyze_delay_recording(rec, rate, DEFAULT)
        self.assertLess(max_err(r, inj), 0.1)
        self.assertLess(max_err(r, inj), 0.02)          # in practice far better than the 0.1 ms asked for

    def test_each_speaker_in_turn_gets_the_delay(self):
        for slow in SPK:
            inj = {k: 0.0 for k in SPK}
            inj[slow] = 1.0
            rec, rate = sim_delay(inj, snr_db=15.0)
            r = pr.analyze_delay_recording(rec, rate, FAST)
            self.assertAlmostEqual(r.delay_ms[slow], 0.0, delta=0.05, msg=slow)
            for k in SPK:
                if k != slow:
                    self.assertAlmostEqual(r.delay_ms[k], 1.0, delta=0.05, msg=f"{slow}/{k}")

    def test_phone_sample_rates_offsets_and_clock_drift(self):
        inj = {"FL": 0.0, "FR": 0.7, "RL": 2.2, "RR": 1.3}
        for rec_rate, drift in ((44100, -300.0), (48000, 0.0), (16000, 250.0), (44100, 250.0)):
            rec, rate = sim_delay(inj, rec_rate=rec_rate, drift_ppm=drift, offset_s=0.41, snr_db=15.0)
            r = pr.analyze_delay_recording(rec, rate, FAST)
            self.assertLess(max_err(r, inj), 0.1, f"{rec_rate} Hz {drift} ppm")
            self.assertAlmostEqual(r.clock_ppm, drift, delta=25.0)

    def test_noise_down_to_0_db_snr(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        rec, rate = sim_delay(inj, snr_db=0.0)
        self.assertLess(max_err(pr.analyze_delay_recording(rec, rate, FAST), inj), 0.1)

    def test_quiet_casio_loud_altec(self):
        inj = {"FL": 0.0, "FR": 0.0, "RL": 2.0, "RR": 2.0}
        gains = {"FL": 0.0, "FR": 0.0, "RL": -14.0, "RR": -14.0}
        rec, rate = sim_delay(inj, gains_db=gains, snr_db=15.0)
        self.assertLess(max_err(pr.analyze_delay_recording(rec, rate, FAST), inj), 0.1)

    def test_strong_late_reflection_does_not_win(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        # Every speaker has its own reflection, 3 dB LOUDER than the direct sound, 3 - 9 ms later.
        rec, rate = sim_delay(inj, reflection_db=+3.0, snr_db=15.0,
                              reflection_ms={"FL": 6.0, "FR": 3.0, "RL": 9.0, "RR": 5.0})
        self.assertLess(max_err(pr.analyze_delay_recording(rec, rate, FAST), inj), 0.1)

    def test_equalising_delays_make_all_four_arrive_together(self):
        inj = {"FL": 0.123, "FR": 0.61, "RL": 2.5, "RR": 1.9}
        rec, rate = sim_delay(inj, snr_db=15.0)
        r = pr.analyze_delay_recording(rec, rate, FAST)
        total = {k: inj[k] + r.delay_ms[k] for k in SPK}
        self.assertLess(max(total.values()) - min(total.values()), 0.1)
        self.assertAlmostEqual(min(r.delay_ms.values()), 0.0, places=9)
        self.assertTrue(all(v >= 0.0 for v in r.delay_ms.values()))
        self.assertAlmostEqual(sum(r.arrival_ms.values()), 0.0, places=9)

    def test_no_delay_gives_zero(self):
        rec, rate = sim_delay({k: 0.0 for k in SPK}, snr_db=15.0)
        r = pr.analyze_delay_recording(rec, rate, FAST)
        self.assertTrue(all(v < 0.05 for v in r.delay_ms.values()))
        self.assertEqual(r.warnings, [])

    def test_non_default_settings_roundtrip(self):
        s = pr.ProbeSettings(rounds=5, period_s=0.7, sweep_lo_hz=800.0, sweep_hi_hz=6000.0, sweep_ms=30.0)
        inj = {"FL": 0.0, "FR": 0.9, "RL": 1.4, "RR": 2.6}
        rec, rate = sim_delay(inj, s, snr_db=15.0)
        self.assertLess(max_err(pr.analyze_delay_recording(rec, rate, s), inj), 0.1)

    def test_recording_with_extra_noise_bursts_before_the_marker(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        rec, rate = sim_delay(inj, snr_db=15.0)
        rng = np.random.default_rng(3)
        for t in (0.1, 0.43, 0.9):                       # claps / door noise before the probe
            i = int(t * rate)
            rec[i:i + 200] += rng.standard_normal(200) * 0.05
        pad = np.zeros(int(3.0 * rate))
        self.assertLess(max_err(pr.analyze_delay_recording(np.concatenate([pad, rec]), rate, FAST), inj), 0.1)


class FitMutationTests(unittest.TestCase):
    def _slots(self, drift_ppm, inj, period=1.0, n=16):
        eps = drift_ppm * 1e-6
        return [(m, 5.0 + (1 + eps) * m * period + inj[SPK[m % 4]] * 1e-3) for m in range(n)]

    def test_fit_recovers_tau_exactly_with_drift(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        tau, eps, resid, keep, rej = pr.fit_arrivals(self._slots(400.0, inj), 1.0, 4)
        mean = sum(inj.values()) / 4
        for k, name in enumerate(SPK):
            self.assertAlmostEqual(tau[k] * 1e3, inj[name] - mean, places=6)
        self.assertAlmostEqual(eps * 1e6, 400.0, places=3)

    def test_without_the_clock_term_drift_would_break_it(self):
        # What a naive "gap minus 1.000 s" estimate does: it cannot tell 400 ppm of phone clock from delay.
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        slots = self._slots(400.0, inj)
        t = np.array([b for _, b in slots])
        m = np.array([a for a, _ in slots])
        naive = [float(np.mean((t - m * 1.0)[m % 4 == k])) * 1e3 for k in range(4)]
        naive = np.array(naive) - np.mean(naive)
        true = np.array([inj[k] for k in SPK]) - np.mean(list(inj.values()))
        self.assertGreater(float(np.max(np.abs(naive - true))), 0.5)      # the mutation fails by > 0.5 ms
        tau, *_ = pr.fit_arrivals(slots, 1.0, 4)
        self.assertLess(float(np.max(np.abs(tau * 1e3 - true))), 1e-6)

    def test_outlier_is_thrown_away(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        slots = self._slots(0.0, inj)
        slots[5] = (5, slots[5][1] + 0.02)               # a 20 ms wrong peak
        tau, eps, resid, keep, rej = pr.fit_arrivals(slots, 1.0, 4)
        self.assertEqual(rej, 1)
        mean = sum(inj.values()) / 4
        self.assertAlmostEqual(tau[1] * 1e3, inj["FR"] - mean, places=6)

    def test_earliest_peak_rule_in_assign_slots(self):
        times = np.array([10.0, 10.004])                  # direct, then a taller reflection
        heights = np.array([0.8, 1.0])
        got = pr.assign_slots(times, heights, 9.0, 1, 1.0)
        self.assertEqual(got[0][1], 10.0)
        got = pr.assign_slots(np.array([10.0, 10.004]), np.array([0.3, 1.0]), 9.0, 1, 1.0)
        self.assertEqual(got[0][1], 10.004)               # a weak early bump (< half) is not the click


class FailureTests(unittest.TestCase):
    def test_silent_speaker_is_named(self):
        inj = {k: 0.0 for k in SPK}
        train, _ = pr.build_delay_train(SR, FAST)
        train = train.copy()
        n_hdr = int((pr.LEAD_S + pr.HEADER_GAP_S + 0.5) * SR)
        train[n_hdr:, 3] = 0.0                            # RR silent after the marker
        rec, rate = pr.simulate_recording(train, SR, inj, snr_db=15.0)
        with self.assertRaises(pr.ProbeError) as cm:
            pr.analyze_delay_recording(rec, rate, FAST)
        self.assertIn("RR", str(cm.exception))

    def test_recording_started_after_the_marker(self):
        rec, rate = sim_delay({"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}, snr_db=15.0)
        with self.assertRaises(pr.ProbeError) as cm:
            pr.analyze_delay_recording(rec[int(2.2 * rate):], rate, FAST)
        self.assertIn("start", str(cm.exception).lower())

    def test_silence_and_too_short(self):
        with self.assertRaises(pr.ProbeError):
            pr.analyze_delay_recording(np.zeros(SR * 20), SR, FAST)
        with self.assertRaises(pr.ProbeError):
            pr.analyze_delay_recording(np.zeros(100), SR, FAST)

    def test_white_noise_only(self):
        rng = np.random.default_rng(1)
        with self.assertRaises(pr.ProbeError):
            pr.analyze_delay_recording(rng.standard_normal(SR * 25) * 0.1, SR, FAST)

    def test_a_lost_sweep_is_counted_for_the_right_speaker(self):
        train, info = pr.build_delay_train(SR, FAST)
        train = train.copy()
        i = int(round((info["first_s"] + 6 * FAST.period_s) * SR))       # sweep 6 belongs to RL
        train[i:i + int(0.05 * SR), :] = 0.0
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        rec, rate = pr.simulate_recording(train, SR, inj, snr_db=15.0)
        r = pr.analyze_delay_recording(rec, rate, FAST)
        self.assertEqual(r.n_used, {"FL": 4, "FR": 4, "RL": 3, "RR": 4})
        self.assertTrue(any("1 of 16" in w for w in r.warnings))
        self.assertLess(max_err(r, inj), 0.1)

    def test_huge_spread_warns(self):
        inj = {"FL": 0.0, "FR": 0.0, "RL": 14.0, "RR": 14.0}
        rec, rate = sim_delay(inj, snr_db=15.0)
        r = pr.analyze_delay_recording(rec, rate, FAST)
        self.assertTrue(any("ms, more than" in w for w in r.warnings))


class LevelTests(unittest.TestCase):
    S = pr.ProbeSettings(level_hold_s=2.5, level_passes=2)

    def sim(self, gains, snr_db=30.0, settings=None):
        s = settings or self.S
        train, _ = pr.build_level_train(SR, s)
        return pr.simulate_recording(train, SR, {k: 0.0 for k in SPK}, gains_db=gains, snr_db=snr_db), s

    def test_relative_levels_within_0p3_db(self):
        gains = {"FL": 0.0, "FR": -1.0, "RL": -6.0, "RR": -7.5}
        (rec, rate), s = self.sim(gains)
        r = pr.analyze_level_recording(rec, rate, s)
        for k in SPK:
            self.assertAlmostEqual(r.relative_db[k], gains[k] - min(gains.values()), delta=0.3, msg=k)
        self.assertAlmostEqual(min(r.relative_db.values()), 0.0, places=9)

    def test_front_louder_lowers_altec_only(self):
        gains = {"FL": 0.0, "FR": 0.0, "RL": -5.0, "RR": -5.0}
        (rec, rate), s = self.sim(gains)
        r = pr.analyze_level_recording(rec, rate, s)
        self.assertAlmostEqual(r.altec_db, -5.0, delta=0.3)
        self.assertEqual(r.ctk_db, 0.0)
        self.assertAlmostEqual(r.front_minus_rear_db, 5.0, delta=0.3)

    def test_rear_louder_lowers_ctk_only(self):
        gains = {"FL": -4.0, "FR": -4.0, "RL": 0.0, "RR": 0.0}
        (rec, rate), s = self.sim(gains)
        r = pr.analyze_level_recording(rec, rate, s)
        self.assertEqual(r.altec_db, 0.0)
        self.assertAlmostEqual(r.ctk_db, -4.0, delta=0.3)

    def test_suggestions_never_above_zero_and_clamped(self):
        for lv in ({"FL": 10.0, "FR": 10.0, "RL": 0.0, "RR": 0.0},
                   {"FL": 0.0, "FR": 0.0, "RL": 10.0, "RR": 10.0},
                   {"FL": 80.0, "FR": 80.0, "RL": 0.0, "RR": 0.0},
                   {"FL": 0.0, "FR": 0.0, "RL": 80.0, "RR": 80.0},
                   {"FL": 3.0, "FR": 3.0, "RL": 3.0, "RR": 3.0}):
            a, c, d = pr.suggest_sliders(lv)
            self.assertLessEqual(a, 0.0)
            self.assertLessEqual(c, 0.0)
            self.assertGreaterEqual(a, sp.PARAM_BY_KEY["quad_level_altec_db"].min)
            self.assertGreaterEqual(c, sp.PARAM_BY_KEY["quad_level_ctk_db"].min)
            self.assertTrue(a == 0.0 or c == 0.0)                      # the weaker pair stays at 0 dB
        self.assertEqual(pr.suggest_sliders({"FL": 80.0, "FR": 80.0, "RL": 0.0, "RR": 0.0})[0], -40.0)

    def test_suggested_sliders_equalise_the_pairs(self):
        lv = {"FL": 7.3, "FR": 6.1, "RL": 2.0, "RR": 3.0}
        a, c, d = pr.suggest_sliders(lv)
        front = 0.5 * (lv["FL"] + lv["FR"]) + a
        rear = 0.5 * (lv["RL"] + lv["RR"]) + c
        self.assertAlmostEqual(front, rear, places=9)

    def test_pair_imbalance_warning(self):
        gains = {"FL": 0.0, "FR": -3.0, "RL": -5.0, "RR": -5.0}
        (rec, rate), s = self.sim(gains)
        r = pr.analyze_level_recording(rec, rate, s)
        self.assertAlmostEqual(r.pair_imbalance_db["FL-FR"], 3.0, delta=0.3)
        self.assertTrue(any("FL-FR" in w for w in r.warnings))

    def test_loud_room_warns_and_a_drowned_speaker_is_an_error(self):
        gains = {"FL": 0.0, "FR": 0.0, "RL": -6.0, "RR": -6.0}
        (rec, rate), s = self.sim(gains, snr_db=8.0)
        r = pr.analyze_level_recording(rec, rate, s)
        self.assertTrue(any("room noise" in w for w in r.warnings))
        (rec2, rate2), s2 = self.sim({"FL": 0.0, "FR": 0.0, "RL": -60.0, "RR": -60.0}, snr_db=30.0)
        with self.assertRaises(pr.ProbeError):
            pr.analyze_level_recording(rec2, rate2, s2)

    def test_truncated_recording_is_an_error(self):
        (rec, rate), s = self.sim({k: 0.0 for k in SPK})
        with self.assertRaises(pr.ProbeError):
            pr.analyze_level_recording(rec[:int(0.6 * len(rec))], rate, s)

    def test_phone_at_44100(self):
        gains = {"FL": 0.0, "FR": -0.5, "RL": -4.0, "RR": -4.5}
        train, _ = pr.build_level_train(SR, self.S)
        rec, rate = pr.simulate_recording(train, SR, {k: 0.0 for k in SPK}, gains_db=gains, rec_rate=44100,
                                          snr_db=30.0, offset_s=0.3, drift_ppm=100.0)
        r = pr.analyze_level_recording(rec, rate, self.S)
        for k in SPK:
            self.assertAlmostEqual(r.relative_db[k], gains[k] - min(gains.values()), delta=0.3, msg=k)


def make_layout(path):
    ps = sp.ParameterSet()
    scene = SpatialSceneV2()
    scene.speakers = dq.make_desk_quad_preset("desk_quad_rect", ps)
    scene.layout_preset = "desk_quad_rect"
    sl.apply_auto_alignment(scene.speakers, scene.listener, scene.params)
    sl.save_layout_json(path, scene)
    return scene


class LayoutFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "layout.json")
        self.scene = make_layout(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    DELAYS = {"FL": 2.4, "FR": 2.1, "RL": 0.4, "RR": 0.0}

    def test_delays_written_and_loadable_by_the_project_loader(self):
        before = pr.load_layout(self.path)
        data = pr.apply_delays_to_layout(copy.deepcopy(before), self.DELAYS, {"date": "x"})
        bak = pr.write_layout(self.path, data)
        self.assertTrue(os.path.exists(bak))
        scene2 = sl.load_layout_json(self.path)
        got = {s.id: s.delay_ms for s in scene2.speakers}
        for k in SPK:
            self.assertAlmostEqual(got[k], self.DELAYS[k], places=4)
        for old, new in zip(self.scene.speakers, scene2.speakers):             # nothing else moved
            self.assertEqual((old.id, round(old.x, 4), round(old.y, 4), round(old.z, 4), old.gain_db, old.small),
                             (new.id, round(new.x, 4), round(new.y, 4), round(new.z, 4), new.gain_db, new.small))
        self.assertEqual(read_json(bak)["speakers"], before["speakers"])  # backup is the old file
        self.assertIn("speaker_probe", read_json(self.path))

    def test_other_speakers_and_unknown_keys_untouched(self):
        data = pr.load_layout(self.path)
        data["speakers"].append({"id": "SUB", "x": 0, "y": 0, "z": -1, "delay_ms": 5.0})
        data["my_note"] = {"keep": True}
        pr.apply_delays_to_layout(data, self.DELAYS)
        self.assertEqual(data["speakers"][-1]["delay_ms"], 5.0)
        self.assertEqual(data["my_note"], {"keep": True})

    def test_never_writes_a_negative_delay(self):
        data = pr.apply_delays_to_layout(pr.load_layout(self.path), {"FL": -0.2, "FR": 0.0, "RL": 0.0, "RR": 0.0})
        self.assertEqual([s["delay_ms"] for s in data["speakers"] if s["id"] == "FL"], [0.0])

    def test_not_a_quad_layout_is_refused(self):
        bad = os.path.join(self.tmp.name, "stereo.json")
        with open(bad, "w") as fh:
            json.dump({"speakers": [{"id": "L"}, {"id": "R"}]}, fh)
        with self.assertRaises(pr.ProbeError):
            pr.load_layout(bad)
        with self.assertRaises(pr.ProbeError):
            pr.load_layout(os.path.join(self.tmp.name, "missing.json"))
        with open(bad, "w") as fh:
            fh.write("not json")
        with self.assertRaises(pr.ProbeError):
            pr.load_layout(bad)

    def test_levels_written_through_the_registry(self):
        data = pr.apply_levels_to_layout(pr.load_layout(self.path), -4.84, 0.0, {"date": "x"})
        self.assertEqual(data["params"]["quad_level_altec_db"], -4.8)
        self.assertEqual(data["params"]["quad_level_ctk_db"], 0.0)
        data = pr.apply_levels_to_layout(data, -99.0, 5.0)
        self.assertEqual(data["params"]["quad_level_altec_db"], -40.0)         # clamped
        self.assertEqual(data["params"]["quad_level_ctk_db"], 0.0)              # never above 0 dB
        pr.write_layout(self.path, data)
        scene2 = sl.load_layout_json(self.path)
        self.assertEqual(scene2.params["quad_level_altec_db"], -40.0)

    def test_measured_delays_drive_the_live_renderer_to_simultaneous_arrival(self):
        # The loop the tool exists for: probe -> layout delay_ms -> the delay the renderer applies.
        inj = {"FL": 0.0, "FR": 0.45, "RL": 1.6, "RR": 2.2}
        rec, rate = sim_delay(inj, snr_db=15.0)
        r = pr.analyze_delay_recording(rec, rate, FAST)
        data = pr.apply_delays_to_layout(pr.load_layout(self.path), r.delay_ms)
        pr.write_layout(self.path, data, backup=False)
        scene2 = sl.load_layout_json(self.path)
        arrival = {s.id: inj[s.id] + s.delay_ms for s in scene2.speakers}
        self.assertLess(max(arrival.values()) - min(arrival.values()), 0.1)

    def test_geometry_extra_finds_latency_the_layout_does_not_know(self):
        data = pr.load_layout(self.path)
        c = 331.3 + 0.606 * float(data.get("params", {}).get("temperature_c", 20.0))
        prop = {}
        for s in data["speakers"]:
            p = np.array([s["x"], s["y"], s["z"]]) - np.array([data["listener"]["x"], data["listener"]["y"],
                                                                data["listener"]["z"]])
            prop[s["id"]] = float(np.linalg.norm(p)) / c * 1e3
        extra_true = {"FL": 0.0, "FR": 0.0, "RL": 0.8, "RR": 0.8}             # Casio electronics
        arrive = {k: prop[k] + extra_true[k] for k in SPK}
        mean = sum(arrive.values()) / 4
        extra = pr.geometry_extra_ms(data, {k: arrive[k] - mean for k in SPK})
        self.assertAlmostEqual(extra["RL"] - extra["FL"], 0.8, places=6)
        self.assertAlmostEqual(extra["FR"] - extra["FL"], 0.0, places=6)
        self.assertIsNone(pr.geometry_extra_ms({"speakers": [], "listener": {}}, {k: 0.0 for k in SPK}))


class VerifyTests(unittest.TestCase):
    """`play --apply-layout`: the probe played through the layout's delays arrives together."""

    def test_applied_delay_is_accurate_to_a_twentieth_of_a_sample(self):
        s = pr.ProbeSettings(rounds=3)
        train, info = pr.build_delay_train(SR, s)
        delays = {"FL": 2.4, "FR": 2.1234, "RL": 0.4, "RR": 0.0}
        out = pr.apply_layout_delays(train, SR, delays)
        self.assertEqual(out.shape[1], 4)
        n = len(pr.make_sweep(SR, s))
        i = int(round(info["first_s"] * SR)) - 200
        ref = pr.make_sweep(SR, s).astype(np.float64)
        for c, k in enumerate(SPK):
            col = out[:, c].astype(np.float64)
            m = c                                                          # sweep c belongs to speaker c
            a = int(round((info["first_s"] + m * s.period_s) * SR)) - 200
            seg = col[a:a + n + 600]
            # cross-correlation peak of the delayed sweep against the original, parabolic interpolation
            cc = np.correlate(seg, ref, mode="valid")
            j = int(np.argmax(cc))
            d = 0.5 * (cc[j - 1] - cc[j + 1]) / (cc[j - 1] - 2 * cc[j] + cc[j + 1])
            measured_ms = (j + d - 200) / SR * 1e3
            self.assertAlmostEqual(measured_ms, delays[k], delta=0.05 / SR * 1e3 + 0.005, msg=k)

    def test_zero_delays_leave_the_signal_unchanged(self):
        train, _ = pr.build_delay_train(SR, pr.ProbeSettings(rounds=3))
        out = pr.apply_layout_delays(train, SR, {k: 0.0 for k in SPK})
        np.testing.assert_allclose(out[:train.shape[0]], train, atol=1e-7)

    def test_probe_of_the_verify_run_shows_all_four_together(self):
        # Real room: acoustic arrival differences `inj`. Probe 1 measures them, the layout gets the
        # equalising delays, probe 2 plays through those delays: the spread must collapse.
        inj = {"FL": 0.0, "FR": 0.45, "RL": 1.6, "RR": 2.2}
        s = FAST
        rec, rate = sim_delay(inj, s, snr_db=15.0)
        r1 = pr.analyze_delay_recording(rec, rate, s)
        self.assertGreater(r1.spread_ms, 2.0)
        train, _ = pr.build_delay_train(SR, s)
        verify = pr.apply_layout_delays(train, SR, r1.delay_ms)
        rec2, rate2 = pr.simulate_recording(verify, SR, inj, snr_db=15.0)
        r2 = pr.analyze_delay_recording(rec2, rate2, s)
        self.assertLess(r2.spread_ms, 0.1)
        self.assertTrue(all(v < 0.1 for v in r2.delay_ms.values()))

    def test_cli_dry_run_with_a_layout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "layout.json")
            make_layout(path)
            data = pr.load_layout(path)
            pr.apply_delays_to_layout(data, {"FL": 2.4, "FR": 2.1, "RL": 0.4, "RR": 0.0})
            pr.write_layout(path, data, backup=False)
            buf = io.StringIO()
            with redirect_stdout(buf):
                code = pr.main(["play", "--mode", "delay", "--dry-run", "--apply-layout", path])
            self.assertEqual(code, 0)
            self.assertIn("FL 2.400 ms", buf.getvalue())
            self.assertIn("RR 0.000 ms", buf.getvalue())


class CommandLineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.layout = os.path.join(self.tmp.name, "layout.json")
        make_layout(self.layout)
        self.wav = os.path.join(self.tmp.name, "rec.wav")

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = pr.main(list(argv))
        return code, buf.getvalue()

    def write_wav(self, rec, rate, bits=16):
        from scipy.io import wavfile
        x = np.clip(rec / (np.max(np.abs(rec)) * 1.1), -1, 1)
        wavfile.write(self.wav, int(rate), (x * 32767).astype(np.int16) if bits == 16 else x.astype(np.float32))

    def test_analyze_wav_writes_the_layout_and_a_backup(self):
        inj = {"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}
        rec, rate = sim_delay(inj, DEFAULT, rec_rate=44100, snr_db=15.0, offset_s=0.2)
        self.write_wav(rec, rate)
        code, out = self.cli("analyze", self.wav, "--mode", "delay", "--layout", self.layout)
        self.assertEqual(code, 0, out)
        got = {s.id: s.delay_ms for s in sl.load_layout_json(self.layout).speakers}
        want = equalise(inj)
        for k in SPK:
            self.assertAlmostEqual(got[k], want[k], delta=0.1)
        self.assertTrue(any(n.startswith("layout.json.bak-") for n in os.listdir(self.tmp.name)))
        self.assertIn("Apply auto alignment", out)

    def test_float_wav_also_reads(self):
        rec, rate = sim_delay({"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}, DEFAULT, snr_db=15.0)
        self.write_wav(rec, rate, bits=32)
        x, sr = pr.read_recording(self.wav)
        self.assertEqual(sr, 48000)
        self.assertEqual(x.ndim, 1)

    def test_dry_run_writes_nothing(self):
        before = read_text(self.layout)
        rec, rate = sim_delay({"FL": 0.0, "FR": 0.5, "RL": 1.0, "RR": 3.0}, DEFAULT, snr_db=15.0)
        self.write_wav(rec, rate)
        code, out = self.cli("analyze", self.wav, "--layout", self.layout, "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(read_text(self.layout), before)
        self.assertEqual(os.listdir(self.tmp.name).count("layout.json"), 1)
        self.assertFalse(any(".bak" in n for n in os.listdir(self.tmp.name)))

    def test_big_spread_is_not_written_without_force(self):
        before = read_text(self.layout)
        rec, rate = sim_delay({"FL": 0.0, "FR": 0.0, "RL": 14.0, "RR": 14.0}, DEFAULT, snr_db=15.0)
        self.write_wav(rec, rate)
        code, out = self.cli("analyze", self.wav, "--layout", self.layout)
        self.assertEqual(code, 3)
        self.assertEqual(read_text(self.layout), before)
        code, out = self.cli("analyze", self.wav, "--layout", self.layout, "--force")
        self.assertEqual(code, 0)
        self.assertNotEqual(read_text(self.layout), before)

    def test_level_mode_writes_the_two_sliders(self):
        s = pr.ProbeSettings(level_hold_s=2.5, level_passes=2)
        train, _ = pr.build_level_train(SR, s)
        rec, rate = pr.simulate_recording(train, SR, {k: 0.0 for k in SPK},
                                          gains_db={"FL": 0, "FR": 0, "RL": -5, "RR": -5}, snr_db=30.0)
        self.write_wav(rec, rate)
        code, out = self.cli("analyze", self.wav, "--mode", "level", "--layout", self.layout,
                             "--set", "spk_probe_level_hold_s=2.5", "--set", "spk_probe_level_passes=2")
        self.assertEqual(code, 0, out)
        params = read_json(self.layout)["params"]
        self.assertAlmostEqual(params["quad_level_altec_db"], -5.0, delta=0.3)
        self.assertEqual(params["quad_level_ctk_db"], 0.0)

    def test_set_is_validated_by_the_registry(self):
        for bad in ("spk_probe_rounds=1", "spk_probe_rounds=abc", "quad_level_altec_db=-3", "nonsense", "x=1"):
            with self.assertRaises(pr.ProbeError, msg=bad):
                pr.settings_with_overrides([bad])
        self.assertEqual(pr.settings_with_overrides(["spk_probe_rounds=5"]).rounds, 5)

    def test_unreadable_recording_is_a_clean_error(self):
        with open(self.wav, "wb") as fh:
            fh.write(b"not a wav")
        code, out = self.cli("analyze", self.wav)
        self.assertEqual(code, 2)
        self.assertIn("WAV", out)

    def test_play_dry_run_and_router_orientation(self):
        code, out = self.cli("play", "--mode", "delay", "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(out.count("peak 0.23"), 4)
        # Only RL plays: back_panel_to_listener keeps it on column 2, keys_to_listener sends it to column 3.
        train = np.zeros((4096, 4), dtype=np.float32)
        train[:, 2] = 0.5
        self.assertEqual(list(np.nonzero(pr.run_offline(train, SR, "back_panel_to_listener"))[0]), [2])
        self.assertEqual(list(np.nonzero(pr.run_offline(train, SR, "keys_to_listener"))[0]), [3])

    def test_selftest_passes(self):
        code, out = self.cli("selftest")
        self.assertEqual(code, 0, out)
        self.assertIn("OK", out)


if __name__ == "__main__":
    unittest.main()
