# Verdict: software_scheduling (confidence medium)

Most likely: software_scheduling (confidence medium). 3140 of 4114 events are in or next to a late block, status-flag block or ADC-time gap (chance level 54.7%, p=1.1e-181).

## Evidence
- 3140 of 4114 events are in or next to a late block, status-flag block or ADC-time gap (chance level 54.7%, p=1.1e-181).
- Note: 0 late block(s), 0 with PortAudio status flags, 2752 ADC-time gap(s) in 15032 blocks.

## Next test
Record the same 60 s again with a larger block (256, then 512) in the same driver mode, and with the Windows power plan on High performance. If the clicks and late blocks disappear or drop sharply, scheduling is the cause.

## Numbers
- Input: S3_wasapi-excl_48000_64 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 64.
- Clicks: 4114 (12315.7 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-157.3 dBFS). Noise floor -35.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 4114 events, preferred offset 6.3 of 64, R=0.01, p=0.6797, clustered=no.
- Blocks: 15032 total, 0 late, 0 with status flags, 2752 ADC-time gaps; 3140 of 4114 events near one (chance 54.7%, p=0.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 18628.2 | 0.031 | 21 | 13971 | 9 | 1.146 | high |
| 02 | click | 2750.0 | 0.025 | 7 | 2062 | 30 | 3.375 | high |
| 03 | click | 10706.1 | 0.028 | 8 | 8029 | 35 | 2.062 | high |
| 04 | click | 6850.2 | 0.025 | 18 | 5137 | 41 | 7.146 | high |
| 05 | click | 6938.1 | 0.028 | 8 | 5203 | 35 | 5.938 | high |
| 06 | click | 5797.9 | 0.038 | 11 | 4348 | 26 | 6.125 | high |
| 07 | click | 14893.8 | 0.025 | 14 | 11170 | 22 | 6.208 | high |
| 08 | click | 25.1 | 0.019 | 16 | 18 | 51 | 4.271 | high |
| 09 | click | 1255.1 | 0.019 | 16 | 941 | 20 | 1.75 | high |
| 10 | click | 43.1 | 0.019 | 16 | 32 | 19 | 7.062 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20042 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
