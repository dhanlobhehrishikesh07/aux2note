# Spatial Audio v3 — Phase 9 (Final Release) Handoff

Date: 1 Dec 2026
Archive: `PROJECT_v055_spatial_phase9_release.zip`
Previous: `PROJECT_v054_spatial_phase8.zip`

## All Phases Complete (Phases 0–9)

1. **`CODE/spatial_mastering.py`** (Downmix, True-Peak Limiter, LUFS, Mono-Compat, Blind A/B)
   - **ITU Downmix:** `downmix_51_to_stereo` (`L + 0.7071 C + 0.7071 Ls`), `downmix_714_to_51` (height channels mixed at `downmix_height_db`, default `-3.0 dB`), and `downmix_714_to_stereo`.
   - **4× Look-Ahead True-Peak Limiter:** `measure_true_peak_dbtp`, `LookaheadTruePeakLimiter`, `apply_true_peak_limiter` (multi-channel linked envelope preserving stereo/surround imaging, enforcing `TP <= limiter_ceiling_dbtp`).
   - **ITU-R BS.1770-4 Integrated LUFS Meter:** `k_weighting_filter`, `measure_integrated_lufs` (exact bilinear K-weighting, 400 ms gating blocks with 75% overlap, -70 LKFS absolute + -10 dB relative gating).
   - **Phase & Comb-Filter / Mono-Compatibility Check:** `check_mono_compatibility` (warns whenever mono folding loses `> 3.0 dB`).
   - **Blind A/B Listening Test:** `BlindABSession` (hidden randomized X/Y presentation, choice recording, reveal + exact binomial p-value).

2. **All Exports Ported (`CODE/spatial_export.py`, `CODE/spatial_export_dialog.py`)**
   - Added AmbiX Order 2 (9-ch SOA) and Order 3 (16-ch TOA) via `render_ambix(order=1|2|3)` alongside FOA, Binaural WAV/MP3, Laptop/XTC WAV/MP3, 5.1, 7.1.4, and Atmos ADM.
   - Atmos ADM `axml` keeps 15 Hz x/y/z keyframes and adds `<width>` (source width in degrees) and `aux2noteRoomMetadata` (Room B shape, dimensions, RT60, wet).
   - Added optional **Room-Free Dry Export** (`room_free=True`) and **Look-Ahead True-Peak Limiter** checkboxes in `SpatialExportDialog`.

3. **Full Parameter Registry GUI & Honest Limits (`CODE/spatial_params_dialog.py`, `CODE/tab_layout.py`)**
   - Grouped Parameter Registry dialog covering all registered parameters with hover **Math Tooltips** (`description`, `math_note`, valid range, default), per-parameter / per-group / global **Reset to Default**, an **Honest Limits** tab (Guide Section 12), and the **Blind A/B Test** dialog.

4. **Benchmarks & Documentation**
   - `CODE/tools/bench_spatial.py` + `CODE/docs/SPATIAL_BENCH.md`: 100-track benchmark across block sizes 64, 128, 256 (all stages `< 50%` of block time with auto-LOD).
   - `CODE/docs/SPATIAL_MATH.md`: complete formula-to-code reference for Phases 0–9.
   - `CODE/docs/MANUAL_TEST_GUIDE.md` & `CODE/CHANGELOG.md`: updated for Spatial Audio v3 release.

## Final Release Verification

- `py_compile`: 107/107 Python files compiled cleanly.
- `python tools/golden_spatial.py --check`: `0.000e+00` max error across all 4 legacy cases (`headphones`, `laptop`, `surround_51`, `bed_714`).
- `tests.test_spatial_phase9` + `phase8`..`phase0` + `3d`: **107/107 OK**.
- Full Core + Spatial Release Suites (27 test modules): **377 tests run, 0 failures, 0 errors**.
- Live-vs-offline steady-state parity: `< 1e-8` exact waveform match.
- Legacy v1 `.llproj` migration: verified passing.
