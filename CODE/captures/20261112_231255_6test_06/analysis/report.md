# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 2771 click(s), 8313.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 2771 click(s), 8313.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 5 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_231255_6test_06 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 2771 (8313.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-103.8 dBFS). Noise floor -15.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 2771 events, preferred offset 90.7 of 160, R=0.05, p=0.0013, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 5 ADC-time gaps; 4 of 2771 events near one (chance 0.2%, p=0.9146).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 11391.6 | 0.465 | 15 | 3417 | 75 | 1464.896 | high |
| 02 | click | 13227.6 | 0.330 | 17 | 3968 | 45 | 3300.938 | high |
| 03 | click | 11307.6 | 0.330 | 17 | 3392 | 45 | 1380.938 | high |
| 04 | click | 14145.4 | 0.222 | 21 | 4243 | 100 | 4218.75 | high |
| 05 | click | 15378.4 | 0.222 | 21 | 4613 | 84 | 5451.75 | high |
| 06 | click | 13036.4 | 0.337 | 16 | 3910 | 145 | 3109.688 | high |
| 07 | click | 3921.6 | 0.330 | 17 | 1176 | 77 | 811.729 | high |
| 08 | click | 11841.6 | 0.335 | 21 | 3552 | 77 | 1914.938 | high |
| 09 | click | 17280.6 | 0.326 | 17 | 5184 | 29 | 7353.938 | high |
| 10 | click | 2538.6 | 0.330 | 17 | 761 | 93 | 508.604 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
