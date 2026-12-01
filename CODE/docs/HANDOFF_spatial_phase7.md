# Spatial Audio v3 — Phase 7 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v053_spatial_phase7.zip`
Previous: `PROJECT_v052_spatial_phase6.zip`

## What Was Built in Phase 7

1. **`CODE/spatial_calibration.py`** (Sweep measurement, deconvolution, height estimation, bounded Room A EQ, LR4 bass management & approximate mode)
   - **Test Signals:** `generate_exp_sine_sweep` (`x(t) = sin(K (e^(t/L) - 1))`, `L = T / ln(w2/w1)`, `K = w1 * L`), `generate_pink_noise` (`-3 dB/oct` 1/f), and `generate_delay_click`.
   - **Measurement & Deconvolution:** `deconvolve_sweep` (`h = IFFT(Y(w) conj(X(w)) / (|X(w)|^2 + eps))`), `smooth_fractional_octave` (1/6-octave default power smoothing), and `analyze_measurement` returning `SpeakerMeasurement` (arrival sample/ms within `< 1` sample, mid-band level dB, raw & smoothed magnitude within `< 0.5 dB`).
   - **Ceiling-Echo Height Estimation:** `solve_height_from_ceiling_echo` and `estimate_room_height_from_ir` solving `sqrt(d^2 + (2H - h_s - h_m)^2)` for `H`.
   - **Bounded Minimum-Phase Correction EQ:** `design_correction_eq_fir` computes `K_i(w) = target / |H_i(w)|` strictly clamped to `[-comp_max_cut_db, +comp_max_boost_db]` (default `-6 / +3 dB`), tapered smoothly outside `[comp_eq_f_lo_hz, comp_eq_f_hi_hz]`, converted to causal minimum-phase FIR with iterative bound polish so realized FIR response never exceeds limits. Applied ONLY when `roomA_comp_enabled == True` AND `room_a.measured == True`.
   - **LR4 Bass Management:** `design_lr4_crossover` (cascaded 2nd-order Butterworth SOS with `0.000 dB` flat sum `|H_LP + H_HP| == 1`) and stateful `BassManagementProcessor` routing bass below `xover_hz` from `small=True` speakers into LFE and reading `lfe_gain_db` from the Parameter Registry.
   - **Live Alignment & Approximate-Room Mode:** `recompute_live_alignment` and `SpeakerCalibrationProcessor`; when `room_a.measured == False` (only room dimensions typed), applies ONLY time/level alignment, skips EQ, and emits `approx_room_no_eq` warning.

2. **Parameter Registry (`CODE/spatial_params.py`) & Scene (`CODE/spatial_scene.py`)**
   - Added `comp_eq_fir_taps`, `comp_eq_f_lo_hz`, `comp_eq_f_hi_hz`, `comp_smooth_oct_denom`, `sweep_duration_s`, `sweep_f1_hz`, `sweep_f2_hz`, and `bass_mgmt_enabled`.
   - Added `small` (bool) and `eq_fir` (list of float taps) to `SpeakerSpec`.

3. **Export & UI Integration (`CODE/spatial_export.py`, `CODE/tab_layout.py`)**
   - Wired `BassManagementProcessor` into v3 surround bed export (`panner != "legacy"`), keeping v1 `legacy` bit-exact (`0.000e+00`).
   - Added `Small (LR4)` per-speaker checkbox, automatic live time/level alignment whenever the listener is moved or edited, Phase 7 Compensation/Bass registry fields, and Calibration/Approximate-Room status readout in `tab_layout.py`.

## Verification Results

- `py_compile`: 101/101 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase7` + `phase6`..`phase0` + `3d`: **90/90 OK**.
- Core + Spatial suites (25 test modules): **360 tests run, 0 failures, 0 errors**.

## Next Step (Phase 8)

Start prompt:
> `Start Spatial Phase 8: add head-orientation input with quaternion SLERP smoothing, listener-translation recalculation, the sweet-spot error map, and third-order Ambisonic rotation.`
