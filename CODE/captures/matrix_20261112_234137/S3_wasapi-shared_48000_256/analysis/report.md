# Verdict: electrical (confidence medium)

Most likely: electrical (confidence medium). 50 Hz hum with 4 distinct harmonic(s), strongest -81.2 dBFS.

## Evidence
- 50 Hz hum with 4 distinct harmonic(s), strongest -81.2 dBFS.
- Note: 0 late block(s), 0 with PortAudio status flags, 13 ADC-time gap(s) in 3765 blocks.

## Next test
Run the interface from a different USB port or a powered hub, unplug other devices (laptop charger, monitors), use balanced cables, and record 30 s of silence again. Note whether the hum level or the DC offset changes.

## Numbers
- Input: S3_wasapi-shared_48000_256 (folder), 20.1 s at 48000 Hz, channel 0 of 1, block size 256.
- Clicks: 2 (6.0 per minute). Dropouts: 0. Clipped runs: 0.
- DC offset -0.0000 (-97.0 dBFS). Noise floor -35.1 dBFS (no quiet parts, not meaningful).
- Hum: 50 Hz, 4 distinct harmonic(s), strongest -81.2 dBFS.
- Position in the block: 2 events, preferred offset 137.0 of 256, R=0.92, p=0.1955, clustered=no.
- Blocks: 3765 total, 0 late, 0 with status flags, 13 ADC-time gaps; 0 of 2 events near one (chance 1.0%, p=1.0000).

## Worst events (full list in events.csv)
| # | type | t_ms | amplitude | width | block | offset | near engine event ms | conf |
|---|---|---|---|---|---|---|---|---|
| 01 | click | 45.9 | 0.011 | 4 | 8 | 153 | 172.812 | high |
| 02 | click | 55.9 | 0.009 | 4 | 10 | 121 | 162.812 | high |

## Files
- events.csv: every event (type, start_sample, t_ms, amplitude, width_samples, hf_db, block_index, offset_in_block, nearest_engine_event_ms, confidence).
- ms.csv.gz: 20080 rows, one per 1 ms of audio (column list in crackle_report.py docstring).
- report.png and event_NN.png (the worst 10 events, +/- 20 ms): skipped.
- excerpts/event_NN.wav: +/- 1 s around the worst events (2 kept).
- analysis_pack.zip: everything above, limit 20.0 MB.

## Limits
- Pictures: skipped (--no-png).
- Judged from numbers (samples, spectra, timing), not from listening. These are hypotheses, not proof.
