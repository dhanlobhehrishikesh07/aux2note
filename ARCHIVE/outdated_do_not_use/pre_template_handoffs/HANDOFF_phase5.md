# HANDOFF after Phase 5 (Live Looper Pro v2.0 plan)

Status: Phase 5 DONE in code and tests. Optional "Latency Test tab" (per-block-size table) NOT done. Phase 6 not started.
New: latency_core.py, tests/test_phase5.py, HANDOFF_phase5.md
Changed: audio_engine.py, telemetry.py, settings_store.py, audio_settings_panel.py, app.py, latency_lab.py (imports latency_core), tests/test_phase4a.py (label), CHANGELOG.md
Tests: 121 total, 117 passed + 4 skipped (real-Tk smoke tests, run on the PC). Command: python -m unittest discover -s tests -t . -v

GUI checks on the PC:
 1. Unit tests -> OK (121 tests, 0 skipped).
 2. python main.py, MOUNT: status line shows grey "RTT ... (reported, not measured)". CALIBRATE LATENCY button is enabled only when mounted.
 3. Cable green -> blue, press CALIBRATE LATENCY, OK. About 6 s of chirps, then a card: RTT, jitter, level, status.
 4. Expect RTT within ~1 ms of `python latency_lab.py check --api WASAPI` at the same block (exclusive 64 ~ 15 ms in earlier tests).
 5. After OK: label shows "calibrated: x ms for WASAPI EXCL 48000/64", Record offset box = RTT, status shows blue "(measured)".
 6. Pull the cable -> status NO SIGNAL, nothing saved. Raise Windows volume to max -> CLIPPING advice. Very low volume -> TOO QUIET.
 7. Restart the app, MOUNT same mode: log "[CALIB] Using saved calibration". Mount a different block: log says calibration is for another mode, status grey again.
 8. Record a clap/click on track 1, overdub another on track 2 at the same beat: waveforms should line up.
 9. python latency_lab.py selftest still passes.

Notes / decisions:
- Calibration plays chirps through the callback INSTEAD of the looper mix (looper silent for ~6 s); transport state is restored after.
- A calibration is valid only for the exact mode key (e.g. "WASAPI EXCL 48000/64"); other modes show "not measured".
- Only status OK is stored. Record offset still wins at RECORD time (you can edit it by hand after calibrating).
- Output level 0.35 (same as CLI default). Clipping check: captured peak >= 0.98.
- Calibration keys on mode, not on device names; changing devices with the same mode keeps the old value, so recalibrate after changing cables or devices.

Next phase (6: debug center and logging) needs: app.py (log parts), telemetry.py, audio_engine.py, stream_config.py, settings_store.py, latency_core.py, this handoff.
