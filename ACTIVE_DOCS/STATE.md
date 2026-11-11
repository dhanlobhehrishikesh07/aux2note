# Project state

**Project:** Live Looper Pro
**Last updated:** 2026-11-11 12:30
**Version:** 32
**Status:** READY
<!-- Status: READY | IN PROGRESS | INTERRUPTED -->
**Docs current through:** T023
**Code at:** T023
**Doc lag:** 0
<!-- Doc lag = number of unfolded notes below. 3+ -> DOC mode forced. 6+ -> coding refused unless user types `force`. -->
**Audit due:** no

## Goal
Make the GUI clear and comfortable (tabbed, full screen, zoomable). Then find out whether the crackle is hardware or software by capturing detailed, Claude-readable data in every engine mode, and clean recorded tracks offline. The older audio finish tasks come last.

## Current phase
Phase 10 Crackle Lab in progress: everything done and folded except T024 (findings from the user's real captures). Then Phase 11 offline cleanup T025-T027 and Phase 12 audio finish T002-T007.

## Last completed work
DOC (2026-11-11 12:30): folded T028, T022, T023 into CHANGELOG / ROADMAP / README / DECISIONS (D055-D058) / PROJECT_MAP; notes archived. Code last changed by T023 (519 tests OK). T003 card got the effect-tail bypass reads.

## Unfolded session notes
(none)

## Next task
Doc lag 0, no audit due (phase not finished). T024 (wave 12, full card) -> WORK, but it needs the user's real captures: attach analysis_pack.zip files or matrix_summary.md (run `run_crackle_matrix.bat --quick` or the Lab tab). Without them it stops INTERRUPTED and says what to run. If the user wants to skip real-PC evidence, they can type `task: T025` (T025 depends on T024, so it needs `force` or a card change).

## Known issues
- Software finding (T023): `render_mix` and the live callback (audio_engine.py ~592) skip a track's effect chain when the block is all zeros, so a clip ending in exact digital silence cuts its delay / reverb tail; a master effect repeats the cut as clicks (7 per channel, 350 ms apart, 3 s after the clip end). Padding with 1e-9 removes them. Not fixed, only recorded; T024 decides. Default distortion is normalised to full scale (gain staging, not a click). Speech-like material gave a weak false 50 Hz hum hypothesis.
- Doc drift (T023): the T023 card said QA_RESULTS had rows M1-M19; it had M1-M28. New Lab rows are M29-M33.
- Matrix tool (T022): never run on a real card; which drivers open, PortAudio status flags and the real time per run are unknown until T024. A run that falls back to another mode is logged as `fell_back` and not captured. The 5 s wait before each scenario is a plain sleep. Each run builds a new engine.
- Lab tab (T021): tested only with a fake engine stream and a patched / real crackle_report.run, never on a real card or with a real cable. The tone is a looping `Track("LAB TONE")` added to the engine, so a Mixer strip appears during tone captures. The analysis progress bar is indeterminate. report.png needs matplotlib (the tab says so without it) and sits below the fold at 1366x768. If a user closes the app mid-capture nothing is saved. Hint text and table column widths are fixed pixel / not scaled except progress bars, wraplengths and the image.
- Report tool (T019): the pack is built from crackle_core numbers that were tuned on synthetic signals only; the verdict text is a hypothesis. It calls the private `crackle_core._normalize_blocks`. ms.csv.gz rows are round(sr/1000) samples, so at 44.1 kHz the count drifts from 1 per ms on long files. Compare mode needs time-aligned files (`--offset`). The tool and its PNGs have not been run on a real capture yet (T024). Cosmetic: event spectrogram time axis is in seconds while the waveform is in ms.
- Capture tap (T020): tested only with fake streams. Real PortAudio `time_info` (cffi struct) and status flags are read with getattr and fall back to nan / 0; check on a real card in T022 / T024. `cb_ms` in blocks.csv.gz is measured around the whole body, a little above Telemetry's figure.
- Crackle detector (T018): tuned on synthetic signals only (sine, noise, harmonic bursts). Voiced-speech glottal pulses, 16-bit quantisation and real hardware clicks are untested; CLICK_K = 14 may need retuning in T024. The noise-floor figure only means something when the recording has quiet parts (`quiet_parts` flag). Width / amplitude of a click are approximate.
- UI scale (T016): at 200% on a 1366 px wide screen row 1 of the top bar is wider than the screen (175% fits). From 130% the top bar moves MASTER FX / + TRACK / IMPORT / EXPORT to a second line and the Tracks toolbar hides the Ctrl+wheel hint. Mixer strips are destroyed and rebuilt on every scale change (meters reset). tabs.TracksTab (old fallback) is not scaled. Real-Windows check of Ctrl+plus / Ctrl+minus / Ctrl+0 is open. A re-parented Tk frame needs `.lift()`.
- Mixer tab (T014): per-track level is `Track.peak`, an attribute the engine creates on the first block (read it with getattr). Meter canvases, fader lengths and meter colours are fixed at build time (T016 must rescale). Meter is post-fader using the target gain. Never name a Tk widget attribute `master` (it breaks Tkinter's parent chain; the tab uses `master_strip`). tests/test_phase9_shell.py load_tab test now uses a scratch tab name (T014 scope escape).
- Debug Center: the Load graph only shows the last 100 blocks; sub-tab order Log, Engine, Devices, Tracks, Load, Report is relied on by refresh() and tests (T013).
- Crackle cause unknown (hardware or software). Recorded tracks hold the signal after CLEAN INPUT, so they are not the raw card signal; the Crackle Lab phase adds a raw tap (T020).
- GUI at 1366x768 (old single-window layout) was cut off (DELIVERABLES/PLAN_gui_baseline). Resolved by T010: 3 track rows fully visible, Debug and Audio fill their tabs, test_phase9_shell.py builds the main window. Still open: real Windows check of maximize / F11 (sandbox has no window manager) and of Ctrl+wheel / Shift+wheel in the Tracks tab (tests use synthetic X11 wheel events).
- Cosmetic (T017 screenshots): at 1366x768 the MASTER FX button text is clipped in the top bar ("MASTER F"); fits at 1920x1080.
  Correction: fixed by T028 (master slider 60 px, top bar wraps by measured width). Real-Windows fonts not checked.
- Sandbox: run `apt-get update` before `apt-get install python3-tk`.
- Real-PC checks open: M2 retest (rc6+), M3, M5-M13 and the new phase 8 rows M14-M18 (T004 records them). v2.0 is not released until the user ticks them.
- Block 128 with every effect on every track: 6-7 late blocks per 10 minutes (safe size 256). Master bus still runs two full chains.
- Not smoothed yet: EQ band gains, delay feedback (T002). No crossfade at loop wrap and record punch (T003).
- Doc drift: README section 8 says pytest (crashes on user's PC, use unittest); docs/QA_RESULTS.md section 1 shows old test counts (T004, T007).
- Sandbox can run Tk under Xvfb after `apt-get install python3-tk`; it still cannot run the live soak, real audio, or a PyInstaller build.
- Sandbox gotcha (2026-11-10): `python3` is 3.13 but python3-tk installs for 3.12. Use `python3.12` for GUI tests and screenshots (`python3.12 -m pip install --break-system-packages numpy scipy soundfile lameenc pillow` once). PROJECT_MAP now says python3.12.
- Labels inside LabelFrame panels: T010 added `tabs.panelize()` (Panel.* styles) for the audio panel; other panels must call it too. The Audio panel buttons now use Neutral / Action / Stop styles (T012). Meter and load-graph canvases have fixed pixel sizes and hard-coded colours (T016 must rescale).
- Running the app or tests creates `CODE/logs/`; delete it before packing (pack.py may not exclude it).
- Correction (T028): VOL / PAN overlap fixed (thin Scale, width 8) and readouts widened to 5 characters. Original note follows.
- Track header (T011): VOL and PAN sliders still overlap each other at the 96 px row (tk.Scale is taller than the 14 px spacing; same in T010). FX and X are plain tk.Buttons now. Header fonts are still hard-coded (T016 must scale them).
- Tests and screenshots must set `root.geometry(...)` AFTER creating LiveLooperApp (the app sets its own size). Tests that call `tab.set_playhead` themselves must call `app.cancel_timers()` first (the 60 ms tick would send playhead 0 and follow mode would pull the view back).
- Tracks tab timeline length is max(20 s, last clip end + 10 s, playhead + 10 s); you cannot scroll beyond it. Viewport drawing does not use Track.compute_peaks / peaks_cache.
- Clip editing (T015): selection is `Tab.selected_track_id` (view state). Drag in the Tracks tab only starts on the clip (old tabs.TracksTab still drags anywhere). Snap distance `SNAP_PX` = 8 px, readout / guide fonts and line widths are fixed (T016 must scale them). Arrow nudge is bound on the toplevel and skips Entry, Text, Scale, Combobox, Notebook and other arrow-key widgets. Real-PC check still open: Shift+drag and Alt+drag on Windows (Alt may be grabbed by the window menu), and keyboard focus after a click (sandbox has no window manager).
