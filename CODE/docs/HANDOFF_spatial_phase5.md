# Spatial Audio v3 — Phase 5 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v051_spatial_phase5.zip`
Previous: `PROJECT_v050_spatial_phase4.zip`

## What Was Built in Phase 5

1. **`CODE/spatial_source.py`** (Physical source behavior & extra 3D motion generators)
   - **Orientation & Directivity:** `directivity_angle_rad`, `directivity_gain` (`g_dir = a + (1 - a) * cos(theta_f)`, exact at 0°, 90°, 180°), `directivity_rear_cutoff_hz`, and stateful `DirectivityFilter` (polar gain + gentle rear HF 1-pole roll-off reaching `directivity_hf_rolloff_hz` at 180° for cardioid/figure-8 sources).
   - **Decorrelated Source Width:** `spread_directions_tangent` + `DecorrelatedWidthProcessor` splitting mono audio into `n` (`1, 3, 5`) cascaded Schroeder 1st-order all-pass decorrelated copies (`|H_ap(e^jw)| == 1.0`) with sub-ms delays (`< 1 ms`), each scaled by `1 / sqrt(n)` so summed incoherent power and VBAP speaker power stay constant within `< 0.1 dB`.
   - **Near-Field Proximity:** `near_field_boost_db` (`+(1 - r / r_nf) * near_field_shelf_db`, default `+(1 - r) * 3 dB` for `r < 1 m`), `near_field_ild_scale`, and stateful RBJ 2nd-order low-shelf `NearFieldShelfFilter` (exact bypass for `r >= r_nf`).
   - **Occlusion & Optional Fresnel Diffraction:** `OccluderBox`, `room_wall_occluders`, exact 3D Kay-Kajiya `segment_intersects_aabb`, `fresnel_diffraction_amount` (`N_F = 2 * delta_d / lambda` around silhouette edges perpendicular to the ray), `evaluate_occlusion` (changes strictly when line of sight crosses a wall/box: default `-6 dB` and `1500 Hz`), and stateful `OcclusionFilter`.
   - **Velocity Tools & Combined Processor:** `compute_velocity_modulation` (off by default) and `SourcePhysicsProcessor`.
   - **Extra Motion Generators (all returning `SourceKinematics`):** `eval_bezier_motion`, `eval_spline_motion` (Catmull-Rom), `eval_damped_pendulum_motion`, `eval_bounce_loss_motion` (ballistic bounce with restitution `e`), `FollowAttractAgent` (spring-damper), and `FlockingSimulation` / `generate_flocking_paths` (Reynolds Boids).

2. **Parameter Registry (`CODE/spatial_params.py`) & UI (`CODE/tab_layout.py`)**
   - Added 13 Phase 5 settings in the `Source` group (`directivity_hf_rolloff_hz`, `width_copies`, `near_field_enabled`, `near_field_radius_m`, `near_field_shelf_db`, `near_field_shelf_hz`, `occlusion_enabled`, `occlusion_lpf_hz`, `occlusion_atten_db`, `diffraction_enabled`, `velocity_mod_enabled`, `velocity_bright_hz_per_ms`, `velocity_wet_per_ms`) and exposed them in the Layout tab Parameter Registry inspector.

3. **Scene, Motion & Engine Integration (`CODE/spatial_scene.py`, `CODE/spatial_audio.py`, `CODE/audio_engine.py`, `CODE/spatial_export.py`)**
   - Added serialized `occluders` to `SpatialSceneV2`.
   - Added `bezier`, `spline`, `damped_pendulum`, `bounce_loss` to `MOTION_MODES`, per-track facing/directivity/width/curve fields to `SpatialConfig`, and `flocking` to `BULK_PRESETS`.
   - Wired `SourcePhysicsProcessor` into live playback and offline stereo export (when `panner != "legacy"`), keeping migrated v1 `legacy` scenes bit-exact (`0.000e+00`).

## Verification Results

- `py_compile`: 97/97 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase5` + `phase4` + `phase3` + `phase2` + `phase1` + `phase0` + `3d`: **73/73 OK**.
- Core + Spatial suites (23 test modules): **343 tests run, 0 failures, 0 errors**.

## Next Step (Phase 6)

Start prompt:
> `Start Spatial Phase 6: implement the cuboid and sphere room models, materials table, RT60 and mode readouts, image-source early reflections, FDN tail, and the Room A versus Room B comparison and warnings.`
