# HANDOFF after Phase 6 (Live Looper Pro v2.0 plan)

Status: Phase 6 DONE in code and tests (6a + 6b together). Not done: nothing from the plan. Phase 7 not started.
New: debug_log.py, debug_center.py, tests/test_phase6.py, HANDOFF_phase6.md
Changed: audio_engine.py (test signal, rt counter), app.py (Debug Center, dlog, exception hooks, F12), CHANGELOG.md
Tests: 16 new. Command: python -m unittest discover -s tests -t . -v  (sandbox had no Tk/soundfile: Tk smoke test skipped, one phase-2 save test needs real soundfile; both run on the PC)

GUI checks on the PC:
 1. Run the unit tests: all OK, 0 skipped.
 2. python main.py: panel [4] shows tabs Log / Engine / Devices / Tracks. Devices tab lists the inventory.
 3. Log tab: Level = WARN hides normal lines; type text in Search to filter.
 4. Engine tab updates every 0.5 s after MOUNT (state, RTT, CPU, xruns). Tracks tab shows effects on and Est. CPU %.
 5. Press COPY DEBUG REPORT, paste in Notepad: sections VERSIONS, SETTINGS, ENGINE, TELEMETRY, CALIBRATION, DEVICES, LAST 100 LOG LINES. File also in logs\report_*.txt.
 6. Force an error (MOUNT with a wrong device): clear ERROR/CRIT line in the log, then copy the report.
 7. MOUNT, press F12, START with Sine: you hear a quiet tone from the Speakers, meters move. STOP or UNMOUNT ends it. Keep Windows volume low first.
 8. Rescan while mounted: log says unmount first.

Notes / decisions:
- Test signal plays INSTEAD of the looper mix (like calibration), level fixed 0.1 (max 0.5).
- Log file rotates at 500 KB, 3 backups. If logs\ cannot be written, the app still runs (ring buffer only).
- Est. CPU % per track = sum of per-effect costs from a quick benchmark run the first time the Tracks tab is opened.

Next phase (7: final QA, packaging, docs) needs: whole project zip (summaries only), this handoff, README.md, CHANGELOG.md, latency_lab.py.
