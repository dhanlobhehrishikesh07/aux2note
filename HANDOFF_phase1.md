# HANDOFF after Phase 1 (Live Looper Pro v2.0 plan)

Status: DONE in code and tests; ONE ITEM TO VERIFY ON THE PC (see below).
Files changed: audio_engine.py (open_stream rewritten, +mode_name/active_config), app.py (block 64, WASAPI preselect, status text), CHANGELOG.md
New files: stream_config.py, tests/test_stream_ladder.py, HANDOFF_phase1.md
Tests: 51 run, 47 passed, 4 skipped (sandbox only). Command: python -m unittest discover -s tests -t . -v

GUI checks the user must do on the PC:
 1. python -m unittest discover -s tests -t . -v   -> expect OK
 2. python main.py, press MOUNT -> log shows "[AUDIO] Trying exclusive 48000/64 ... OK" and status bar shows "WASAPI EXCLUSIVE 48000 Hz / 64".
 3. Sound comes out of the Speakers; enable input monitor and speak: delay should be very small.
 4. Start another sound app (e.g. YouTube) while mounted: expect it to be blocked/quiet (exclusive). UNMOUNT frees it.
 5. If MOUNT falls back to shared or fails, send the [AUDIO] log lines.

Known issues / to verify:
- latency_lab.py was NOT uploaded, so the stream arguments in AudioEngine._build_stream_kwargs were NOT copied from run_one.
  They are the standard sounddevice ones (WasapiSettings(exclusive=True) on both sides, latency="low", float32, channels (1,2)).
  If step 2 fails on the PC, upload latency_lab.py run_one and compare with _build_stream_kwargs.
- Status bar latency is still the reported value (labelled "reported"); measured RTT arrives in Phase 5.
- Block size/rate are not yet user-selectable (Phase 4).

Decisions made:
- Engine rate fixed once tracks exist; ladder skips the other-rate step then.
- Shared fallback keeps original shared-mode arguments (no latency arg).

Next phase (Phase 2: callback safety + record compensation) needs: audio_engine.py, track.py, tests/fake_stream.py, this handoff.
