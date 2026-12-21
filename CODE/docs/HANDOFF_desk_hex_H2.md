# Desk Hex H2: 6-channel stream and routing (21 Dec 2026)

Changed: `stream_config.py` (6 accepted, ladder 6 -> 2), `settings_store.py`, `audio_settings_panel.py`
("6 (hex)"), `output_router.py` (`route_hex`, `dh_column_map`), new `tests/test_hex_stream.py` (12 tests).

Also changed, outside the H2 file list (needed, otherwise the router was never called and quad
would have written to Center / LFE):
- `audio_engine.py`: 6-column streams use `route_hex` (no Casio swap); 6-channel log lines.
- `quad_mixer.py`: `quad_reason` refuses a 6-channel stream. Other channel counts unchanged.

Tests (sandbox, Linux, tkinter + soundfile + h5py installed, virtual display):
before 1058 ran, 1 failure (`test_panel_public_names_still_exist`, old: `out_channels` missing from
its list). After: 1070 ran, the same failure plus one timing benchmark
(`test_the_same_with_the_master_fx_rack_busy`, 53 % vs limit 50 % in the full run; passed 3 of 3 alone).
Six mutations (ladder, map direction, column clearing, engine call, quad guard, saved setting) are caught.

Not tested: real sound card, Windows 5.1, real jacks, the panel by eye (built on a virtual display only).

What works on a 6-channel stream now: the stereo mix, monitors, F12 and calibration on FL and FR,
placed by `dh_column_map`. Center, LFE and rear jacks are silent until H6b.

For H3: the current quad speaker tests (T1 .. T10) on a 6-channel stream write quad logical columns
0..3, which hex reads as FL FR SL SR, so the "rear" beeps come from the side pair and no warning
says so. `set_speaker_test` in `audio_engine.py` (not in the H3 file list) still assumes quad ids.
Use `run_hex_test.bat` until H3.

PC check (optional, later): Output channels "6 (hex)", mount; the log should show `6ch`. Play a
track: only FL and FR should sound.

Next: H3.
