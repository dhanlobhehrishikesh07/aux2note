# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 3377 click(s), 10132.4 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 3377 click(s), 10132.4 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 9 ADC-time gap(s) in 7499 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: S3_wasapi-excl_48000_128 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 128.
- Clicks: 3377 (10132.4 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset 0.0000 (-116.7 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Position in the block: 3377 events, preferred offset 119.2 of 128, R=0.07, p=0.0000, clustered=no.
- Blocks: 7499 total, 0 late, 0 with status flags, 9 ADC-time gaps; 11 of 3377 events near one (chance 0.4%, p=0.6696).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 19645.1 | 0.023 | 14 | 7366 | 119 | 3909.146 | high |
| 02 | click | 13885.1 | 0.023 | 14 | 5206 | 119 | 685.521 | high |
| 03 | click | 11566.1 | 0.023 | 14 | 4337 | 39 | 904.812 | high |
| 04 | click | 19480.2 | 0.025 | 10 | 7305 | 9 | 3744.188 | high |
| 05 | click | 18412.1 | 0.022 | 14 | 6904 | 71 | 2676.146 | high |
| 06 | click | 10522.2 | 0.025 | 10 | 3945 | 105 | 139.146 | high |
| 07 | click | 13009.2 | 0.025 | 10 | 4878 | 57 | 1561.479 | high |
| 08 | click | 6211.1 | 0.025 | 10 | 2329 | 21 | 23.562 | high |
| 09 | click | 14269.2 | 0.025 | 12 | 5350 | 121 | 301.479 | high |
| 10 | click | 10519.2 | 0.025 | 10 | 3944 | 89 | 142.146 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 19997 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
