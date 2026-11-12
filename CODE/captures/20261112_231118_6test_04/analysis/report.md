# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 3024 click(s), 9072.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 3024 click(s), 9072.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 4 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_231118_6test_04 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 3024 (9072.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-98.2 dBFS). Noise floor -15.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 3024 events, preferred offset 75.0 of 160, R=0.04, p=0.0089, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 4 ADC-time gaps; 0 of 3024 events near one (chance 0.2%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 19882.3 | 0.268 | 19 | 5964 | 110 | 4102.292 | high |
| 02 | click | 4584.4 | 0.226 | 21 | 1375 | 52 | 622.25 | high |
| 03 | click | 39.4 | 0.202 | 22 | 11 | 131 | 1917.271 | high |
| 04 | click | 9216.6 | 0.339 | 18 | 2764 | 157 | 1910.062 | high |
| 05 | click | 4179.6 | 0.306 | 14 | 1253 | 141 | 1027.062 | high |
| 06 | click | 18966.6 | 0.339 | 18 | 5689 | 157 | 3186.604 | high |
| 07 | click | 14739.6 | 0.339 | 18 | 4421 | 141 | 1040.396 | high |
| 08 | click | 14163.6 | 0.341 | 18 | 4249 | 13 | 1616.396 | high |
| 09 | click | 19881.6 | 0.442 | 14 | 5964 | 75 | 4101.562 | high |
| 10 | click | 4011.6 | 0.448 | 14 | 1203 | 75 | 1195.104 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
