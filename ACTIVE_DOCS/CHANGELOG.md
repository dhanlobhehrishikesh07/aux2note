# Changelog

Last updated: 2026-11-11 17:00
Written only in DOC mode, as consolidated prose per phase. Corrections are added as `Correction:` lines; originals stay visible.
Product-side release notes (more detail, per rc) live in `CODE/CHANGELOG.md`.

## Baseline import (before the template existed): v1.1 to v2.0-rc10
Imported on 2026-11-09 from `CODE/CHANGELOG.md` and the old HANDOFF files (now in `ARCHIVE/`). Verified this day only by running the test suite
in the sandbox: 198 tests OK, 5 skipped (Tk). Everything that needs the real PC (sound card, GUI) is NOT verified by this import; see STATE "Known issues".

- **v1.1 (production pass):** recording no longer loses a take when arming another track; master FX rack now really runs all five stages (it was EQ only);
  export and live mix agree. Base of the v2.0 work.
- **Phase 0:** `tests/` with 38 tests, `fake_stream.py` (drives the callback without a sound card), golden DSP baseline from the v1.1 effects.
- **Phase 1:** `stream_config.py` and the open-stream fallback ladder (exclusive at chosen rate, exclusive at other rate, shared 48000, clear error). WASAPI exclusive,
  mono in / stereo out, `latency="low"`; both devices must be WASAPI. 51 tests.
- **Phase 2:** audio callback takes no lock (immutable track tuple `_tracks_view`), pre-allocated recording buffer grown off the audio thread by `housekeeping()`,
  `record_latency_samples` shifts new takes earlier, effect tails keep ringing after a clip ends. 62 tests.
- **Phase 3:** Delay, Reverb and Compressor vectorized (per-sample loops removed); output matches v1.1 (reverb about -145 dBFS, compressor and delay exact on golden tests).
  Reverb room-size no longer wipes the tail. Whole chain about 87 % -> about 10 % of block time at block 64 (sandbox). 73 tests.
- **Phase 4a/4b:** `telemetry.py` (callback timing, xruns, overruns), status line, LOAD graph; audio settings panel [1], `settings.json`, project `audio` section, record offset field, AUTO button. 107 tests.
- **Phase 5:** `latency_core.py` shared by app and CLI; CALIBRATE LATENCY button with result card; measured RTT fills Record offset. 121 tests.
- **Phase 6:** `debug_log.py` and Debug Center (Log, Engine, Devices, Tracks), COPY DEBUG REPORT, F12 test signal, global exception hook. About 137 tests.
- **Phase 7 and rc2-rc5:** version 2.0 everywhere, `run_looper.bat`, soak tool, QA document. First live soak FAILED on the real PC; profiler showed a live-only cause;
  speed experiments (switch interval, priority, 1 ms timer) did not help; root cause was the Windows **Balanced** power plan. With High performance: block 256 all effects 0 late blocks (twice),
  block 128 typical effects 0 late blocks, block 128 all effects 6-7 late blocks in 225,000, block 64 all effects 9 in 450,018. Round trip 9.60 ms (128), 12.29 ms (256).
  Default block became 128; `power_plan.py` warns but never changes the plan. Reverb and compressor trimmed further. 156 tests.
- **rc6-rc9 (found by the manual checklist on the real PC):** AUTO picked a webcam microphone (fixed via per-host-API default flags); track rows hidden on small screens (min timeline height);
  ruler ignored ZOOM; EXPORT MIX button stuck on "RENDERING..." (ttk state test). 161 tests at rc6.
- **Phase 8 (rc10):** crackle at note ends and a buzz after STOP traced to six causes and fixed: transport gate and ~8 ms fade on STOP/PLAY, CLEAN INPUT (20 Hz DC blocker +
  downward expander at -55 dBFS), ADAA distortion with small-signal gain capped at 6x, soft-knee master limiter (knee 0.8) replacing tanh, parameter smoothing (about 8-10 ms),
  tail fade + full state reset + periodic denormal sweep. 198 tests. Not done: EQ gain and delay feedback smoothing, crossfade at loop wrap and record punch, noise-gate threshold UI.
  Real-PC checks of phase 8 not yet done (now rows M14-M18 in T004).

