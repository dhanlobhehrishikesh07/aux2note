# Spatial Audio v3 — Phase 2 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v048_spatial_phase2.zip`
Previous: `PROJECT_v047_spatial_phase1.zip`

## What Was Built in Phase 2

1. **`CODE/spatial_panner.py`** (Renderer core & Gerzon diagnostics)
   - **`VBAPPanner`:** 3D spherical `ConvexHull` triangulation with precomputed `L^-1` per triplet, single-BLAS vectorized batch lookup (`pan_batch`), automatic imaginary nadir `(0, 0, -1)` when no speakers lie below `z = -0.05` (and zenith `(0, 0, +1)` for planar rings) with fixed-neighbor redistribution guaranteeing strict C^0 continuity across every triplet edge. Pairwise 2x2 VBAP (`g~ = p_2d^T L_2x2^-1`) for 2-speaker stereo with continuous rear crossfade wedge. Supports `power` (`||g||_2 = 1`), `amplitude` (`||g||_1 = 1`), and `energy` (VBIP `sqrt(g~)/||sqrt(g~)||_2`, exact r_E direction) norms, plus Pulkki **MDAP** width spreading (`vbap_spread_deg`) preserving loudness.
   - **`AmbisonicPanner`:** real spherical harmonics `sh_encode_sn3d(order, dirs)` for orders 1–3 (AmbiX ACN / SN3D: 4, 9, 16 channels), exact Daniel/Zotter 3D max-rE order weights `max_re_weights_3d(order)`, pseudo-inverse decoder `D = pinv(Y_spk^T) diag(a)`, vectorized `pan_batch`, and exact block-diagonal SH rotation matrix `sh_rotation_matrix(order, R3)` (`b' = R_sh @ b`, error `< 1e-12`).
   - **`LegacyPanner`**, **`distance_gain`** (`(r_ref / max(r, r_min))^exp`), **`GainVectorSmoother`** (real-time-safe linear block ramp), and **`SpatialPannerEngine`** (`compute_gain_matrix` -> `(N_spk, M_src)` for single-BLAS `Y = G @ X`).
   - **Gerzon Diagnostics:** `compute_gerzon_vectors` (r_V, r_E, lengths, angular errors, L2/L1 norms) and `compute_layout_coverage_map` (equirectangular Azimuth x Elevation sphere map).

2. **Parameter Registry (`CODE/spatial_params.py`)**
   - Added `ambisonic_order` (`1, 2, 3`, default `1`), `ambisonic_max_re` (`bool`, default `True`), and `"energy"` (VBIP) choice on `vbap_norm`.

3. **Diagnostics UI & Export Integration**
   - `CODE/tab_layout.py`: added Panning Registry controls (`panner`, `vbap_norm`, `vbap_spread_deg`, `ambisonic_order`, `ambisonic_max_re`), live per-source Az/El probe readout (`r_V`, `r_E`, lengths, errors, `||g||_2`, active gains), and interactive **Sphere Coverage Heatmap** (`r_E` error over Az x El with speaker overlay).
   - `CODE/tab_spatial.py`: added live selected-track Gerzon `r_V` / `r_E` readout to the 3D Stage HUD.
   - `CODE/spatial_export.py`: surround bed rendering (`5.1`, `7.1.4`) uses `SpatialPannerEngine` + `GainVectorSmoother` + registry `lfe_gain_db` when `panner != "legacy"`, while keeping `panner == "legacy"` bit-exact.

## Verification Results

- `py_compile`: 91/91 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase2` + `phase1` + `phase0` + `3d`: **51/51 OK**.
- Core + Spatial suites (20 test modules): **321 tests run, 0 failures, 0 errors**.
- **100-Track Real-Time Benchmark (48 kHz / block 256 = 5.33 ms budget, target < 50%):**
  - 100 tracks x 256 frames (7.1.4, vbap     ): 1.527 ms (28.6% of 5.33 ms budget)
  - 100 tracks x 256 frames (7.1.4, ambisonic): 2.273 ms (42.6% of 5.33 ms budget)

## Next Step (Phase 3)

Start prompt:
> `Start Spatial Phase 3: add the fractional delay line with Lagrange interpolation, propagation delay and optional Doppler with strength, and the distance law from settings, with the 10 m/s tone test.`
