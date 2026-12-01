# Spatial Audio v3 — Phase 3 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v049_spatial_phase3.zip`
Previous: `PROJECT_v048_spatial_phase2.zip`

## What Was Built in Phase 3

1. **`CODE/spatial_propagation.py`** (Propagation delay, Doppler, interpolation & air absorption)
   - **`FractionalDelayLine`:** circular delay buffer (`ceil(max_delay_ms * fs / 1000) + order`, padded to power-of-two ring) supporting Lagrange interpolation orders **1** (linear), **3** (cubic, default), **7** (8-tap), and **16-tap Blackman-windowed sinc** (`"sinc16"`) for offline export. Implements strictly continuous per-sample delay ramps across block boundaries and an anti-aliasing slew-rate clamp (`|dtau/dt| <= 0.499 < 0.5`) that counts clamps and raises a warning.
   - **`solve_retarded_time`:** solves `t - t_e = ||p(t_e) - L|| / c` via 2 fixed-point iterations (optional via `retarded_time_enabled`; default uses first-order `tau(t) = r(t) / c`).
   - **`PropagationProcessor`:** unifies distance `r(t) = ||p(t) - L||`, propagation delay + Doppler strength `tau_eff = tau_0 + s * (tau - tau_0)` (so `doppler_enabled = False` or `s = 0` holds fixed delay with zero pitch change), fractional delay line, air absorption filter, and smooth inverse-distance attenuation `(r_ref / max(r, r_min))^distance_law_exp`.
   - **Air Absorption (`air_absorption_cutoff_hz`, `iso9613_alpha_db_per_m`, `AirAbsorptionFilter`):** fast `18000 / (1 + k * r)` model (`k = 0.28 / m` at 20 °C, 50% RH) plus full **ISO 9613-1** atmospheric attenuation option (`air_absorption_mode = "iso9613"`).
   - **`BatchedPropagationBank`:** real-time-safe vectorized 2D power-of-two circular delay + Doppler + distance bank for 100+ tracks simultaneously.

2. **Parameter Registry (`CODE/spatial_params.py`) & UI (`CODE/tab_layout.py`)**
   - Added `retarded_time_enabled` (`bool`, default `False`) and `air_absorption_mode` (`"simple"`, `"iso9613"`, default `"simple"`).
   - Added all Phase 3 settings (`doppler_enabled`, `doppler_strength`, `max_delay_ms`, `frac_delay_order`, `retarded_time_enabled`, `humidity_pct`, `air_absorption_mode`) to the Layout tab Parameter Registry editor.

3. **Engine & Export Integration (`CODE/audio_engine.py`, `CODE/spatial_export.py`)**
   - Live audio engine runs `PropagationProcessor` on active 3D tracks whenever `doppler_enabled = True` (resets delay state cleanly on STOP).
   - Offline stereo and surround renderers run `PropagationProcessor(..., offline_sinc16=True)` when `doppler_enabled = True`.
   - Default `doppler_enabled = False` keeps v1/v2 golden legacy output bit-exact (`0.000e+00`).

## Verification Results

- `py_compile`: 93/93 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase3` + `phase2` + `phase1` + `phase0` + `3d`: **58/58 OK** (10 m/s receding 1 kHz tone shifted by `29.119 Hz` within `< 0.01%` vs 1% acceptance target; `tau` strictly continuous; `doppler_strength = 0` gives `0.0 Hz` shift).
- Core + Spatial suites (21 test modules): **328 tests run, 0 failures, 0 errors**.
- **100-Track Batched Propagation Benchmark (48 kHz / block 256 = 5.33 ms budget, target < 50%):**
  - 100 tracks x 256 frames (Lagrange-1): 1.075 ms (20.2% of 5.33 ms budget)
  - 100 tracks x 256 frames (Lagrange-3): 1.938 ms (36.3% of 5.33 ms budget)
  - 100 tracks x 256 frames (Lagrange-7): 4.640 ms (87.0% of 5.33 ms budget)

## Next Step (Phase 4)

Start prompt:
> `Start Spatial Phase 4: implement the min-phase plus ITD HRTF path with an optional SOFA loader, and the frequency-domain regularised crosstalk-cancellation FIR for two speakers, with separation tests.`
