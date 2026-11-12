# Task queue (index only; details live in tasks/T###.md)

Line format: `- [ ] T### | W# | S/M | deps: T001, T002 or none | title`
Markers: `[ ]` ready/waiting, `[~]` in progress (max one), `[x]` done (move under Done).
Ready = `[ ]` and all deps are `[x]`. Lowest wave first, then lowest ID.
Every line needs a card `ACTIVE_DOCS/tasks/T###.md`. Wave and deps here must match the card (validate.py checks).

## Ready / waiting
- [~] T031 | W13 | M | deps: T030 | Read the split timing trace (owner file needed) and fix SplitStream
- [ ] T025 | W13 | M | deps: T024 | restore_core: offline cleanup of a recorded track (heavy processing allowed)
- [ ] T026 | W14 | M | deps: T025 | Enhance track: clean a recorded clip from the Tracks tab, original kept
- [ ] T027 | W15 | S | deps: T026 | Cleanup phase check
- [ ] T002 | W16 | M | deps: T027 | Smooth EQ band gains and delay feedback (no zipper clicks)
- [ ] T003 | W16 | M | deps: T027 | Crossfade at loop wrap and record punch-in/out
- [ ] T004 | W16 | S | deps: T027 | Record real-PC QA results (M1-M18) in docs/QA_RESULTS.md
- [ ] T005 | W17 | M | deps: T002, T017 | Noise-gate threshold control for CLEAN INPUT in the UI
- [ ] T006 | W17 | S | deps: T004 | Windows packaging scripts (PyInstaller spec + build bat + README section)
- [ ] T007 | W18 | S | deps: T003, T005, T006 | Audio phase check: full tests, rc11 release notes, QA doc refresh

## Done
- [x] T001 | W1 | S | deps: none | Map the existing code into PROJECT_MAP.md
- [x] T008 | W2 | M | deps: T001 | GUI foundation: theme, scalable fonts, scrollable frame, screenshot helper
- [x] T009 | W2 | S | deps: T001 | Timeline view model: zoom, fit, track height levels, readable ruler ticks
- [x] T010 | W3 | M | deps: T008 | App shell: persistent top bar + Tracks / Mixer / Audio / Debug tabs, full screen
- [x] T011 | W4 | M | deps: T009, T010 | Tracks tab: full-screen editing workspace with zoom and scroll
- [x] T012 | W4 | M | deps: T010 | Audio tab: settings, calibration and a big status view
- [x] T013 | W4 | M | deps: T010 | Debug tab: large log, live engine cards, load history, report preview
- [x] T014 | W4 | M | deps: T010 | Mixer tab: channel strips, master strip, inline FX rack
- [x] T015 | W5 | M | deps: T011 | Clip editing aids in the Tracks tab
- [x] T016 | W6 | M | deps: T011, T012, T013, T014, T015 | UI scale and zoom everywhere (Ctrl +, Ctrl -, Ctrl 0)
- [x] T017 | W7 | S | deps: T016 | GUI phase check: all tabs, screenshots, docs
- [x] T018 | W8 | M | deps: T017 | crackle_core: find clicks, dropouts, clipping, DC and hum, and say what they point to
- [x] T020 | W8 | M | deps: T017 | Raw capture tap in the engine: exact sound card input plus per-block timing
- [x] T019 | W9 | M | deps: T018 | analyze_audio tool: one command turns a capture into a small analysis pack for Claude
- [x] T021 | W10 | M | deps: T019, T020 | Lab tab: capture, analyze and open the pack from inside the app
- [x] T028 | W9 | S | deps: T017 | GUI polish from the Phase 9 audit: MASTER FX clipped at 1366 px, VOL/PAN overlap, Track.peak init
- [x] T022 | W10 | M | deps: T019, T020 | Engine-mode test matrix: same captures in every driver, mode, rate and block size
- [x] T023 | W11 | S | deps: T021, T022 | Crackle Lab check: tests, software-only baseline, user guide
- [x] T024 | W12 | M | deps: T023 | Findings: analyze the user's real captures and decide hardware or software
- [x] T029 | W12 | S | deps: none | Fix mouse-wheel crash in scroll_frame.py (str has no attribute winfo_containing)
- [x] T030 | W12 | M | deps: none | Fold the Split in/out patch into the project: tests, Debug / Lab counters, Lab verdict
