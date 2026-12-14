# Handoff: v057 laptop crosstalk cancellation

## Use it
Spatial tab, Parameter Registry, XTC group: keep XTC Design = laptop and enter your measured
Laptop Speaker Spacing and Listening Distance. Output mode must be laptop / stereo speakers,
the track must be 3D-enabled, and the panner must not be `legacy` (old v1 projects load as
`legacy`, where the canceller does not run).
Turn off Windows audio enhancements and vendor surround effects when playing exported files.

## Changed
spatial_binaural.py, spatial_params.py, audio_engine.py, spatial_pipeline.py, tab_layout.py,
tests/test_xtc_laptop.py, CHANGELOG.md

## Model results (28 cm spacing, 50 cm distance; simulation, not a measurement of the laptop)
| | classic | laptop |
|---|---|---|
| separation 300 Hz-1 kHz | 23.9 dB | about 33 dB |
| separation 1-3 kHz | 24.1 dB | about 44 dB |
| separation 3-8 kHz | 18.2 dB | about 20 dB |
| head moved 2 cm (300 Hz-6 kHz) | 7.9 dB | about 9.6 dB |
| head moved 5 cm | 1.9 dB | about 2.8 dB |
| worst-case boost | 7.1 dB | 5.7 dB |

## Limits and open items
- The speaker spacing is not measured yet.
- Table reflections, the real speaker response and the downward-firing placement are not modelled.
- The sweet spot is narrow: keep your head centred.
- Not listened to on the laptop yet.
