# Spatial Audio v3 — Phase 6 Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v052_spatial_phase6.zip`
Previous: `PROJECT_v051_spatial_phase5.zip`

## What Was Built in Phase 6

1. **`CODE/spatial_room.py`** (Room A real, Room B virtual, materials, RT60, modes, image sources, sphere ray tracing & Householder FDN)
   - **Materials Table (`MATERIALS_TABLE`):** 6 octave bands (125, 250, 500, 1k, 2k, 4k Hz) for `concrete`, `glass`, `plaster`, `wood_floor`, `carpet`, `curtain`, `foam`, and `open_window`; pressure reflection factor `R = sqrt(1 - alpha)` (`R = 0` for disabled openings).
   - **RT60 & Room Acoustics (`analyze_room`, `sabine_rt60`, `eyring_rt60`, `critical_distance_m`, `schroeder_frequency_hz`, `compute_cuboid_modes`):** area-weighted per-band absorption, Sabine & Eyring RT60 (auto-Eyring when `a_mean > 0.2`), sphere `V/S = R/3`, critical distance `d_c = 0.057 sqrt(Q V / RT60)`, Schroeder frequency `f_S = 2000 sqrt(RT60 / V)`, and cuboid standing-wave modes `f = (c/2) sqrt((nx/L)^2 + (ny/W)^2 + (nz/H)^2)`.
   - **Cuboid Image-Source Method (`compute_cuboid_image_sources`, `effective_er_order`):** orders 0..3 (6 / 24 / 62 images), exact parity/hit-count formula `u' = (1 - 2p) u_s + 2 q D`, excess delay `(r' - r)/c`, gain `(1/r') prod R_wall`, arrival direction for Phase 2 panning, and auto-LOD for high track counts.
   - **Sphere Ray Tracing (`trace_sphere_reflections`):** specular reflections via `spatial_math.reflect` (`d' = d - 2(d.n)n`) with explicit focus-echo warning at `2R / c`.
   - **8-Line Householder FDN (`HouseholderFDN`, `VirtualRoomProcessor`, `measure_schroeder_rt60`):** mutually prime delay lengths, orthogonal Householder feedback `A = I - (2/N) u u^T`, exact per-line gain `g_i = 10^(-3 m_i / (fs * RT60))`, per-band 1-pole loop damping, raised-cosine ER-to-late crossfade around `er_late_crossfade_ms` (~70 ms), and Schroeder T30 verification.
   - **Room A vs. Room B Comparison & Warnings (`compare_room_a_vs_room_b`):** compares `RT60_A`, `RT60_B`, `d_c`, `f_S`, nearest speaker distance, and first reflection delays; warns on Room B drier than Room A, listener beyond `d_c`, ER collision within 3 ms, and sphere focus echo; completely ignores Room A in `headphones` mode.

2. **Parameter Registry (`CODE/spatial_params.py`) & UI (`CODE/tab_layout.py`)**
   - Added `er_auto_lod`, `er_late_crossfade_ms`, `rt60_formula`, and `sphere_ray_count` to the `Room` group.
   - Added Room A / Room B shape, dimensions, and material controls, live Room A vs. Room B comparison & warnings readout, and a **Cuboid Room Modes Chart** canvas to `tab_layout.py`.

3. **Engine & Export Integration (`CODE/audio_engine.py`, `CODE/spatial_export.py`)**
   - Wired `VirtualRoomProcessor` (Room B FDN late bus, including smooth tail draining after clips end) into live playback and offline stereo export for v3 scenes while preserving bit-exact v1 `legacy` output (`0.000e+00`).

## Verification Results

- `py_compile`: 99/99 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase6` + `phase5` + `phase4` + `phase3` + `phase2` + `phase1` + `phase0` + `3d`: **82/82 OK**.
- Core + Spatial suites (24 test modules): **352 tests run, 0 failures, 0 errors**.
- **Householder FDN Schroeder T30 Verification:**
  - Target RT60=0.40 s -> Schroeder measured=0.398 s (err 0.50%, target < 10%)
  - Target RT60=0.80 s -> Schroeder measured=0.803 s (err 0.40%, target < 10%)
  - Target RT60=1.50 s -> Schroeder measured=1.503 s (err 0.18%, target < 10%)
  - Target RT60=2.50 s -> Schroeder measured=2.499 s (err 0.03%, target < 10%)
- **Real-Time Performance:**
  - Shared 8-line Householder FDN (256 frames @ 48 kHz): 0.143 ms (2.7% of 5.33 ms budget)

## Next Step (Phase 7)

Start prompt:
> `Start Spatial Phase 7: implement the sweep measurement and deconvolution, per-speaker delay/gain/EQ calibration with limits, bass management, and the approximate-room mode with warnings.`
