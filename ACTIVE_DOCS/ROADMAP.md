# Roadmap

Last updated: 2026-11-11 12:30
Updated in PLAN mode (new phases) and DOC mode (ticking progress).

## Active phase
**Phase 10 Crackle Lab** (T018-T024). Done: T018 crackle_core, T020 raw capture tap, T019 analyze_audio tool, T021 Lab tab, T028 GUI polish, T022 matrix tool, T023 lab check and software baseline. Open: T024 (findings; needs the user's real captures from the Lab tab or `run_crackle_matrix.bat --quick`; full card). Known software candidate: effect tails cut at exact-silence blocks (see CHANGELOG T023).

## Planned
- [~] **Phase 10: Crackle Lab (evidence first), in progress (all done except T024, which needs real captures).** Capture the raw sound card input with per-block timing, analyze it into a small pack Claude can read (JSON, CSV, PNG), run the same captures in every engine mode, decide hardware or software. T018-T024.
- [ ] **Phase 11: offline cleanup.** Heavy, non-real-time restoration of a recorded track (declick, decrackle, hum, declip, denoise), non-destructive "Enhance" button. T025-T027.
- [ ] **Phase 12: click-free audio finish and sign-off (deferred behind Phases 9-11, D014, D018).** T002 EQ and delay-feedback smoothing, T003 crossfades, T004 real-PC QA results, T005 noise-gate threshold control, T006 Windows packaging, T007 phase check.
- [ ] Real-time versions of the cleanup (light declick, limiter changes) if the offline methods prove worth it and the CPU budget allows.
- [ ] Master bus cost reduction (single chain or cheaper path). Only if the real-PC soak at block 128 with all effects keeps showing late blocks after T002/T003. Needs a plan after T004 results.
- [ ] Block 64 measurements on the real PC (round trip, 10-minute typical-effects soak). User-side runs, then a small task to record them.
- [ ] Look-ahead limiter (costs latency; only if the soft limiter proves not enough).

## Completed
- [x] Phase 9 (rc11, T008-T017): tabbed full-screen GUI (top bar, Tracks / Mixer / Audio / Debug tabs, zoom, clip editing aids, UI scale 80-200 percent). 373 tests; real-PC checks M19-M28 open. Audited 2026-11-11: all claims held, gaps in T028.
- [x] Phase 0: test safety net (38 tests, golden DSP baseline). Imported, pre-template.
- [x] Phase 1: WASAPI exclusive engine + fallback ladder.
- [x] Phase 2: callback safety (no lock), pre-allocated recording, record offset.
- [x] Phase 3: DSP vectorization (chain 87 % -> about 10 % of block time at block 64 in the sandbox).
- [x] Phase 4a/4b: telemetry, status line, LOAD graph, audio settings panel, settings.json.
- [x] Phase 5: in-app latency calibration.
- [x] Phase 6: Debug Center and logging.
- [x] Phase 7 (+ rc2-rc5): QA, packaging docs, live soak, power-plan finding, safe block sizes.
- [x] rc6-rc9: fixes found by the manual checklist (AUTO device pick, small-screen layout, ruler zoom, export button).
- [x] Phase 8 (rc10): clean audio pack (STOP really stops, CLEAN INPUT, ADAA distortion, soft limiter, smoothing, tails and denormals).
