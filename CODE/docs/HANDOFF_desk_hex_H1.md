# Desk Hex H1: speaker set, preset, settings (21 Dec 2026)

Changed: new `speaker_sets.py`, `tests/test_desk_hex.py`; `spatial_layout.py` (preset `desk_hex`, hex keys saved in layout files); `spatial_params.py` (group `Desk Hex`).

Decision: `dh_column_map` is an enum of the 720 permutations of "012345" (the registry has no list type). Digit i = column of logical speaker i. H2 reads it.

Tests (sandbox, no tkinter): 1050 ran, 19 errors and 170 skipped; the same error lines as before the change. New tests: 5 pass. Mutation (SL angle -90 -> -80) is caught.

Not tested: anything on the PC, any screen (preset list, settings dialog with the 720-item column map), real audio. No audio routing yet: choosing the preset does not give 6-speaker sound until H6b.

Next: H2.
