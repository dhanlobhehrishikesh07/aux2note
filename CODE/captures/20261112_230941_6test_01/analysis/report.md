# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 1254 click(s), 3762.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 1254 click(s), 3762.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 6 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_230941_6test_01 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 1254 (3762.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset 0.0000 (-108.0 dBFS). Noise floor -15.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 1254 events, preferred offset 134.7 of 160, R=0.04, p=0.0887, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 6 ADC-time gaps; 1 of 1254 events near one (chance 0.3%, p=0.9769).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 12671.7 | 0.333 | 22 | 3801 | 82 | 151.708 | high |
| 02 | click | 11945.7 | 0.333 | 22 | 3583 | 114 | 574.292 | high |
| 03 | click | 16511.7 | 0.336 | 22 | 4953 | 83 | 224.938 | high |
| 04 | click | 13013.7 | 0.336 | 22 | 3904 | 19 | 493.729 | high |
| 05 | click | 16937.7 | 0.333 | 22 | 5081 | 50 | 201.042 | high |
| 06 | click | 13355.7 | 0.333 | 22 | 4006 | 114 | 835.708 | high |
| 07 | click | 14099.7 | 0.336 | 22 | 4229 | 147 | 1579.729 | high |
| 08 | click | 16745.7 | 0.247 | 24 | 5023 | 115 | 9.062 | high |
| 09 | click | 16916.7 | 0.336 | 22 | 5075 | 3 | 180.062 | high |
| 10 | click | 7082.7 | 0.336 | 22 | 2124 | 131 | 1492.729 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
