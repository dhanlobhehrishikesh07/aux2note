# Verdict: gain_staging (confidence high)

Most likely: gain_staging (confidence high). 3293 run(s) of samples held at full scale, longest 71 samples, 71503 samples in total (7.448 % of the file).

## Evidence
- 3293 run(s) of samples held at full scale, longest 71 samples, 71503 samples in total (7.448 % of the file).
- Note: 0 late block(s), 0 with PortAudio status flags, 84 ADC-time gap(s) in 6000 blocks.
- Note: Noise floor is high: -41.6 dBFS (a quiet interface is below -70).

## Next test
Lower the interface input gain until the loudest passage peaks around -6 dBFS, re-record, and check that no run of full-scale samples remains.

## Other hypotheses
- hardware_or_driver_input (medium): 1139 click(s), 3417.0 per minute, at random positions inside the block (no fixed offset).
- electrical (medium): DC offset 0.0039 (-48.1 dBFS).

## Numbers
- Input: 20261112_235136_testsahred (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 1139 (3417.0 per minute). Dropouts: 0. Clipped runs: 3293.
- DC offset 0.0039 (-48.1 dBFS). Noise floor -41.6 dBFS.
- Position in the block: 1139 events, preferred offset 1.1 of 160, R=0.05, p=0.0390, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 84 ADC-time gaps; 57 of 1139 events near one (chance 4.2%, p=0.1026).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 12922.3 | 0.144 | 5 | 3876 | 109 | 17.729 | high |
| 02 | click | 18556.5 | 0.255 | 4 | 5566 | 150 | 16.458 | high |
| 03 | click | 16343.7 | 0.171 | 7 | 4903 | 18 | 523.708 | high |
| 04 | click | 19935.6 | 0.345 | 5 | 5980 | 109 | 525.604 | high |
| 05 | click | 7239.7 | 0.214 | 5 | 2171 | 145 | 390.312 | high |
| 06 | click | 14825.9 | 0.672 | 11 | 4447 | 124 | 44.083 | medium |
| 07 | click | 5860.8 | 0.199 | 5 | 1758 | 37 | 90.771 | medium |
| 08 | click | 5784.3 | 0.238 | 4 | 1735 | 47 | 14.312 | medium |
| 09 | click | 10741.8 | 0.166 | 5 | 3222 | 88 | 378.167 | medium |
| 10 | click | 14204.9 | 0.657 | 12 | 4261 | 74 | 14.875 | medium |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
