# Verdict: hardware_or_driver_input (confidence medium)

Most likely: hardware_or_driver_input (confidence medium). 3069 click(s), 9207.0 per minute, at random positions inside the block (no fixed offset).

## Evidence
- 3069 click(s), 9207.0 per minute, at random positions inside the block (no fixed offset).
- The capture was made with nothing playing / effects and monitoring off, so the clicks were not produced by the program's own sound.
- The clicks are present in the raw sound-card capture, before any DSP.
- Note: 0 late block(s), 0 with PortAudio status flags, 9 ADC-time gap(s) in 6000 blocks.

## Next test
Record 60 s of the RAW input with effects and monitoring off and nothing playing, then repeat with another USB port / cable and in another driver (WASAPI exclusive, ASIO). Clicks at the same rate in every engine mode point at the interface or its driver.

## Numbers
- Input: 20261112_231042_6test_03 (folder), 20.0 s at 48000 Hz, channel 0 of 1, block size 160.
- Clicks: 3069 (9207.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-121.8 dBFS). Noise floor -15.2 dBFS (no quiet parts, not meaningful).
- Position in the block: 3069 events, preferred offset 88.1 of 160, R=0.03, p=0.0334, clustered=no.
- Blocks: 6000 total, 0 late, 0 with status flags, 9 ADC-time gaps; 10 of 3069 events near one (chance 0.4%, p=0.8536).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 12435.8 | 0.325 | 22 | 3730 | 116 | 1235.75 | high |
| 02 | click | 12417.9 | 0.280 | 20 | 3725 | 59 | 1217.896 | high |
| 03 | click | 18156.8 | 0.285 | 21 | 5447 | 7 | 183.479 | high |
| 04 | click | 15867.9 | 0.326 | 21 | 4760 | 57 | 585.479 | high |
| 05 | click | 6891.9 | 0.287 | 19 | 2067 | 91 | 2821.896 | high |
| 06 | click | 5925.8 | 0.303 | 23 | 1777 | 119 | 1855.812 | high |
| 07 | click | 4374.9 | 0.326 | 21 | 1312 | 73 | 304.854 | high |
| 08 | click | 19671.8 | 0.252 | 20 | 5901 | 87 | 1698.479 | high |
| 09 | click | 18663.9 | 0.316 | 20 | 5599 | 25 | 690.521 | high |
| 10 | click | 19665.9 | 0.299 | 21 | 5899 | 121 | 1692.521 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20000 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): ok.
- excerpts/event_NN.wav: +/- 1 s around the worst events (10 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
