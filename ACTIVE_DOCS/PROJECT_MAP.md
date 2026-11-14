# Project map

Last updated: 2026-11-12 16:00
Lets a session find code without exploring. Mapped from the file tree, entry points and symbol lists (not every line read).

## Overview
Live Looper Pro 2.0 (rc11: Phase 9 GUI done, Phase 10 Crackle Lab in progress): Python desktop app. `main.py` starts a Tk window (`app.py`, a menu, a persistent top bar and a notebook of tabs from `tabs.py` / `tab_<name>.py`) over an audio engine (`audio_engine.py`) whose
realtime callback mixes tracks and runs DSP (`effects.py`). About 8,500 lines before Phase 9 (about 4,500 of them tests); Phase 9 added timeline_view, tabs, tab_tracks, tab_audio, tab_debug, tab_mixer and 160+ tests; Phase 10 added crackle_core, capture_recorder, crackle_report and the Lab tab (520 tests in total after T029). Target: Windows 10, Python 3.10.
The code was imported flat into `CODE/` (D001); the folder name no longer carries the rc number.

## How to run / test
- Run (Windows): `cd CODE` then `python main.py` or double-click `run_looper.bat`. Install: `pip install -r requirements.txt`.
- Tests (no sound card): `cd CODE` then `python3 -m unittest discover -s tests -t .`. Expect `Ran 520 tests ... OK`; without Tk or a display the window tests are skipped. In the sandbox use `python3.12` (D025).
  Use unittest, not pytest: pytest 9.2 crashed on the user's PC (D004). Sandbox needs `python3.12 -m pip install --break-system-packages numpy scipy soundfile lameenc pillow` (in a fresh container `python3` was already 3.12 and lacked soundfile, lameenc and tkinter) (sounddevice is stubbed in tests/_stubs.py).
- GUI in the sandbox (verified 2026-11-10): `apt-get update -q && apt-get install -y -q python3-tk` (root, once per session), then `xvfb-run -a python3.12 -m unittest discover -s tests -t .` -> 520 OK (T029), 0 skipped. Run `apt-get update` first or the package has no candidate (T017) (python3 is 3.13 without Tk; use python3.12).
  Screenshot of one state: `xvfb-run -a -s "-screen 0 1366x768x24" python3.12 tools/gui_shot.py --tracks 3 --size 1366x768 --out shot.png` (launches the real app under the sounddevice stub); in code `from tools.gui_shot import snap; snap(root, path)`. For all five tabs (tracks, mixer, audio, debug, lab): build the app, `root.geometry(...)` after creating it, add tracks with `t.buffer = np.float32 array`, `app.select_tab(name)`, update a few times, `snap(root, path)`; use a 1920x1080 Xvfb screen for the large size. Running the app or tests creates `CODE/logs/`: delete before packing.
- Speed checks: `python3 tools/dsp_bench.py` (cost per effect), `python tools\soak_test.py --offline|--live --minutes N --block B --fx all|typical|none` (live needs the real PC).