## Phase 9 (done, T008-T017): tabbed full-screen GUI
- **T008 (GUI foundation, done 2026-11-10):** three new files, no change to the running app yet. `ui_theme.py` holds the colour palette (same look as before), five named
  scalable fonts, every ttk style the app uses (buttons, combobox, slider, slim scrollbars, treeview, notebook with large tabs) and `set_scale` (0.8-2.0) with listeners.
  `scroll_frame.py` gives `ScrollableFrame` (scrollbars only when needed, mouse wheel and Shift+wheel for the frame under the pointer) and `bind_wheel` for later Ctrl+wheel zoom.
  `tools/gui_shot.py` takes screenshots of the window, also a launcher for the real app with N tracks. 14 new tests; whole suite 212 OK under Xvfb. Tests found and fixed four defects
  before delivery (stale root after destroy, named fonts being garbage collected, wheel bindings skipped on a second root, scrollbars not hiding after content shrank). Real-PC look not checked.
- Planning sessions (2026-11-09 and 2026-11-10) added no code: they planned Phases 9-12 (T008-T027) and saved a baseline screenshot of the cramped 1366x768 window.
- **T009 (timeline view model, done 2026-11-10):** `timeline_view.py` (no Tk): `TimelineView` with zoom 4 px/s upward (old limit 10), `zoom_at` that keeps the time under the pointer
  within 1 px (checked over 96 combinations), `fit()` (leaves 5 % free on the right), five row heights (48/72/96/140/200), listeners, save/restore with bad-data tolerance,
  and `ticks()` that returns only the visible range so labels stay at least 60 px apart and unique at every zoom. 18 tests; suite 230 OK. One wrong test expectation was corrected (the code was right).
- **T010 (app shell, done 2026-11-10):** `tabs.py` defines the tab contract (`BaseTab`, `load_tab(name, parent, app)` uses `tab_<name>.Tab` when that module exists, otherwise a default) and holds default
  Tracks, Mixer (placeholder), Audio and Debug tabs. `app.py` lost the stacked panels: it now has a File/View menu (Ctrl+N/O/S), a persistent two-row top bar (transport, time, LOOP,
  master volume, MASTER FX, + TRACK, IMPORT, EXPORT MIX; engine chip, status, RTT, meters), a notebook with four tabs (Ctrl+1..4), maximized start with a screen-size fallback, F11 full screen, and F12 that
  opens the Debug tab first. All four tabs are built at start. 19 tests build the whole window under Xvfb; suite 249 OK. At 1366x768 three track rows are now fully visible (the baseline showed a sliver).
  The same session also filled the cards T011-T014 because validate.py refuses stubs in the lowest unfinished wave. Not verified on the real PC: maximize, real F11.
