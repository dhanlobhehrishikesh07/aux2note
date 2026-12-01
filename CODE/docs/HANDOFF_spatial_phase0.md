# Spatial Audio v3 — Phase 0 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v046_spatial_phase0.zip`
Baseline: `aux2note_3d_spatial_atmos-v2.zip`

## What Was Built in Phase 0

1. **`CODE/spatial_math.py`**
   - World-frame right-handed geometry (+X right, +Y front, +Z up; metres, seconds).
   - `speed_of_sound(T) = 331.3 + 0.606 * T`, `woodworth_itd(az, el, a, T, itd_scale)`.
   - Float64 vector helpers (`vec3`, `norm`, `normalize`, `dot`, `cross`, `distance`, `angle_between`, `clamp`, `wrap_deg`).
   - Exact round-trip conversions: `spherical_to_cartesian`, `cartesian_to_spherical`, `cylindrical_to_cartesian`, `cartesian_to_cylindrical` (tested `< 1e-9` error).
   - Unit quaternions `(w, x, y, z)`: `quat_identity`, `quat_normalize`, `quat_conjugate`, `quat_inverse`, `quat_multiply`, `quat_from_axis_angle`, `quat_from_ypr`, `quat_to_matrix3`, `matrix3_to_quat`, `quat_rotate_vec`, and shortest-arc `quat_slerp`.
   - 4x4 homogeneous transforms: `make_transform`, `invert_transform`, `transform_point`, `transform_points`, `transform_direction`, `world_to_listener`, `listener_to_world`.
   - Specular ray reflection: `reflect(d, n) = d - 2 (d . n_hat) n_hat`.

2. **`CODE/spatial_params.py`**
   - Single-source-of-truth `PARAM_REGISTRY` / `PARAM_BY_KEY` with all 33 parameters from Section 2.4 of the v3 Developer Guide.
   - Each `ParamSpec` carries `key, group, label, unit, kind, min, max, choices, default, description, math_note`, plus clamping and strict validation.
   - `ParameterSet` container (`get`, `set`, `update`, `reset`, `to_dict`, `from_dict`, `clone`, `diff_from_defaults`) and `schema_by_group()` ready for auto-generated UI.

3. **`CODE/spatial_scene.py`**
   - `SPATIAL_VERSION = 2` and `SpatialSceneV2` holding `ListenerSpec`, `SpeakerSpec`, `RoomSpec` (Room A real + Room B virtual, cuboid/sphere, default home height `H = 2.6 m`), and `ParameterSet`.
   - Backwards-compatible properties (`listening_mode`, `room_wet`, `stage_radius`, `effective_rotation_deg`) synced to the registry so existing v2 engine/UI/export code continues working without changes.
   - Automatic v1 -> v2 migration (`migrate_v1_scene`, `migrate_v1_track_spatial`) setting `panner = "legacy"` and preserving all v1 settings so old projects sound identical.
   - `SourceKinematics` + `evaluate_source_kinematics(...)` (exposed on `SpatialConfig.evaluate_kinematics`) wrapping `SpatialConfig.evaluate` unchanged to return `(position, velocity dp/dt, facing)`.

4. **Migration Glue & Golden Regression Net**
   - `CODE/spatial_audio.py`: added `SpatialConfig.evaluate_kinematics(...)`; `evaluate(...)` untouched.
   - `CODE/project_io.py`: stamps `spatial_version = 2` on save and migrates v1 `.llproj` scenes automatically on load.
   - `CODE/tools/golden_spatial.py` + `CODE/tests/golden/spatial_v1_legacy.npz`: golden reference covering `headphones`, `laptop`, `surround_51`, and `bed_714`.
   - `CODE/tests/test_spatial_phase0.py`: 16 tests covering maths, parameter registry, v1/v2 migration, `.llproj` round-trip, analytic circular-orbit kinematics, and golden legacy audio (`max error = 0.000e+00`, well under `1e-5`).

## Verification Results

- `py_compile`: 86/86 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `python -m unittest tests.test_spatial_phase0 tests.test_spatial_3d -v`: **29/29 OK**.
- Core + Spatial suites (18 modules, excluding tests requiring `soundfile` / Tk display absent in headless sandbox): **299 tests run, 0 failures, 0 errors**.
- Run `python -m unittest discover -s tests -t . -v` on your Windows PC (where `soundfile` and Tk are installed) to execute all 516+ tests end-to-end.

## Next Step (Phase 1)

Start prompt:
> `Start Spatial Phase 1: build the speaker and listener data model and the 3D layout editor tab with presets, validity warnings, and live delay/gain readouts, using the parameter registry.`
