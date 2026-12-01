# Spatial Audio v3 — Phase 1 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v047_spatial_phase1.zip`
Previous: `PROJECT_v046_spatial_phase0.zip`

## What Was Built in Phase 1

1. **`CODE/spatial_layout.py`** (pure Python/NumPy/SciPy, headless-testable)
   - **Presets (`make_preset_layout`):** `stereo` (reads `speaker_span_deg` from Parameter Registry, default `30°`), `5.1`, `7.1.4`, `quad`, `cube`, and `custom`.
   - **Live Derived Metrics (`compute_speaker_metrics`, `apply_auto_alignment`):** transforms every speaker into listener-local frame via `ListenerSpec.world_to_listener`, computes `r_i`, `azimuth_deg`, `elevation_deg`, time alignment `delay_i = (r_max - r_i) / c`, and level alignment `gain_i = (max(r_i, r_min) / r_ref) ** distance_law_exp` (all parameters from `spatial_params.ParameterSet`).
   - **Click Arrival Verification (`simulate_aligned_click`):** models impulse propagation `t_i = r_i / c + delay_i` and `1/r` roll-off; unit tests verify all speaker arrivals coincide at the listener within `< 1` sample even for asymmetric layouts and off-center listeners.
   - **Layout Validity Checks (`check_layout_warnings`):**
     - `coincident_speakers` (`< 0.05 m`)
     - `too_close` (`< 0.30 m`)
     - `listener_too_close` (`< 0.30 m`)
     - `sphere_hole_gt_90` (covering radius `> 90°` on S² via 606-point Fibonacci + cardinal poles grid)
     - `listener_outside_hull` (3D `ConvexHull` for volumetric arrays, 2D XY `ConvexHull` for planar arrays)
   - **Editing & Persistence:** `snap_position` (`off`, `grid_0.1`, `grid_0.25`, `grid_0.5`, `ring_15`), `find_mirror_partner` + `apply_mirror_edit`, and `save_layout_json` / `load_layout_json`.

2. **`CODE/tab_layout.py`** (7th tab **`Layout`**, `Ctrl+7`)
   - Interactive 3D perspective viewport (pure Tkinter, zero extra dependencies) with draggable speakers and listener (left-drag X/Y in metres, Shift/right-drag height Z, drag background to orbit, scroll wheel zoom, `3D/Top/Front/Side` camera views).
   - Live speaker table (`ID`, `On`, `r (m)`, `Az°`, `El°`, `Dly ms`, `Gain dB`), live color-coded layout warnings panel, `+ Speaker` / `Remove` / `Aim All -> Listener`, `AUTO-ALIGN DELAYS & GAINS`, `Mirror Symmetry (L<->R)`, `Snap`, and `SAVE/LOAD LAYOUT...` (`.json`).
   - Exact numeric inspector for selected Speaker (`id, x, y, z, delay_ms, gain_db, polarity, enabled`), Listener (`x, y, z, yaw, pitch, roll -> orientation_quaternion`), and Parameter Registry acoustic controls (`output_mode`, `temperature_c`, `ref_distance_m`, `min_distance_m`, `distance_law_exp`, `speaker_span_deg`).

3. **Integration Updates**
   - `CODE/spatial_scene.py`: added `ListenerSpec.orientation_quaternion` alias + `set_ypr()`, `SpeakerSpec.aim_at()`, and `SpatialSceneV2.layout_preset`.
   - `CODE/audio_engine.py` & `CODE/app.py`: upgraded `engine.spatial_scene` to `SpatialSceneV2` (full backwards compatibility with v1 projects & DSP).
   - `CODE/tabs.py` & `CODE/tab_spatial.py`: registered 7th tab `"layout"` (`Ctrl+7`) and mirrored real scene speaker positions into `3D Stage`.

## Verification Results

- `py_compile`: 89/89 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase1` + `tests.test_spatial_phase0` + `tests.test_spatial_3d`: **39/39 OK**.
- Core + Spatial suites (19 test modules, excluding tests requiring `soundfile` / Tk display absent in headless sandbox): **309 tests run, 0 failures, 0 errors**.

## Next Step (Phase 2)

Start prompt:
> `Start Spatial Phase 2: implement VBAP with imaginary speakers and MDAP width, the Ambisonic decoder option, and the r_V/r_E diagnostics panel, with tests for continuity and norm.`
