# HANDOFF after Phase 3 (Live Looper Pro v2.0 plan)

Status: DONE in code and tests. Phase 1 PC check (MOUNT -> exclusive OK) and the Phase 2 GUI checks are still the user's to confirm.
Files changed: effects.py (Delay, Reverb, Compressor vectorized, benchmark_costs added), fx_dialog.py (CPU cost labels), CHANGELOG.md
New files: tools/dsp_bench.py, tests/test_phase3.py (11 tests), tests/reference_dsp.py (old v1.1 loops for tests), HANDOFF_phase3.md
Tests: 73 run, 73 passed (needs `pip install soundfile`). Command: python -m unittest discover -s tests -t . -v
Golden: delay 0, reverb 6e-8, compressor 0, all_fx 3e-8 max error. tests/golden/baseline_dsp.npz is unchanged (old v1.1 output).

Benchmark (sandbox CPU), python tools/dsp_bench.py, block 64 @ 48000 = 1.333 ms:
EQ 2.5%, Compressor 2.7%, Distortion 0.4%, Delay 0.4%, Reverb 2.4%, ALL chain 9.6%. Block 32: ALL 18.2%. Target (<20% at block 64) met.

GUI checks the user must do on the PC:
 1. python -m unittest discover -s tests -t . -v   -> expect OK
 2. python tools/dsp_bench.py   -> chain under 20% (your PC may differ from the sandbox)
 3. python main.py, open FX on a track: every tab shows "CPU cost: about X% ..." at the bottom (tkinter was NOT available in the sandbox, so the dialog itself was only compile-checked and smoke-tested with a fake Tk).
 4. Play a loop with reverb on and drag Room Size: no click, tail keeps ringing.
 5. Turn all effects on for 4 tracks and play: no crackle.

Known issues / notes:
- latency_lab.py was NOT in the Phase 2 zip, so dsp-bench is a new tools/dsp_bench.py. Plan item 13 (the `%%` print in latency_lab.py) is still open, moved to Phase 7. If you want it in latency_lab.py, upload that file with the next phase.
- Plan item 5 ("pending params dict") was done as a float + dirty flag for the reverb only (the only effect that rebuilt memory). Other effects read plain float attributes each block, which is already safe.
- Master bus still has two chains (L and R); the 2-row option was not needed (cost is small).
- Compressor: `Compressor.CHUNK = 256` splits long blocks so cumprod cannot underflow; tiny differences between block sizes are about 1e-7.
- EQ was not changed (already lfilter).

Decisions made:
- Reverb UI changes never rebuild buffers. Only Reverb.reset() clears.
- Safety clamps: delay feedback <= 0.98, reverb damping and room size in 0..1, compressor ratio >= 1.

Next phase (Phase 4: telemetry and audio settings panel, 4a = telemetry + status line, 4b = settings panel + settings.json) needs: audio_engine.py, app.py, project_io.py, tests/fake_stream.py, this handoff.
