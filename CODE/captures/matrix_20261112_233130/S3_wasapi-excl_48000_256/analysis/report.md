# Verdict: hardware_or_driver_input (confidence high)

Most likely: hardware_or_driver_input (confidence high). 1937 click(s), 5786.3 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 1937 click(s), 5786.3 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- No late block, status flag or ADC-time gap in 3766 blocks.
- The clicks are present in the raw sound-card capture, before any DSP.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: S3_wasapi-excl_48000_256 (folder), 20.1 s at 48000 Hz, channel 0 of 1, block size 256.
- Clicks: 1937 (5786.3 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-114.6 dBFS). Noise floor -35.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 1937 events, preferred offset 144.4 of 256, R=0.09, p=0.0000, clustered=no.
- Blocks: 3766 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 1937 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 9301.2 | 0.030 | 21 | 1743 | 249 |  | high |
| 02 | click | 17341.2 | 0.032 | 21 | 3251 | 121 |  | high |
| 03 | click | 15274.2 | 0.032 | 21 | 2863 | 233 |  | high |
| 04 | click | 382.1 | 0.030 | 22 | 71 | 163 |  | high |
| 05 | click | 8812.2 | 0.030 | 21 | 1652 | 72 |  | high |
| 06 | click | 6358.2 | 0.026 | 22 | 1192 | 40 |  | high |
| 07 | click | 12418.2 | 0.032 | 21 | 2328 | 105 |  | high |
| 08 | click | 19837.2 | 0.020 | 23 | 3719 | 121 |  | high |
| 09 | click | 3970.1 | 0.023 | 23 | 744 | 103 |  | high |
| 10 | click | 18580.2 | 0.031 | 21 | 3483 | 201 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20085 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
