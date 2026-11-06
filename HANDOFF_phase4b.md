# HANDOFF after Phase 4b (Live Looper Pro v2.0 plan)

Status: 4b DONE in code and tests. Phase 4 is complete. Phase 5 (in-app latency calibration) NOT started.
Files changed: app.py (hardware panel replaced by AudioSettingsPanel, settings load/save, remount prompt, record offset, project audio handling), project_io.py (`audio` section), CHANGELOG.md
New files: settings_store.py (pure logic + settings.json), audio_settings_panel.py (Tk widgets), tests/test_phase4b.py (21 tests), HANDOFF_phase4b.md
Tests: 107 total; here 103 passed + 4 skipped (the real-Tk smoke tests need tkinter; they run on the PC). Needs `pip install soundfile`. Command: python -m unittest discover -s tests -t . -v
The panel logic was also checked with a fake Tk in the sandbox (4/4 smoke tests pass), not with a real window.

GUI checks the user must do on the PC:
 1. python -m unittest discover -s tests -t . -v  -> expect OK (107 tests, 0 skipped)
 2. python main.py: panel [1] shows Driver, Exclusive/Shared, rate, block, input/output, Record offset, AUTO, MOUNT.
 3. Press AUTO (recommended) -> Driver "Windows WASAPI", Exclusive, 48000, 64, Realtek devices; log "AUTO: ...". Press MOUNT -> status line starts with "WASAPI EXCL 48000/64".
 4. While mounted change block to 128 -> a question appears. Yes = remounts at 128. No = box goes back to 64.
 5. Choose driver MME -> device lists change, Exclusive radio greyed out, mode Shared.
 6. Type 8 in Record offset, arm a track, press RECORD -> log "[LOOPER] Record offset compensated by 8.0 ms". Type "abc" -> WARN and reset to 0.
 7. Close and reopen the app: settings.json (next to main.py) restores driver, mode, rate, block, offset, devices.
 8. Record a track: the sample-rate box greys out. NEW PROJECT: it unlocks.
 9. Save a project, open the .llproj zip's project.json: it has an "audio" section. Load an old project (v1.1 file): loads without errors.
 (Phase 1/2/3/4a PC checks from earlier handoffs are still open if you have not done them.)

Known issues / notes:
- If the ladder falls back (e.g. exclusive -> shared) the panel still shows what you chose; the real mode is in the status line and log.
- Panel "Driver" lists every host API found; ASIO appears only if present.
- Record offset is typed by hand until Phase 5 fills it from calibration. It is applied when RECORD is pressed.
- settings.json is saved next to main.py; if that folder is read-only, saving silently fails (the app still works).

Decisions made:
- Pure decisions live in settings_store.py (testable without Tk); the panel only wires widgets.
- Devices are saved by NAME, not id.
- Rate is locked while tracks exist (plan rule: rate is fixed per project).
- Old project files: rate from file, block size left at the user's current choice.

Next phase (5: in-app latency calibration) needs: latency_lab.py, audio_engine.py, audio_settings_panel.py, settings_store.py, app.py (selected parts), tests/fake_stream.py, this handoff.
Tokens used: about 40k
