# Verdict: software_scheduling (confidence medium)

Most likely: software_scheduling (confidence medium). 2565 of 4141 events are in or next to a late block, status-flag block or ADC-time gap (chance level 53.3%, p=3.8e-29).

## Evidence
- 2565 of 4141 events are in or next to a late block, status-flag block or ADC-time gap (chance level 53.3%, p=3.8e-29).
- Note: 0 late block(s), 0 with PortAudio status flags, 2456 ADC-time gap(s) in 13812 blocks.

## Next test
Record the same 60 s again with a larger block (256, then 512) in the same driver mode, and with the Windows power plan on High performance. If the clicks and late blocks disappear or drop sharply, scheduling is the cause.

## Numbers
- Input: S3_wasapi-excl_44100_64 (folder), 20.0 s at 44100 Hz, channel 0 of 1, block size 64.
- Clicks: 4141 (12395.3 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-141.1 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Position in the block: 4141 events, preferred offset 63.8 of 64, R=0.38, p=0.0000, clustered=no.
- Blocks: 13812 total, 0 late, 0 with status flags, 2456 ADC-time gaps; 2565 of 4141 events near one (chance 53.3%, p=0.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 9748.0 | 0.042 | 10 | 6716 | 61 | 1.383 | high |
| 02 | click | 12255.7 | 0.027 | 22 | 8444 | 60 | 1.361 | high |
| 03 | click | 12514.0 | 0.038 | 15 | 8622 | 61 | 1.383 | high |
| 04 | click | 4523.5 | 0.042 | 9 | 3116 | 61 | 1.383 | high |
| 05 | click | 6713.0 | 0.041 | 11 | 4625 | 42 | 2.404 | high |
| 06 | click | 17166.7 | 0.026 | 18 | 11828 | 60 | 4.444 | high |
| 07 | click | 16368.5 | 0.034 | 6 | 11278 | 61 | 1.383 | high |
| 08 | click | 10583.9 | 0.036 | 17 | 7292 | 61 | 4.422 | high |
| 09 | click | 16760.4 | 0.036 | 12 | 11548 | 61 | 1.383 | high |
| 10 | click | 13878.3 | 0.033 | 8 | 9563 | 0 | 4.354 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20090 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
