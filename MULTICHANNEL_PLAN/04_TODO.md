# 04. TODO checklist

Last updated 21 Dec 2026.

## Hardware (you)
- [ ] Windows 5.1 speaker test on the onboard card (5 speakers + powered sub on the ".1")
- [ ] Order one real 8-channel USB adapter (CM6206 class, about Rs 6-7k); check the listing has separate front / surround / rear / centre-bass jacks and a stated chipset
- [ ] Order two plain stereo USB dongles from different sellers (UAC 1.0, 3.5 mm, 48 kHz, no "virtual surround"), about Rs 400-500 each
- [ ] Finish pending real-hardware QA rows: M43, M45 (screens), M46 to M48 (live quad playback), M49, M50 (phone probes)

## Code (next sessions)
- [ ] Write the two-device drift-measurement script (new tool, reuse `tools/speaker_probe.py` pieces; no engine changes)
- [ ] Decide the LFE / subwoofer rule
- [ ] Generalise the live renderer from 4 to N speakers in phases (stream_config, settings_store, LiveSpeakerRenderer, QuadMixer, output router, master FX, linked limiter, speaker tests, probe tool)
- [ ] Add live layout presets 5.1, 5.1.2, 7.1, 7.1.2, 7.1.4
- [ ] Keep all golden tests bit-exact (`tests/golden/*.npz`)
- [ ] Later, only if the drift experiment says it is feasible: second-device stream with adaptive resampling
- [ ] Phase F: docs and release (fix stale "2.0" version labels in `version.py` and `README.md`)

## Project and positioning
- [ ] Use the description: "A real-time, object-based spatial audio looper that renders moving 3D sound sources to any user-defined speaker layout, with built-in calibration for real, imperfect speakers."
- [ ] Never use the names Dolby or Atmos for our engine; check patents and prior art before any public novelty claim
- [ ] Validate niches (live and installation work, music production, education, headphone / laptop 3D for creators, home enthusiasts)
- [ ] Re-check prices before buying anything (they vary by seller and date)
