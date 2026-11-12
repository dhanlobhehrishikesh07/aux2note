# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 2862 click(s), 8586.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 2862 click(s), 8586.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 2 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_231012_6test_02 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 2862 (8586.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-103.4 dBFS). Noise floor -15.0 dBFS (no quiet parts, not meaningful).
- Position in the block: 2862 events, preferred offset 85.6 of 160, R=0.07, p=0.0000, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 2 ADC-time gaps; 4 of 2862 events near one (chance 0.1%, p=0.3219).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 3583.7 | 0.336 | 21 | 1075 | 16 | 1756.333 | high |
| 02 | click | 16957.7 | 0.336 | 21 | 5087 | 48 | 4351.0 | high |
| 03 | click | 18238.7 | 0.328 | 21 | 5471 | 98 | 5632.042 | high |
| 04 | click | 8041.7 | 0.280 | 23 | 2412 | 83 | 2701.729 | high |
| 05 | click | 6205.7 | 0.434 | 10 | 1861 | 115 | 865.729 | high |
| 06 | click | 6247.8 | 0.348 | 13 | 1874 | 56 | 907.833 | high |
| 07 | click | 1216.7 | 0.320 | 20 | 365 | 3 | 4123.271 | high |
| 08 | click | 2941.7 | 0.280 | 23 | 882 | 83 | 2398.271 | high |
| 09 | click | 11713.9 | 0.489 | 24 | 3514 | 29 | 892.729 | high |
| 10 | click | 10855.9 | 0.356 | 19 | 3256 | 122 | 1750.792 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
