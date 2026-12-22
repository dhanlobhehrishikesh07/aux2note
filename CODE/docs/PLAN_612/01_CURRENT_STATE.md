# Current state (audit of v076)

6.1.2 is **partly built** (`dual_output.py`, `hex_612_bridge.py`, `HEX612_SET`, `desk_hex_612` preset,
Audio tab attach and test buttons, `tests/test_hex_612.py`). It is not fully integrated.

## Works (checked in sandbox)
- 8-speaker set and preset exist; the engine renders 8 logical channels, sends 0-5 to Realtek
  and 6-7 to a second `OutputStream` through a PI-controlled resampling ring.
- A source at a speaker direction comes out of that speaker (0/0, +-90/0, 180/0, +90/+45).
- LR4 sub tap costs about 0.07 ms per 256 block (sandbox CPU).

## Problems found
| # | Problem | Evidence | Fix in |
|---|---|---|---|
| C1 | **Heights and sub are late.** USB path has a 48 ms ring buffer plus its own device latency; the six Realtek channels get no matching delay. | `DualOutputBridge` target_ms=48; no delay line in `_quad_output` | P05 |
| C2 | **Front-high sounds are lopsided.** Source ahead (az 0) at elevation 20: FL .86, FR .20, TR .47, TL 0. At 30: FL .82, TR .58, FR 0, TL 0. | probe of `LiveSpeakerRenderer` with `desk_hex_612` | P06 |
| C3 | Unmount does not stop the USB stream. The stop code sits in `__init__` (dead), not in `close_stream`. | `audio_engine.py` near line 48 and `close_stream` | P01 |
| C4 | With `desk_hex_612` and no dongle the app falls to **stereo**, not 6.0 hex. | `quad_mixer.active_speaker_set` returns None for ch < 8 | P01 |
| C5 | USB ring is not fed in calibration, test-signal, speaker-test or stereo paths: it starves and re-primes. | `push` only in `_quad_output` | P04 |
| C6 | `pull` allocates arrays inside the USB callback; producer also writes the read index (race). | `DriftCompensatedRing` | P03 |
| C7 | Slow, rippling lock. Ideal-block simulation: settles over minutes; fill moves about +-3 ms; reported ppm swings widely. Loop damping is about 0.5, not "critically damped". | 900 s sim at 100 and 500 ppm, 0 xruns | P03 |
| C8 | Engine speaker test picks `HEX_SET` for 6 output channels, so T1-T10 never reach TL/TR. | `set_speaker_test` | P08 |
| C9 | No height slider on Mixer/Layout; in 6.1.2 the hex sliders say "stored only". | UI uses `HEX_LEVEL_SLIDERS`, `hex_levels_active` tests `HEX_SET` | P11, P12 |
| C10 | Dongle choice is not saved; it is a device ID, which changes on replug. No unplug handling. | `tab_audio.py`, no setting in `settings_store.py` | P02 |
| C11 | Test buttons open a second stream on the mounted Realtek device; likely to fail in exclusive mode (not tried). | `run_single_speaker_test` | P08 |
| C12 | "Attach" overwrites the user's column map and layout. Default map is `2,3,0,1,5,4`; CHANGELOG top says `2,3,0,1,4,5`. | `tab_audio.attach_usb_612`, `spatial_params.py` | P00 decides, P01 fixes |
| C13 | No 8-channel export. | `spatial_export.py` has `render_hex_bed` only | P13 |
| C14 | `hex_612_bridge.py` duplicates the ring and filters of `dual_output.py`. | both files | P14 |
| C15 | No CHANGELOG entry for the 6.1.2 work; `version.py` says 2.0. | files | P01, P15 |

## Test baseline (this sandbox, 22 Dec 2026)
`python -m unittest discover -s tests`: 1061 ran, 5 failures, 27 errors, 183 skipped.
Many errors are missing `tkinter` / `soundfile` here. Not all were examined. Two failures worth checking
in P01: `test_no_allocation_after_init_over_1000_blocks` and
`test_mutation_ignoring_the_output_mode_is_caught`.

## Hex work still open from `docs/HEX_PLAN.md`
H9 (phone calibration) and H10 (release) are open; H3 and H8 PC checks are not recorded.
P08 absorbs H9, P15 absorbs H10.
