# Verdict: split_handoff (confidence high)

Most likely: split_handoff (confidence high). Split in/out mode: 997 of 6023 output blocks (16.6 %) found no input block ready and played silence (SplitStream underflow counter).

## Evidence
- Split in/out mode: 997 of 6023 output blocks (16.6 %) found no input block ready and played silence (SplitStream underflow counter).

## Next test
The silent blocks are made inside the Split in/out hand-off (the output found no input block ready), not by the sound card. A bigger block does NOT fix that. Read logs/split_timing_*.csv (unmount the engine to save it) and send it with looper.log; or record the same test in Shared mode to confirm.

## Other hypotheses
- software_scheduling (high): 972 of 1179 events sit at the start of the 160-sample block (offset 159, R=0.78, p=0).

## Numbers
- Input: 20261113_004909_real_01 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 531 (1593.0 per minute). Dropouts: 648. Clipped runs: 0.
- DC offset 0.0000 (-94.0 dBFS). Noise floor -69.5 dBFS.
- Position in the block: 1179 events, preferred offset 159.5 of 160, R=0.78, p=0.0000, clustered=yes.
- Blocks: 6000 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 1179 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 19176.6 | 0.078 | 6 | 5752 | 159 |  | high |
| 02 | click | 14333.3 | 0.058 | 7 | 4300 | 0 |  | high |
| 03 | click | 19160.0 | 0.089 | 5 | 5747 | 159 |  | high |
| 04 | click | 18900.0 | 0.079 | 8 | 5670 | 0 |  | high |
| 05 | click | 7680.0 | 0.052 | 8 | 2303 | 159 |  | high |
| 06 | click | 14359.3 | 0.068 | 8 | 4307 | 127 |  | high |
| 07 | click | 17000.0 | 0.074 | 5 | 5099 | 159 |  | high |
| 08 | click | 3390.0 | 0.071 | 8 | 1017 | 0 |  | high |
| 09 | click | 10730.0 | 0.117 | 10 | 3219 | 0 |  | high |
| 10 | click | 15014.7 | 0.091 | 5 | 4504 | 64 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
