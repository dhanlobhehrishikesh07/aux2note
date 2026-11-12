# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 2883 click(s), 8649.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 2883 click(s), 8649.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 5 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_231151_6test_05 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 2883 (8649.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-94.7 dBFS). Noise floor -15.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 2883 events, preferred offset 77.7 of 160, R=0.06, p=0.0000, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 5 ADC-time gaps; 6 of 2883 events near one (chance 0.2%, p=0.7253).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 12822.3 | 0.263 | 18 | 3846 | 111 | 2548.979 | high |
| 02 | click | 17513.4 | 0.222 | 21 | 5254 | 4 | 7240.083 | high |
| 03 | click | 12227.6 | 0.335 | 18 | 3668 | 45 | 1954.271 | high |
| 04 | click | 12821.6 | 0.442 | 14 | 3846 | 75 | 2548.229 | high |
| 05 | click | 15599.6 | 0.341 | 18 | 4679 | 141 | 5326.271 | high |
| 06 | click | 15554.6 | 0.323 | 17 | 4666 | 61 | 5281.271 | high |
| 07 | click | 15641.6 | 0.335 | 18 | 4692 | 77 | 5368.271 | high |
| 08 | click | 6617.6 | 0.340 | 18 | 1985 | 45 | 2955.729 | high |
| 09 | click | 14528.6 | 0.323 | 17 | 4358 | 93 | 4255.271 | high |
| 10 | click | 3650.6 | 0.323 | 17 | 1095 | 29 | 1607.271 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