- **T011 (Tracks tab, done 2026-11-10):** `tab_tracks.py` replaces the default Tracks tab. Toolbar (+ TRACK, ZOOM -/+, FIT, ROWS -/+, Follow playhead), Ctrl+wheel zoom about the pointer, Shift+wheel sideways,
  ruler click/drag sets the playhead, playhead line on every waveform. Horizontal scrolling is virtual: canvases are window wide and draw only the visible part, so cost no longer depends on zoom or clip length
  (the old 3000 px width and Tk's ~32000 px limit are gone). `waveform_widget.py` got a viewport mode for the ruler and waveform canvases (old mode kept for the default tab), `TrackHeader.set_height`
  (small rows hide LOOP/FX/X, then VOL/PAN), plain-button FX/X, and `TrackStrip` now removes its view listener on destroy (it leaked before). 31 tests; suite 280 OK, 9 runs in a row after one early flaky run
  (a 60 ms app tick fought the test's playhead). Not verified on the real PC: Ctrl/Shift+wheel deltas, maximize, live recording redraw. Open cosmetic issue: VOL and PAN sliders still overlap at 96 px rows.
- **Docs folded through T011 on 2026-11-10 16:30.** Phase 9 still open: T012-T017 remain (Audio, Debug, Mixer tabs, clip aids, UI scale, phase check); no audit yet because the phase is not finished.
- **T012 (Audio tab, done 2026-11-10):** `tab_audio.py` replaces the default Audio tab. Left: Devices (driver, mode, rate, block, input/output, MOUNT) and Calibration (CALIBRATE LATENCY, record offset);
  right: Monitoring and Input (the three loopback / CLEAN INPUT switches with a one-line hint each) and a large Live Status (mode, round trip, CPU, dropouts, IN / OUT meters, load graph; "not mounted" when the engine is off).
  `audio_settings_panel.py` was split into `devices_frame` and `calib_frame` with the same public names; panel buttons use the app theme. 10 tests; suite 290 OK. Meter and load-graph canvases keep fixed pixel sizes (T016 rescales).
- **T013 (Debug tab, done 2026-11-10):** `tab_debug.py` plus a reworked `debug_center.py` fill the whole tab. Log: level chips, search with match count, PAUSE SCROLL, CLEAR (view only; file and report keep every line).
  Engine: value cards above the table. Devices and Tracks: sortable columns. Load: callback time per block (last 100 blocks) with the 100 percent line. Report: preview of the COPY DEBUG REPORT text, built on demand.
  Sub-tab order Log, Engine, Devices, Tracks, Load, Report is relied on by `refresh()` and tests. 10 tests; suite 300 OK.
- **T014 (Mixer tab, done 2026-11-10):** `tab_mixer.py` replaces the placeholder. One channel strip per track (name, ARM / M / S, PAN, fader 0..2 with a level meter and dB readout, five FX on/off buttons, FX... opens the rack) and a master strip
  (fader kept equal to the top-bar slider, L/R meters, FX buttons for both master chains, MASTER FX...). Changes appear in the Tracks tab and back; strips scroll sideways with many tracks.
  `audio_engine.py` now sets `Track.peak` for every track in each block (post-fader, no allocation, no lock). 21 tests; suite 321 OK, golden DSP bit-identical. One older test (`test_phase9_shell` load_tab fallback) had to change
  because it assumed no `tab_mixer.py` exists. Not verified on the real PC: meters with real audio.
- **Docs folded through T014 on 2026-11-10 18:30.** Phase 9 still open: T015 clip editing aids, T016 UI scale, T017 phase check; no audit yet because the phase is not finished.
- **T015 (clip editing aids, done 2026-11-11):** `waveform_widget.py` has Tk-free helpers (`snap_offset_info`, `snap_offset`, `drag_offset`, `nudge_offset`, `format_offset`) and `WaveformCanvas` got clip selection (white outline, press on empty space clears it),
  snapping while dragging to the playhead, time 0 and the start / end of other clips (8 px, `SNAP_PX`; yellow dashed guide; Shift or Alt turns it off), Shift+drag at one tenth speed, a yellow start-time readout, and double-click (clip name renames the track, clip body opens FX).
  `tab_tracks.py` keeps the selection (`selected_track_id`) and nudges the selected clip with Left / Right (10 ms, Shift 100 ms; ignored while typing or on other arrow-key widgets). Dragging in the Tracks tab now has to start on the clip (the old tab still drags anywhere).
  29 tests; suite 350 OK, golden untouched.
- **T016 (UI scale, done 2026-11-11):** one UI scale from 80 to 200 percent (Ctrl+plus / Ctrl+minus in 10 percent steps, Ctrl+0 resets, View menu entries), saved as `ui_scale` in settings.json and restored before the tabs are built. Fonts, track rows, header column, ruler, snap distance,
  Mixer strips (rebuilt on change, so meters reset), meters, load graphs and Debug columns all follow it. From 130 percent the top bar moves MASTER FX / + TRACK / IMPORT / EXPORT to a second line and the Tracks toolbar hides the Ctrl+wheel hint.
  23 tests; suite 373 OK. Known limits: 200 percent is wider than a 1366 px screen in row 1 (175 percent fits); the old `tabs.TracksTab` fallback is not scaled.
- **T017 (GUI phase check, done 2026-11-11):** the README window tour and shortcut table, the product CHANGELOG rc11 entry and QA rows M19-M28 were written in a first session (no Tk then). The finishing session installed `python3-tk` (after `apt-get update`),
  ran the whole suite under Xvfb (373 OK) and took 8 screenshots (four tabs at 1366x768 and 1920x1080) in `DELIVERABLES/T017_gui_check/`. Seen in them: MASTER FX text is clipped at 1366 px (cosmetic).
  Correction: two earlier notes said installs were blocked; the apt index was only stale.
- **Phase 9 summary (rc11, 2026-11-11):** the cramped single window became a persistent top bar plus four full-window tabs (Tracks, Mixer, Audio, Debug) with a theme and scroll toolkit, virtual-scrolling timeline with zoom, clip selection / snap / nudge, a Mixer with live meters, and a global UI scale.
  Code is verified in the sandbox only (373 tests, Xvfb screenshots). Real-PC checks (maximize, F11, wheel deltas, live recording redraw, meters with real audio, Ctrl+plus on Windows, Shift/Alt+drag) remain open as QA rows M19-M28.
- **Docs folded through T017 on 2026-11-11 15:45.**
- **Phase 9 audit (2026-11-11):** every claim T008-T017 was checked against the code (limits, key bindings, symbols, Track.peak in the callback, listener cleanup, scale code, QA rows, README tour, rc11 entry, screenshots) and the 373-test run. All held.
  Correction: T011 / T016 / T014 text implies a clean 1366x768 layout, but the screenshots still show MASTER FX text clipped at 100 percent and VOL / PAN sliders overlapping at 96 px rows; `Track.peak` is not defined in `Track.__init__` (D035 left this open). Fix task: T028.
  Correction: PROJECT_MAP line counts are stale (app.py 1052 not 976, tab_tracks 535, waveform_widget 859, tab_mixer 387, tab_audio 168). Left for the next DOC session.

## Phase 10 (in progress): Crackle Lab, evidence first
- **T018 (crackle_core, done 2026-11-11):** `CODE/crackle_core.py` (pure NumPy / SciPy, no Tk, no sound card, no engine import) analyses a recording and says what the faults point to.
  Detectors: clicks (per-frame autoregressive prediction residual against a robust local sigma, 14 sigma threshold, onsets of sounds rejected), dropouts (zero runs and repeated-sample runs inside a signal),
  clipping (runs held at full scale with lengths), DC offset and noise floor in dBFS, 50 / 60 Hz hum with harmonics, and one row of features per millisecond (`ms_features`).
  `block_alignment` tests whether events sit at one offset inside the audio block (Rayleigh test); `correlate_with_blocks` tests whether they sit in or next to late blocks, PortAudio status-flag blocks or ADC-time gaps (binomial test).
  `analyze()` bundles all of it into one report and `verdict()` ranks hypotheses (software_scheduling, hardware_or_driver_input, software_dsp, gain_staging, electrical, clean) with confidence, evidence lines and a next test.
  53 new tests on synthetic signals with injected faults (stated thresholds: recall of at least 95 percent and at most 1 false click per minute on sine plus noise; 100 percent recall and 0 false seen); whole suite 426 OK under Xvfb.
  Limits: tuned on synthetic signals only (real speech glottal pulses, 16-bit quantisation and real hardware clicks untested, K may need retuning in T024); the code judges numbers, not sound.
  Two bugs found by the tests and fixed before delivery: a wrong Rayleigh p-value formula (missed perfectly aligned clicks) and a misleading noise-floor note for a steady tone.
  Format fixed for later tasks: blocks table columns `start`, `frames`, `cb_ms` or `late`, `status` (PortAudio bit flags), `adc_time`.
- **Docs folded through T018 on 2026-11-11 17:00.**
- **T020 (raw capture tap, done 2026-11-11):** `CODE/capture_recorder.py` (`CaptureRecorder`) and a hook in `audio_engine.py` record the exact sound card input (before CLEAN INPUT and effects) plus one timing row per audio block.
  `engine.start_capture(max_seconds, capture_output)` allocates every buffer off the audio thread; `engine.stop_capture()` detaches the recorder; `recorder.to_files(folder, extra_meta)` writes raw.wav (float32), blocks.csv.gz, meta.json (and output.wav when the output is captured).
  `_callback` is now a thin wrapper around the unchanged `_callback_body` that feeds the recorder after the body, so with no capture running the audio path is identical. Block columns: index, start, frames, cb_ms, status (PortAudio bit flags), adc_time, ADC time error, plus current / DAC times.
  17 new tests (fake streams only); suite 443 OK. Limits: real PortAudio `time_info` and status flags have never been read on a real card (fields use getattr and fall back to nan / 0); `cb_ms` covers the whole body so it is a little above Telemetry's figure.
- **T019 (analyze_audio tool, done 2026-11-11):** `python3 tools/analyze_audio.py <capture folder or WAV>` (`CODE/crackle_report.py`, `CODE/tools/analyze_audio.py`) turns a capture into an analysis pack: report.md (verdict, evidence, next test, numbers), report.json, events.csv, ms.csv.gz (one row per millisecond), report.png, event_01..10.png,
  24-bit excerpts around the worst events and `analysis_pack.zip` (default at most 20 MB; the tool thins ms rows to every 2nd / 5th / 10th, then drops excerpts, to fit). `--compare RAW PROCESSED [--offset N]` tells DSP-made clicks from input clicks.
  Output is byte-identical on reruns (no times, paths or random values). Analysed channel is 0. matplotlib is optional (requirements-dev.txt). 20 new tests; suite 463 OK. Limits: numbers come from crackle_core thresholds tuned on synthetic signals; the tool calls the private `crackle_core._normalize_blocks`;
  at 44.1 kHz a ms row is 44 samples so row counts drift on long files; compare mode needs time-aligned files; not yet run on a real capture (T024).
- **T021 (Lab tab, done 2026-11-11):** `CODE/tab_lab.py` is the fifth tab, "Lab" (Ctrl+5; `tabs.TAB_NAMES` and a `LabTab` placeholder in `tabs.py`). CAPTURE: test type (silent input, test tone with a cable, live source, playback only), duration 5-120 s, label, START CAPTURE / STOP, progress bar,
  a hint until the engine is mounted. The capture folder is `captures/<YYYYMMDD_HHMMSS>_<label>/` next to main.py with meta keys that crackle_report reads (source, effects_off, monitoring_off, silent_input) and the test type. Monitoring is switched off during a capture and restored; the two tone types play a looping 1 kHz `Track("LAB TONE")` through the engine and remove it on STOP.
  ANALYZE runs `crackle_report.run` in a background thread into `<capture>/analysis/` (indeterminate progress bar) and shows verdict, counts, evidence lines, next test and report.png in the tab; selecting an already analyzed row shows its stored report. OPEN FOLDER opens the analysis (or capture) folder. A table lists earlier captures.
  21 new tests; suite 484 OK under Xvfb; one existing test (`test_phase9_shell` tab titles) had to change. Limits: only fake streams and a fake cable so far, no real card; the tone track shows as a Mixer strip during a capture; report.png needs matplotlib and sits below the fold at 1366x768.
- **Docs folded through T021 on 2026-11-11 16:40.** Phase 10 still open: T028 (GUI polish) and T022 (matrix tool) are ready, then T023 check, T024 findings; no audit yet because the phase is not finished.
- **T028 (GUI polish, done 2026-11-11):** the Phase 9 audit gaps are closed. MASTER FX is fully visible at 1366x768 (master slider 60 px; the top bar now wraps its second group by measured widget widths, including padding, when the scale is 1.3 or more or the line would not fit). VOL / PAN sliders in a track header no longer overlap (thin, scaled sliders; 5-character readouts so "1.00x" shows in full) and `Track.peak` exists from creation. 8 new tests (fail-before 6 of 8, pass-after 8 of 8); suite 492 OK. Limit: thinner sliders and wider fonts not checked on real Windows; at 1366 px about 15 px are spare on line 1, so a wider font wraps the buttons (nothing is clipped).
- **T022 (engine-mode matrix, done 2026-11-11):** `python tools/crackle_matrix.py` / `run_crackle_matrix.bat` runs five scenarios (S1 silence, S2 muted line-in, S3 tone loopback, S4 live source, S5 tone with input unplugged) in every WASAPI exclusive / shared, MME, DirectSound and WDM-KS configuration, analyses each raw capture with `crackle_report.run` and writes `matrix_summary.md` (one page, lowest clicks per minute first) and `matrix_summary.csv`. Runs are ordered scenario first so cables change at most 5 times. Statuses: ok, open_failed, fell_back (the fallback ladder opened a different mode, no capture), run_failed. Options `--dry-run`, `--quick` (about 8 min instead of about 28), `--yes`. 24 new tests with injected engine, report function and clock; suite 516 OK. Limit: never run on a real card, so which drivers open and the real run time are unknown.
- **T023 (Crackle Lab check, done 2026-11-11):** `CODE/docs/CRACKLE_LAB.md` is the plain-English guide (Lab tab test types, matrix, what to attach to a Claude chat, how to read a verdict, "nothing has run on a real card yet"); CODE/README gets section 10; QA_RESULTS gets rows M29-M33. New `tests/test_phase10_baseline.py` (3 tests) renders a standard project (3 tracks, every effect on, master FX on) offline and analyses it: 0 clicks, 0 dropouts, 0 clipped runs while the effect chains keep running, and 12 injected block-start clicks are found. Suite 519 OK. **Finding:** `render_mix` and the live callback run a track's effect chain only when the block has a non-zero sample, so a clip that ends in exact digital silence has its delay / reverb tail cut, and an effect on the master bus repeats the cut as clicks (7 per channel, 350 ms apart, in the 3 s after the clip end; a 1e-9 floor removes them). Not fixed; T024 checks real captures. Also: default distortion output is normalised to full scale, so stacked default distortion clips (reported as gain_staging, correct). Sample packs for two synthetic faults are in DELIVERABLES/T023_crackle_lab_check/.
- **Docs folded through T023 on 2026-11-11 12:30.** Phase 10 still open: T024 (findings from the user's real captures) needs the user to run the Lab tab or the matrix on the real PC.
