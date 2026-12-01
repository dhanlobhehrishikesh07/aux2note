# Spatial Audio v3 — Phase 8 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v054_spatial_phase8.zip`
Previous: `PROJECT_v053_spatial_phase7.zip`

## What Was Built in Phase 8

1. **`CODE/spatial_head_tracking.py`** (Head tracking, listener translation, sweet-spot map, 16-ch HOA3 & experimental WFS)
   - **Head-Frame Transform & Quaternion Smoothing:** `world_to_head_frame` (`p_h = q_head^-1 * (p_world - L)`), `head_to_world_frame`, and lock-free `HeadTrackerSmoother` supporting both fixed **One-Pole SLERP** (`head_smooth_hz`) and velocity-adaptive **One-Euro SLERP** (`head_smooth_mode = "one_euro"`, `head_one_euro_beta`).
   - **OSC / UDP & Camera Input:** pure-Python OSC 1.0 codec (`encode_osc_message`, `parse_osc_packet`) and background UDP receiver `OSCHeadTracker` handling `/head/ypr`, `/head/quat`, `/head/pos`, `/head/pose`, plus external camera hook `feed_camera_pose`.
   - **Listener-Translation Control-Rate Updater:** `ListenerMotionController` recomputes per-speaker alignment delays, gains, and VBAP matrices at `listener_control_hz` (~100 Hz) while smoothing gains (`GainVectorSmoother`) and fractional delays (`FractionalDelayLine`) across blocks for click-free listener motion.
   - **Sweet-Spot Error Map:** `compute_sweet_spot_map` generates a 2D horizontal `(x, y)` heat map of mean Gerzon `r_E` localization error versus listener position for the active speaker layout.
   - **Third-Order Ambisonics (16-ch HOA3) Internal Bus:** `HOA3RotationBus` encodes M tracks via `B = Y_3^T X`, rotates the full 16-channel soundfield in one 16×16 matrix multiply `B' = R_SH3(q_head^-1) B` (exact to `< 1e-5` float32), and decodes flexibly to any speaker layout via `D @ B'`.
   - **Experimental 2.5D Wave Field Synthesis:** `WFSRenderer` (documented as experimental) computes secondary-source visibility masks, driving delays, 2.5D amplitude weights, `+3 dB/oct` pre-filter, and spatial aliasing limit `f_alias = c / (2 * dx)`.

2. **Parameter Registry (`CODE/spatial_params.py`) & Engine / UI (`CODE/audio_engine.py`, `CODE/tab_layout.py`)**
   - Added `head_smooth_mode`, `head_one_euro_beta`, `head_osc_port`, `listener_control_hz`, `hoa_internal_enabled`, `wfs_enabled`, and `wfs_ref_line_m`.
   - Wired live `HeadTrackerSmoother` + `world_to_head_frame` into `audio_engine.py` (leaving `head_tracking = "off"` bit-exact at `0.000e+00`).
   - Added Phase 8 Parameter Registry controls and a **Sphere `r_E` Map / Sweet-Spot XY Map** toggle in `tab_layout.py`.

## Verification Results

- `py_compile`: 103/103 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase8` + `phase7`..`phase0` + `3d`: **98/98 OK**.
- Core + Spatial suites (26 test modules): **368 tests run, 0 failures, 0 errors**.
- **Real-Time Performance (48 kHz / block 256 = 5.33 ms budget, target < 50%):**
  - 100 tracks x 256 frames HOA3 (16-ch encode + 16x16 rotate + 20-spk decode): 0.885 ms (16.6% of 5.33 ms budget)

## Next Step (Phase 9 — Final Phase!)

Start prompt:
> `Start Spatial Phase 9: add the Export Dialog options (AmbiX, ADM, stereo, beds, optional room-free export), the Parameter Registry GUI with math tooltips and reset-to-default, the full benchmark and test suite, and the final docs and cleanup.`
