# Handoff: Desk Quad Phase B (speaker test generator)

Date: 18 Dec 2026. Based on: Phase A (`HANDOFF_desk_quad_phaseA.md`). Next: Phase C (4-channel stream).
Plan: `DESK_QUAD_PLAN.md` (sections 7, 8, 12). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| Item | Where |
|---|---|
| Ten tests T1 - T10 as pre-computed loops in logical order FL FR RL RR (`build_loop`), `TEST_INFO` (title and one-line hint per test) | new `speaker_test.py` |
| `MultiChannelTestSignal`: `process(outdata, frames)`, `set_level_dbfs`, `set_column_map`, `set_orientation`, `stop`, `finished`, `effective_level_dbfs`, `active_speakers` | `speaker_test.py` |
| Building blocks: `pink_noise`, `sine_loop`, `beep`, `click`, `circle_gains`, `fade_edges` | `speaker_test.py` |
| `AudioEngine.set_speaker_test(test_id, casio_orientation, level_dbfs, **options)`, `set_speaker_test_orientation(orientation)`; callback branch after calibration and F12 | `audio_engine.py` |
| Registry group `Speaker Test`: `spk_test_level_dbfs` (-60..-6, default -20), `spk_test_noise_lo_hz` (200), `spk_test_noise_hi_hz` (8000), `spk_test_circle_period_s` (12) | `spatial_params.py` |
| Command-line player for a 4-channel device, no project needed | `tools/speaker_test_cli.py`, `run_speaker_test.bat` |
| 62 tests | `tests/test_speaker_test.py` |

## How to try it on your PC (QA M44)

    run_speaker_test.bat T1                         identify beeps, default device
    run_speaker_test.bat T1 5                       device number 5
    run_speaker_test.bat T1 5 keys_to_listener      Casio swapped
    python tools\speaker_test_cli.py --list-devices
    python tools\speaker_test_cli.py --device 5 --test T2 --targets RL --level -24

Windows first (plan section 5): blue jack = Rear speakers, Configure Speakers = Quadraphonic. Beep 1 = FL, 2 = FR, 3 = RR, 4 = RL. If beep 3 comes from the Casio speaker on your left, add `keys_to_listener` (or set `casio_orientation` once Phase C reads it).

## Results

- `tests/test_speaker_test.py`: 62 tests OK. Full suite: 697 tests, the same 3 failures and 26 errors as before the change (this sandbox has no tkinter, h5py or soundfile), no new ones; golden test OK.
- Only the target column is non-zero for T1, T2, T4, T5, T8, T9 (and T3, T6 on their pair); T10 is four uncorrelated noises (|r| < 0.02).
- Pink noise: equal energy per octave within 0.05 dB from 200 to 6400 Hz, nothing outside the band (< -100 dB), circular loop (no seam). RMS level within 0.1 dB of target (tested at -40, -30, -20, -14 dBFS).
- T7: constant power (sum of squares 1 to 1e-12); at a speaker's own azimuth only that speaker plays; clockwise order FR, RR, RL, FL; no jump at the wrap.
- Casio swap: `keys_to_listener` sends RL to column 3 and RR to column 2; changing it mid-stream applies on the next block.
- Start and stop slew in 20 ms; the engine drops the signal once it has faded out.

## Decisions made while building

- Level means RMS dBFS for noise, beeps and sines; clicks peak 12 dB higher (so they sound as loud as the noise).
- Pink noise has a crest factor of about 13 dB, so above about -13.5 dBFS RMS the peak cap (0.99) lowers its level. `effective_level_dbfs` reports the real value; the registry range still goes to -6 because sines (T8, T9) can use it.
- A test plays instead of the mix. Priority: calibration, then F12 test signal, then speaker test. Starting one clears the other.
- The speaker test applies the Casio column swap itself for now. In Phase C the output router becomes the one place; `MultiChannelTestSignal` then writes logical columns and the router maps them.
- T1 beep length 120 ms, gap 180 ms, 1 s pause after each speaker (7 s cycle); T3 5 s per pair, T4 6 s per speaker, T9 4 s per speaker, T6 4 s in phase then 4 s inverted. All of these can be overridden with `hold_s` / `targets`.
- No GUI yet: Phase B had none in the plan. The F12 / Audio tab can get a "Speaker test" panel in Phase C, when there is a 4-channel stream to hear it on.

## Notes for Phase C

- The engine callback writes only columns 0 and 1 outside a test. With a 4-channel stream it must zero columns 2 and above on every normal block; PortAudio output buffers are not guaranteed to be zero.
- `set_speaker_test` reads `active_config.channels_out` to warn that RL / RR cannot be heard on a 2-channel stream; keep that field name when `out_channels` is added.
- Not run: any real sound card, and `speaker_test_cli.py` with real `sounddevice` (tested only offline and with a fake stream).

## Still open

- Casio orientation answer (keys or back panel toward you): default `back_panel_to_listener`; T1 decides it in 30 seconds and it is a setting, so nothing is blocked.

## Start prompt for the next session (attach the latest project zip)

`Start Desk Quad Phase C: out_channels (2 or 4) in stream_config.py, settings_store.py, Audio tab and audio_engine.py; fallback ladder 4 -> 2 with a log line; callback writes columns 0-3 (FL FR RL RR) and zeroes unused columns; output router applies casio_orientation (plan section 12) and the speaker tests go through it. Existing 2-channel tests must stay green.`
