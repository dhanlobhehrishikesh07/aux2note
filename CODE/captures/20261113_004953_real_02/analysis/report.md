# Verdict: split_handoff (confidence high)

Most likely: split_handoff (confidence high). Split in/out mode: 5942 of 36029 output blocks (16.5 %) found no input block ready and played silence (SplitStream underflow counter).

## Evidence
- Split in/out mode: 5942 of 36029 output blocks (16.5 %) found no input block ready and played silence (SplitStream underflow counter).

## Next test
The silent blocks are made inside the Split in/out hand-off (the output found no input block ready), not by the sound card. A bigger block does NOT fix that. Read logs/split_timing_*.csv (unmount the engine to save it) and send it with looper.log; or record the same test in Shared mode to confirm.

## Other hypotheses
- software_scheduling (high): 6397 of 7861 events sit at the start of the 160-sample block (offset 159, R=0.78, p=0).

## Numbers
- Input: 20261113_004953_real_02 (folder), 120.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 3807 (1903.5 per minute). Dropouts: 4054. Clipped runs: 0.
- DC offset 0.0000 (-90.7 dBFS). Noise floor -68.4 dBFS.
- Position in the block: 7861 events, preferred offset 159.1 of 160, R=0.78, p=0.0000, clustered=yes.
- Blocks: 36000 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 7861 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 13674.7 | 0.143 | 11 | 4102 | 64 |  | high |
| 02 | click | 22270.0 | 0.167 | 10 | 6681 | 0 |  | high |
| 03 | click | 36907.3 | 0.114 | 8 | 11072 | 32 |  | high |
| 04 | click | 85507.3 | 0.074 | 6 | 25652 | 31 |  | high |
| 05 | click | 61096.6 | 0.101 | 9 | 18328 | 159 |  | high |
| 06 | click | 24322.6 | 0.112 | 8 | 7296 | 127 |  | high |
| 07 | click | 102610.0 | 0.095 | 7 | 30783 | 0 |  | high |
| 08 | click | 62291.3 | 0.104 | 9 | 18687 | 64 |  | high |
| 09 | click | 95466.0 | 0.113 | 6 | 28639 | 127 |  | high |
| 10 | click | 8320.0 | 0.093 | 7 | 2496 | 0 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 120000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
