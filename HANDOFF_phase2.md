# HANDOFF after Phase 2 (Live Looper Pro v2.0 plan)

Status: DONE in code and tests. Phase 1 PC check (MOUNT -> exclusive OK) is still the user's to confirm.
Files changed: audio_engine.py (~470 lines), track.py (~235 lines), app.py (+1 line: engine.housekeeping() in tick_playhead), CHANGELOG.md
New files: tests/test_phase2.py (11 tests), HANDOFF_phase2.md
Tests: 62 run, 62 passed, 0 skipped (needs `pip install soundfile`). Command: python -m unittest discover -s tests -t . -v

GUI checks the user must do on the PC:
 1. python -m unittest discover -s tests -t . -v   -> expect OK
 2. python main.py, MOUNT, add a track, ARM, RECORD, speak 10 s, STOP: waveform appears, no click at stop.
 3. While playing, add/remove tracks, press ARM, save the project: no clicks or dropouts.
 4. Turn on delay on a track, play a short clip: the echo tail now fades out instead of being cut at the clip end.
 5. Record offset has no GUI field yet (Phase 4). To test by hand in the console you can set engine.record_latency_samples = 400.

Known issues / notes:
- Effects are still the slow per-sample Python version (Phase 3). Tails run the chain on silent blocks, so CPU can rise a little while a tail rings (until Phase 3 vectorizes).
- Effect parameter changes from the UI are not yet applied via "pending params" (Phase 3).
- The track recording buffer is a 5 min float32 block (~57 MB) per armed track at RECORD start. Memory is only touched as it is written.
- At STOP the last in-flight block (1.3 ms at block 64) can be lost if the callback is mid-write; invisible in practice.
- Record offset only applies when RECORD starts, not to takes already recorded.

Decisions made:
- engine.lock now only serialises UI-side changes; the callback never takes it.
- engine.tracks is a read-only list copy (property); use add_track/remove_track or assign a whole list.
- Compensation: offset = playhead - latency; if negative, the head of the take is trimmed and offset = 0.

Next phase (Phase 3: DSP vectorization) needs: effects.py, tests/test_effects.py, tests/test_golden.py, tests/golden/baseline_dsp.npz, latency_lab.py (for dsp-bench), this handoff.
Tokens used: about 30k
