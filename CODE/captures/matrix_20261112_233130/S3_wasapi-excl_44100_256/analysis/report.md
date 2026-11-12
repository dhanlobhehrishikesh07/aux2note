# Verdict: hardware_or_driver_input (confidence high)

Most likely: hardware_or_driver_input (confidence high). 1878 click(s), 5608.5 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 1878 click(s), 5608.5 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- No late block, status flag or ADC-time gap in 3461 blocks.
- The clicks are present in the raw sound-card capture, before any DSP.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: S3_wasapi-excl_44100_256 (folder), 20.1 s at 44100 Hz, channel 0 of 1, block size 256.
- Clicks: 1878 (5608.5 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-143.2 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Position in the block: 1878 events, preferred offset 62.8 of 256, R=0.04, p=0.0334, clustered=no.
- Blocks: 3461 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 1878 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 1165.1 | 0.025 | 19 | 200 | 182 |  | high |
| 02 | click | 1234.9 | 0.037 | 20 | 212 | 189 |  | high |
| 03 | click | 5481.2 | 0.031 | 13 | 944 | 58 |  | high |
| 04 | click | 1745.6 | 0.025 | 19 | 300 | 182 |  | high |
| 05 | click | 5109.8 | 0.035 | 14 | 880 | 60 |  | high |
| 06 | click | 16510.7 | 0.028 | 17 | 2844 | 58 |  | high |
| 07 | click | 11611.3 | 0.033 | 7 | 2000 | 59 |  | high |
| 08 | click | 15767.7 | 0.035 | 21 | 2716 | 59 |  | high |
| 09 | click | 7542.7 | 0.026 | 14 | 1299 | 89 |  | high |
| 10 | click | 3501.8 | 0.035 | 10 | 603 | 60 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20136 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
