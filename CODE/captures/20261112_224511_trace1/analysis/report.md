# Verdict: split_handoff (confidence high)

Most likely: split_handoff (confidence high). Split in/out mode: 795 of 6025 output blocks (13.2 %) found no input block ready and played silence (SplitStream underflow counter).

## Evidence
- Split in/out mode: 795 of 6025 output blocks (13.2 %) found no input block ready and played silence (SplitStream underflow counter).

## Next test
The silent blocks are made inside the Split in/out hand-off (the output found no input block ready), not by the sound card. A bigger block does NOT fix that. Read logs/split_timing_*.csv (unmount the engine to save it) and send it with looper.log; or record the same test in Shared mode to confirm.

## Other hypotheses
- software_scheduling (high): 1229 of 1229 events sit at the start of the 160-sample block (offset 160, R=1.00, p=0).

## Numbers
- Input: 20261112_224511_trace1 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 500 (1500.0 per minute). Dropouts: 729. Clipped runs: 0.
- DC offset 0.0002 (-73.6 dBFS). Noise floor -16.9 dBFS (no quiet parts, not meaningful).
- Position in the block: 1229 events, preferred offset 159.6 of 160, R=1.00, p=0.0000, clustered=yes.
- Blocks: 6000 total, 0 late, 0 with status flags, 0 ADC-time gaps; 0 of 1229 events near one (chance 0.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 1043.3 | 0.380 | 11 | 313 | 0 |  | high |
| 02 | click | 2963.3 | 0.380 | 11 | 889 | 0 |  | high |
| 03 | click | 5843.3 | 0.380 | 11 | 1753 | 0 |  | high |
| 04 | click | 10643.3 | 0.380 | 11 | 3193 | 0 |  | high |
| 05 | click | 12413.3 | 0.380 | 11 | 3724 | 0 |  | high |
| 06 | click | 15336.6 | 0.187 | 14 | 4600 | 159 |  | high |
| 07 | click | 10493.3 | 0.187 | 14 | 3147 | 159 |  | high |
| 08 | click | 770.0 | 0.187 | 14 | 230 | 159 |  | high |
| 09 | click | 18706.7 | 0.380 | 11 | 5612 | 0 |  | high |
| 10 | click | 2840.0 | 0.187 | 14 | 851 | 159 |  | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