## Directory index
| Path | Purpose | Key files / symbols |
|---|---|---|
| CODE/main.py, version.py | entry point, version number | main(), APP_VERSION = "2.0" |
| CODE/app.py (1089 lines) | GUI shell (menu, top bar, notebook), only calls the engine API | LiveLooperApp: _mount, toggle_record, update_telemetry, create_audio_panel, create_debug_center, _after / cancel_timers, _ensure_maximized, properties view / ruler / track_strips (delegate to the Tracks tab), _on_cleanup_toggle, save_project, load_project |
| CODE/tabs.py (333 lines, T010) | tab contract and default tabs | BaseTab(title, on_show, on_tick), load_tab(name, parent, app) (uses `tab_<name>.Tab` if present), panelize(widget), TracksTab (old), MixerTab (placeholder), AudioTab, DebugTab |
| CODE/tab_tracks.py (535 lines, T011) | the Tracks tab (replaces tabs.TracksTab) | Tab(parent, app): zoom_about, fit, scroll_to_px, scroll_by, viewport_px, content_width_px, max_scroll_px, clip_range_sec, add_track_strip, remove_track_strip, set_playhead, redraw_all; `scroll_px` |
| CODE/tab_lab.py (645 lines, T021, Tk) | the Lab tab: capture, analyze in a thread, show the verdict | Tab(captures_root, state idle / capturing / analyzing, start_capture, stop_capture, analyze, _worker, _show_report, refresh_list, open_target_folder); plain helpers safe_label, make_capture_folder, tone_buffer, list_captures, evidence_lines, counts_line, open_folder, load_photo; TEST_TYPES |
| CODE/tab_audio.py (168 lines, T012), CODE/tab_debug.py (26 lines, T013), CODE/tab_mixer.py (387 lines, T014) | the Audio, Debug and Mixer tabs (each replaces its tabs.py default) | tab_audio.Tab (sections, refresh_status; sets app.load_graph); tab_debug.Tab wraps DebugCenter; tab_mixer: Tab(strips, master_strip, sync_states, _rebuild_tracks), ChannelStrip, MasterStrip, _Meter, _FxRack, level_to_fraction, format_gain, format_pan |
| CODE/timeline_view.py (183 lines, T009, no Tk) | zoom / scroll / row height model | TimelineView(sec_to_px, px_to_sec, zoom_at, fit, visible_range, ticks, height levels, to_dict / from_dict); ruler_ticks, ruler_step, format_time, NICE_STEPS |
| CODE/audio_engine.py (737 lines; T020: `_callback` wraps `_callback_body` and feeds `self.capture`, start_capture / stop_capture; `_callback` sets Track.peak per track, helper _abs_peak) | stream, realtime callback, transport, recording | AudioEngine: open_stream, _callback, start_recording_armed, stop_recording_armed, housekeeping, run_calibration; helpers _fade_out, _track_gains, _tail_samples |
| CODE/stream_config.py, settings_store.py, power_plan.py | stream settings + fallback ladder, settings.json logic, Windows power-plan check | StreamConfig, build_ladder, check_same_hostapi; load_settings, default_device_ids, auto_choice |
| CODE/effects.py (816 lines) | all DSP | ParamSmoother, soft_limit, DCBlocker, DownwardExpander, InputCleanup, EQBand, Equalizer, Delay, Reverb, Compressor, Distortion, EffectsChain, benchmark_costs |
| CODE/track.py, project_io.py | clip model; .llproj zip, offline mixdown, export | Track.start_recording / feed_recording / stop_recording / get_samples; save_project, load_project, render_mix, export_wav, export_mp3 |
| CODE/telemetry.py, debug_log.py, debug_center.py | callback timing + status text, log ring + report, panel [4] | Telemetry.record, format_status; log_rt, debug report builder |
| CODE/latency_core.py, latency_lab.py | chirp + analysis (shared), command-line latency tester | measurement code lives in latency_core |
| CODE/crackle_core.py (841 lines, T018, no Tk, no engine) | crackle analysis: find faults in a recording and rank causes | load_audio, ms_features, features_to_rows, detect_clicks, detect_dropouts, detect_clipping, dc_and_noise_floor, hum_peaks, block_alignment, correlate_with_blocks (blocks_table format in module docstring), analyze(x, sr, block_size, blocks_table, meta, raw), verdict(report); tests/test_phase10_crackle_core.py (synthetic signal helpers sine, silence, speech_like, inject_clicks, make_blocks) |
| CODE/capture_recorder.py (237 lines, T020, no Tk) | raw capture tap: exact input + per-block timing | CaptureRecorder(sample_rate, block_size, channels_in, channels_out, max_seconds, capture_output): feed (audio thread), stop, seconds, full, n_blocks, captured_input, blocks_table, to_files(folder, extra_meta); BLOCK_COLUMNS, STATUS_* flags |
| CODE/crackle_report.py (734 lines, T019, no Tk), tools/analyze_audio.py | one command: capture folder or WAV -> analysis pack | run(input_path, out_dir, compare, offset, max_mb, n_excerpts, block_size, channel, source, effects, monitoring, silent_input, make_png) returns out_dir / zip / report / verdict / files; main(); load_capture, build_events, write_ms_csv, make_pictures, write_zip; matplotlib optional |
| CODE/ui_theme.py, scroll_frame.py (T008; used by app.py and tabs since T010) | palette, named fonts and ttk styles, scale; scrollable frame (230 lines; T029: `_pointer_widget(widget, event)` copes with a str `event.widget`) | PALETTE, font(key), apply_theme(root), set_scale(v), scaled(px), add_scale_listener; ScrollableFrame(.body, scroll_to), bind_wheel(widget, handler(direction, event)) |
| CODE/audio_settings_panel.py (255 lines; devices_frame, calib_frame), fx_dialog.py, waveform_widget.py (863 lines) | panel [1], FX rack dialog, timeline ruler + clips | Tk widgets only; waveform_widget (T015 / T016: snap_offset, drag_offset, nudge_offset, format_offset, SNAP_PX, `_sc`, `_font`, `rescale`): TimelineRuler and WaveformCanvas (old mode and `virtual=True` viewport mode, `_redraw_viewport`, `_drag_*`), TrackHeader(set_height), TrackStrip, row_height(view), visible_peaks() |
| CODE/tests/ (test_phase9_clip_edit.py: `_tracks` helper builds tracks with buffers; test_phase9_ui_scale.py) | 520 tests, no hardware; golden DSP baseline | fake_stream.py (drives _callback), _stubs.py, reference_dsp.py (v1.1 loops), golden/baseline_dsp.npz, test_phase*.py (test_phase9_ui_foundation.py: how to drive Tk, warp pointer, generate wheel events; test_phase9_shell.py: builds LiveLooperApp, geometry after creation, cancel_timers, asserts the exact tab titles; test_phase10_capture.py: fake streams with time_info / status; test_phase10_report.py; test_phase10_lab_tab.py: how a tab test drives capture and a patched `crackle_report.run`, `_feed` helper; test_phase9_timeline_view.py; test_phase9_tracks_tab.py; test_phase9_audio_tab.py, test_phase9_debug_tab.py, test_phase9_mixer_tab.py: how a tab test drives strips and fake telemetry / peaks) |
| CODE/tools/crackle_matrix.py (421 lines; `API_KEYS` line 50 = wasapi-excl, wasapi-shared, mme, directsound, wdmks: no ASIO), CODE/run_crackle_matrix.bat (T022, no Tk) | engine-mode matrix: scenarios x driver / mode / rate / block, summary md + csv | build_matrix, run_one, run_matrix, write_summary, render_md, parse_args, main (engine, report, clock injected) |
| CODE/tests/test_phase10_baseline.py (T023) | software-only baseline: `standard_project(keep_alive)`, `render_standard`, `analyse`; `python -m tests.test_phase10_baseline <dir>` makes the sample packs | see D057 |
| CODE/tools/ | golden.py, dsp_bench.py, profile_callback.py, soak_test.py, gui_shot.py | gui_shot: snap(root, path), launcher with --tracks/--size/--scale/--out |
| CODE/docs/ | Developer Guide and Phase Plan, QA_RESULTS.md (checklist M1-M33), CRACKLE_LAB.md (T023 user guide), CRACKLE_FINDINGS.md (T024: real-PC answer, ranked fixes, method for T025), MANUAL_TEST_GUIDE.md | |
| CODE/README.md, CODE/CHANGELOG.md, CODE/*.bat | product manual, product release notes, Windows launchers | tests/test_phase7.py reads README, CHANGELOG, QA_RESULTS, run_looper.bat |

## Where the output / input capture sits (T024 reads)
- `audio_engine._callback` wraps `_callback_body` and feeds `capture_recorder` after it; the output buffer is captured inside the callback before PortAudio gets it (audio_engine.py about lines 522-533), so a fault after that point shows in `raw.wav` but not in `output.wav`. The app opens `channels_in = 1` (`indata[:, 0]`) even for a stereo input. `main.py` lines 9-23 set up logging and the exception hook; `crackle_report.py` lines 455-466 build the verdict section; late-block warnings in looper.log come from ANALYZE running after a capture (tab_lab.py line ~572 starts the analysis thread).
- T024 evidence: `DELIVERABLES/T024_findings/` (01_REPORT.md, 03_findings_register.csv F-1..F-20, analysis/analyze_evidence.py, analysis/analyze_lab_captures.py, evidence/, lab_captures_2026-11-12/).

## Known software candidate
- `project_io.render_mix` and `audio_engine._callback_body` (about line 592) run a track's effect chain only `if np.any(samples)`: exact-silence blocks cut delay / reverb tails (T023 finding, not fixed).

## Hot files (shared; tasks touching these usually must run one at a time)
- CODE/audio_engine.py: `_callback` is the realtime path; every audio task touches it.
- CODE/effects.py: all DSP; golden tests pin its output.
- CODE/app.py: every UI feature touches it.
- CODE/CHANGELOG.md: tests/test_phase7.py requires an entry per phase; only the phase-check task edits it (D002).
- CODE/tests/fake_stream.py: bit-exact tests run with CLEAN INPUT off through this helper.
- CODE/tests/golden/baseline_dsp.npz: regenerate with tools/golden.py only on purpose, and say why in the session note.

## Conventions
- Adding a tab (D052): name in `tabs.TAB_NAMES`, placeholder in `tabs._DEFAULTS`, title list in `tests/test_phase9_shell.py::test_notebook_tabs_in_order`, "Ctrl+1..N" text in app.py (lines 7 and 17). Background work in a tab: daemon thread that touches no widget, result polled from a tab timer (D054).
- Audio callback: no lock, no logging (use `log_rt`), no big allocations; reads the immutable `_tracks_view` tuple. UI-side parameter changes must glide (ParamSmoother) or be applied by flag at the next block.
- Engine sample rate is chosen before any track exists. Settings store device NAMES, not ids.
- New code must stay Python 3.10 compatible. Tests live in `CODE/tests/test_<topic>.py`, no hardware, mocks via `_stubs.py`.
- Runtime files (`settings.json`, `logs/`, `captures/`) are created next to main.py; never put them in the zip.
- Version label (rcN) exists only in CODE/CHANGELOG.md; `version.py` says 2.0.

## Not mapped yet
- The gui_shot launcher builds the main window under Xvfb and adds tracks with `app.add_empty_track()`; T010 added tests that build it (`tests/test_phase9_shell.py`).
- UI scale (T016): `app.change_ui_scale`, `ui_theme.set_scale` + listeners; every widget with fixed pixel sizes needs a scale listener. Selection is `Tab.selected_track_id` (view state). Timers inside tabs must be cancelled from a `<Destroy>` binding (compare `str(event.widget)`).
- Mixer meters need `engine.is_active` and read `getattr(track, "peak", 0.0)` (D035). Tk widgets must not use an attribute named `master` (D037).
- Not read in depth: fx_dialog.py, latency_lab.py, debug_center.py (symbols only), and the Tracks tab's drag code. Open them only if a card needs them and log it under "Reads added".

## Process tools and research track (not product code)
- `tools/validate.py` (checks), `tools/pack.py` (zip), `tools/research.py` (research CLI: status, new-study, new-exp, add, set, ingest, import, fold), `tools/rlib.py` (shared parsing and research rules), `tools/test_research_tools.py` (self-test: `python3 tools/test_research_tools.py`).
- `RESEARCH/`: `PROTOCOL.md` (rules, read in research modes only), `templates/`, `lib/rpack.py` (runs on the owner's PC; builds result packs), `studies/S###_<slug>/`, `notes/` (unfolded research notes = Research lag). Research modes never edit `CODE/`.
