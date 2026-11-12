# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 2176 click(s), 6528.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 2176 click(s), 6528.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 5 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_230747_retest_02 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 2176 (6528.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-120.3 dBFS). Noise floor -15.0 dBFS (no quiet parts, not meaningful).
- Position in the block: 2176 events, preferred offset 102.9 of 160, R=0.06, p=0.0006, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 5 ADC-time gaps; 6 of 2176 events near one (chance 0.2%, p=0.4609).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 17129.8 | 0.336 | 21 | 5138 | 149 | 1046.896 | high |
| 02 | click | 15317.8 | 0.336 | 21 | 4595 | 53 | 2858.896 | high |
| 03 | click | 2303.8 | 0.385 | 21 | 691 | 21 | 1443.771 | high |
| 04 | click | 5417.8 | 0.278 | 23 | 1625 | 55 | 108.854 | high |
| 05 | click | 8556.0 | 0.430 | 4 | 2566 | 130 | 1657.292 | high |
| 06 | click | 6144.0 | 0.463 | 17 | 1843 | 34 | 617.375 | high |
| 07 | click | 14336.8 | 0.318 | 20 | 4301 | 8 | 3473.5 | high |
| 08 | click | 3179.8 | 0.320 | 20 | 953 | 152 | 2319.833 | high |
| 09 | click | 1448.8 | 0.315 | 20 | 434 | 104 | 588.833 | high |
| 10 | click | 450.0 | 0.423 | 21 | 135 | 1 | 409.979 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
