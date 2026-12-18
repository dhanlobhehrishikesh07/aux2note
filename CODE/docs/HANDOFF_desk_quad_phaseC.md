# Handoff: Desk Quad Phase C (4-channel stream)

Date: 18 Dec 2026. Based on: Phase B (`HANDOFF_desk_quad_phaseB.md`). Next: Phase D1a (offline quad reference). Phase D was split into D1a, D1b, D2, D3 on 18 Dec 2026 (plan section 7).
Plan: `DESK_QUAD_PLAN.md` (sections 7 and 12). Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| Item | Where |
|---|---|
| `out_channels` (2 or 4, default 2) with sanitize and migration; `build_config(..., out_channels=)` | `settings_store.py` |
| "Output channels" drop-down (2 (stereo) / 4 (quad)); `get_config` and `get_settings` carry it | `audio_settings_panel.py` |
| 4 -> 2 fallback ladder, ` 4ch` label suffix (stereo labels unchanged), `check_out_channels`, `SUPPORTED_OUT_CHANNELS` | `stream_config.py` |
| Skips 4-channel steps on a device with fewer outputs; logs the step-down and its reason; logs the 4-channel success line | `audio_engine.py` `open_stream` |
| Columns 2 and above cleared on every non-test block; router call after every output path | `audio_engine.py` `_callback`, `_callback_body` |
| `OutputRouter.route(outdata, frames, orientation)`: the one place that applies `casio_orientation` | new `output_router.py` |
| `set_casio_orientation`; `set_speaker_test` / `set_speaker_test_orientation` now set the project setting; signal writes logical columns | `audio_engine.py` |
| F12 signal and latency calibration chirp on the front pair only | `debug_log.py`, `latency_core.py` |
| CLI goes through the router | `tools/speaker_test_cli.py` |
| 42 tests | `tests/test_quad_stream.py` |

## How to try it on your PC

1. Windows first (plan section 5): blue jack = Rear speakers, Configure Speakers = Quadraphonic.
2. Audio panel: set **Output channels** to `4 (quad)`, MOUNT AUDIO ENGINE.
3. The log should show `Trying ... 4ch ... OK` and `4-channel output: FL FR RL RR on columns 0 - 3.` If the driver refuses it you get `4-channel output was not possible (reason); running 2 channels. The rear speakers stay silent.` and the app mounts in stereo anyway.
4. F12 test signal: should come from the Altec pair only.
5. Rear speakers: still `run_speaker_test.bat T1` (it opens its own stream: UNMOUNT the engine first, exclusive mode owns the card). Changing `casio_orientation` in the Layout tab is saved in the project and used by the engine; the CLI takes `--orientation`.

## Results

- `tests/test_quad_stream.py`: 42 tests OK. Full suite: 739 tests; the failing set (3 failures, 26 errors: no tkinter, h5py or soundfile in this sandbox) is identical to the one before the change, compared test by test. Golden test OK.
- Mutation check: removing the column clearing, the router call, the column map, the calibration front-pair limit, or the stereo fallback each makes the tests fail (1 to 8 failures each); code restored afterwards.
- 2-channel behaviour: ladder list, labels, log lines and the stereo callback path are unchanged (the router is only called when the buffer has 4 or more columns).
- Router: for both orientations logical speaker i lands on column `casio_column_map(orientation)[i]`; routing twice is the identity; columns 0, 1 and anything above 3 are never touched; no allocation after `__init__` unless a block is larger than any before.
- Orientation change while a test plays applies on the next block; the swap happens exactly once (the signal itself writes logical columns).
- Fake `sounddevice`: opens `channels=(1, 4)`; a driver that refuses more than 2 channels gives attempts 4, 4, 4, 2 and one WARN line with the driver's error; exclusive refusing 4 channels while shared accepts them ends on 4-channel shared; a 2-channel device never even tries 4; every step failing still raises the old clear error; the split stream receives `channels_out=4`.

## Decisions made while building

- **Ladder order:** all 4-channel steps (exclusive, other rate, shared) come before any 2-channel step, so you keep the rear pair at the price of some latency rather than silently losing it. Change `build_ladder` if you prefer the opposite.
- **One source of truth for the Casio orientation:** the registry setting `casio_orientation` in the open scene. The router reads it once per block (a dict lookup and a string compare, only on 4-channel streams). The Layout tab drop-down, Swap Casio L/R, `engine.set_casio_orientation` and `set_speaker_test(casio_orientation=...)` all write that one value, so project load and new project need no extra sync.
- **API change:** `set_speaker_test(casio_orientation=...)` now defaults to `None` (leave the setting alone). Before it defaulted to `back_panel_to_listener`, which would now overwrite your project setting every time a test starts. `set_speaker_test_orientation(x)` still works and now changes the setting.
- **Router position:** in `_callback` (the wrapper), after the body and before the capture tap, so every output path is routed once and a capture recording contains exactly what the speakers get.
- **Calibration and F12** used to write the same signal on every output column; with 4 columns that would have played the chirp through the Casio too. Both now use columns 0 and 1 only and clear the rest.
- **Naming:** the setting is `out_channels` (like `sample_rate`); the dataclass field stays `StreamConfig.channels_out`, because Phase B's `set_speaker_test` and the capture recorder read it.
- **AUTO button** does not change the channel count (it is a property of your hardware setup, not a performance choice).
- One existing test string changed: `test_two_channel_stream_logs_that_rear_speakers_cannot_be_heard` looked for `Phase C` in the warning; the warning now says to set Output channels to 4.

## Notes for Phase D (D1a - D3)

- Music still plays on FL and FR only; RL and RR are silent outside the speaker tests. `LiveSpeakerRenderer` (D1b) should write logical columns FL FR RL RR into `outdata` and do **no** swapping: the router does it afterwards.
- The stereo path writes columns 0 and 1 and then clears `outdata[:, 2:]`. When the quad renderer is active it replaces that clearing (write all four columns).
- `output_router.route` needs 4 columns; with fewer it does nothing, so legacy and headphone modes cannot be affected.
- The Quad levels strip (plan section 13) acts only when `out_channels` is 4 and the layout is a desk quad; with a 2-channel stream the sliders stay "stored only".

## Not run / still open

- Not run: the Output channels drop-down on a real screen (the sandbox has no tkinter; the widget code follows the existing panel pattern): QA M45. 4 channels on the real driver (exclusive and shared): QA M40. Nothing has been heard on a real sound card.
- No Speaker test panel in the app: the rear speakers are tested with `run_speaker_test.bat`. A small panel (test list, level, Stop, Swap Casio L/R) in the Debug tab next to the F12 buttons would let you flip the orientation while the beeps play inside the app (QA M41); say if you want it in Phase D or as a small step before it.
- Casio orientation answer (keys or back panel toward you): default `back_panel_to_listener`; T1 decides it and it is a setting, so nothing is blocked.

## Start prompt for the next session (attach the latest project zip)

Use the D1a prompt in `HANDOFF_desk_quad_plan.md` (then D1b, D2, D3 in later sessions; the zip layout is plan section 15):

`Start Desk Quad Phase D1a from CODE/docs/DESK_QUAD_PLAN.md section 7 (Phase D1a) and HANDOFF_desk_quad_phaseC.md. Add the bass fold into FL and FR as a new mode (leave 7.1.4 alone), the offline reference render_quad_bed in spatial_export.py (do not edit render_surround_bed), an independent tests/reference_quad.py and tests/test_quad_reference.py. No live renderer, no audio_engine.py. The two references must agree within 1e-5; legacy bit-exact.`
