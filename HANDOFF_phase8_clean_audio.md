# HANDOFF - phase 8: clean audio pack (rc10)

## Why
User tests of rc6-rc9 (Realtek line-in, WASAPI exclusive 48000/128, High performance power plan):
xruns 0, only ~6 late blocks / 8 min, yet crackle at the END of notes and constant clicks.
Findings: STOP kept replaying one frozen block (peak 1.00 reported while STOPPED), distortion boosted
quiet signals up to 10x, DC offset (-0.03) and hiss were amplified, master used plain tanh, knobs jumped
instantly, tails were cut leaving stale filter state.

## What changed (all in effects.py / audio_engine.py unless noted)
ParamSmoother, DCBlocker, DownwardExpander, InputCleanup, soft_limit, flush_small (new, effects.py);
Distortion (ADAA, drive span 5), Compressor/Delay/Reverb (smoothed params, reset_state), EffectsChain
(reset_state, flush_denormals); engine: transport gate, smoothed track/master gains, tail fade + state
reset, input clean-up, periodic flush; project_io uses soft_limit; app.py CLEAN INPUT checkbox.

## Manual checks still to do on the real PC (add to the M-list)
1. STOP: music fades out in ~10 ms and the speakers go completely quiet (no buzz). Peak in the debug report = 0.00.
2. Live note with Master FX distortion + compressor on: end of the note fades away without crackle. Toggle CLEAN INPUT off/on to compare.
3. Move Master Volume, track volume, pan, mute, reverb mix and Room Size while playing: no clicks.
4. 10-minute soak with all effects on (run_soak.bat): overruns should stay at the old level or better; CPU a little higher.
5. Export a mixdown: no clipping crackle at normal levels.

## Known gaps / ideas
EQ gain smoothing, delay feedback smoothing, loop-wrap and record punch crossfades, look-ahead limiter (needs latency),
optional noise-gate threshold control in the UI (now fixed at -55 dBFS).
