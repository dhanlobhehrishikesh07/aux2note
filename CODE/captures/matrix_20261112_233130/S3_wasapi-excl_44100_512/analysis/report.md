# Verdict: hardware_or_driver_input (confidence high)

Most likely: hardware_or_driver_input (confidence high). 1903 click(s), 5684.8 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 1903 click(s), 5684.8 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- No late block, status flag or ADC-time gap in 1730 blocks.
- The clicks are present in the raw sound-card capture, before any DSP.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: S3_wasapi-excl_44100_512 (folder), 20.1 s at 44100 Hz, channel 0 of 1, block size 512.
- Clicks: 1903 (5684.8 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-122.4 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Position in the block: 1903 events, preferred offset 332.3 of 512, R=0.08, p=0.0000, clustered=no.
- Blocks: 1730 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 1903 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 17645.7 | 0.046 | 24 | 1519 | 448 |  | high |
| 02 | click | 2346.6 | 0.044 | 20 | 202 | 63 |  | high |
| 03 | click | 486.0 | 0.041 | 5 | 41 | 441 |  | high |
| 04 | click | 5487.1 | 0.037 | 5 | 472 | 319 |  | high |
| 05 | click | 19552.7 | 0.041 | 10 | 1684 | 64 |  | high |
| 06 | click | 1574.5 | 0.031 | 12 | 135 | 314 |  | high |
| 07 | click | 10264.6 | 0.043 | 5 | 884 | 63 |  | high |
| 08 | click | 19663.0 | 0.029 | 12 | 1693 | 324 |  | high |
| 09 | click | 6433.4 | 0.031 | 21 | 554 | 63 |  | high |
| 10 | click | 2361.2 | 0.038 | 5 | 203 | 191 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20130 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
