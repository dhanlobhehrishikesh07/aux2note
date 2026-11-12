# Verdict: hardware_or_driver_input (confidence high)

Most likely: hardware_or_driver_input (confidence high). 1459 click(s), 4358.4 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 1459 click(s), 4358.4 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- No late block, status flag or ADC-time gap in 1883 blocks.
- The clicks are present in the raw sound-card capture, before any DSP.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: S3_wasapi-excl_48000_512 (folder), 20.1 s at 48000 Hz, channel 0 of 1, block size 512.
- Clicks: 1459 (4358.4 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset 0.0000 (-115.1 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Position in the block: 1459 events, preferred offset 370.9 of 512, R=0.08, p=0.0001, clustered=no.
- Blocks: 1883 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 1459 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 148.1 | 0.043 | 5 | 13 | 451 |  | high |
| 02 | click | 12991.2 | 0.036 | 11 | 1217 | 475 |  | high |
| 03 | click | 9577.2 | 0.037 | 9 | 897 | 443 |  | high |
| 04 | click | 8278.2 | 0.037 | 9 | 776 | 43 |  | high |
| 05 | click | 16939.3 | 0.038 | 9 | 1588 | 29 |  | high |
| 06 | click | 7747.3 | 0.039 | 9 | 726 | 157 |  | high |
| 07 | click | 6439.3 | 0.045 | 15 | 603 | 350 |  | high |
| 08 | click | 15661.3 | 0.039 | 12 | 1468 | 125 |  | high |
| 09 | click | 13417.3 | 0.040 | 13 | 1257 | 445 |  | high |
| 10 | click | 4477.3 | 0.045 | 15 | 419 | 382 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20085 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
