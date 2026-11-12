# Verdict: software_scheduling (confidence low)

Most likely: software_scheduling (confidence low). Events cluster at block offset 70 of 128 (R=0.80, p=0), not at random.

## Evidence
- Events cluster at block offset 70 of 128 (R=0.80, p=0), not at random.
- Note: 0 late block(s), 0 with PortAudio status flags, 10 ADC-time gap(s) in 6896 blocks.

## Next test
Record the same 60 s again with a larger block (256, then 512) in the same driver mode, and with the Windows power plan on High performance. If the clicks and late blocks disappear or drop sharply, scheduling is the cause.

## Numbers
- Input: S3_wasapi-excl_44100_128 (folder), 20.0 s at 44100 Hz, channel 0 of 1, block size 128.
- Clicks: 2898 (8687.2 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset 0.0000 (-114.2 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Position in the block: 2898 events, preferred offset 70.4 of 128, R=0.80, p=0.0000, clustered=yes.
- Blocks: 6896 total, 0 late, 0 with status flags, 10 ADC-time gaps; 5 of 2898 events near one (chance 0.4%, p=0.9951).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 12281.9 | 0.037 | 14 | 4231 | 64 | 483.265 | high |
| 02 | click | 5902.3 | 0.029 | 16 | 2033 | 67 | 1104.331 | high |
| 03 | click | 10938.1 | 0.042 | 2 | 3768 | 65 | 13.084 | high |
| 04 | click | 4183.9 | 0.044 | 7 | 1441 | 60 | 2822.766 | high |
| 05 | click | 17294.5 | 0.042 | 6 | 5958 | 65 | 1168.231 | high |
| 06 | click | 19712.3 | 0.033 | 20 | 6791 | 64 | 294.603 | high |
| 07 | click | 10163.1 | 0.037 | 15 | 3501 | 65 | 761.882 | high |
| 08 | click | 10633.3 | 0.028 | 19 | 3663 | 64 | 291.701 | high |
| 09 | click | 9243.0 | 0.042 | 6 | 3184 | 65 | 1502.063 | high |
| 10 | click | 12697.0 | 0.042 | 7 | 4374 | 64 | 898.322 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20061 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
