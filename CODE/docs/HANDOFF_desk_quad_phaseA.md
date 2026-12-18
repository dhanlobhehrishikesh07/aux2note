# Handoff: Desk Quad Phase A (geometry, presets, settings, Layout tab controls)

Date: 18 Dec 2026. Based on: v057 + Desk Quad plan Rev 2. Next: Phase B (speaker test generator).
Plan: `DESK_QUAD_PLAN.md`. Work board: `HANDOFF_desk_quad_plan.md`.

## What was built

| Item | Where |
|---|---|
| Geometry (`DeskQuadGeometry`), `build_desk_quad_layout`, `make_desk_quad_preset`, azimuth and S_f formulas | new `desk_quad.py` |
| `casio_column_map(orientation)`: (0,1,2,3) or (0,1,3,2) | `desk_quad.py` |
| `quad_group_gains_db(common, altec, ctk)` -> (front_db, rear_db), `db_to_gain`, `quad_level_gains(params)` | `desk_quad.py` |
| Warnings: Casio spacing unmeasured, rear closer than 0.30 m, front half-angle above 45 deg, front/rear height mismatch above 30 cm, Altec spacing above cable | `desk_quad.desk_quad_warnings` |
| Measurement sheet loader (cm, null skipped, levels_db) | `desk_quad.measurements_to_params`, `load_measurements_file` |
| Presets `desk_quad_rect`, `desk_quad_wide`, `desk_quad_close`, `desk_quad_custom` | `spatial_layout.py` (`LAYOUT_PRESETS`, `make_preset_layout`) |
| Registry group `Desk Quad`, 13 settings | `spatial_params.py` |
| Layout JSON carries the new settings (old files load with defaults) | `spatial_layout.layout_to_dict` |
| Layout tab: Desk Quad fields, three level sliders, readout, Reset levels, Swap Casio L/R, Load measurements, desk quad warnings, rebuild on geometry change | `tab_layout.py` |
| 38 tests | `tests/test_desk_quad.py` |

Registry keys: `dq_front_spacing_cm`, `dq_front_distance_cm`, `dq_front_height_cm`, `dq_rear_spacing_cm`, `dq_rear_distance_cm`, `dq_rear_height_cm`, `dq_ear_height_cm`, `dq_altec_cable_cm`, `casio_orientation`, `casio_spacing_measured`, `quad_level_common_db` (-60..0, default 0), `quad_level_altec_db` (-40..0, default -4.8), `quad_level_ctk_db` (-40..0, default 0).

## Results

- Plan section 11 is reproduced exactly (Rectangle, Wide Front, Close Rear: distances, azimuths, delays, trims).
- `tests/test_desk_quad.py`: 38 tests OK.
- Full suite: same failures before and after (this sandbox has no tkinter and no h5py: 20 errors, 164 skipped); no new failures; golden test OK.
- **Not run:** the Layout tab changes were only compile- and pyflakes-checked, because there is no tkinter here. Please check them on your PC (QA row M43).

## Decisions made while building

- Rectangle with equal heights gives zero delay and equal trims (not 0 dB): the 1/r law lowers all four by the same amount. Plan wording fixed.
- The layout never swaps channels. The swap belongs to the output router in Phase C.
- All three sliders stop at 0 dB (no boost); Altec starts at -4.8 dB (power-ratio estimate).
- Presets leave delay and level trims to the Layout tab's auto-alignment, like the other presets.
- Front pair is symmetric (one spacing, one distance). Separate left and right Altec positions (M2 / M3) are averaged when a measurement sheet is loaded.

## Still open

- Casio orientation answer (keys or back panel toward you): default `back_panel_to_listener`.
- Sliders and orientation are stored only; they take effect in Phases C (router) and D (renderer).

## Start prompt for the next session (attach the latest project zip)

`Start Desk Quad Phase B: speaker_test.py and MultiChannelTestSignal with set_speaker_test (T1 identify, T2 solo, T3 pairs, T4 level pink noise, T6 polarity, T7 circle). Tests: only the target column is non-zero.`
