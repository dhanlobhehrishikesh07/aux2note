# Test baseline (v077, cloud Linux, 22 Dec 2026)

`python -m unittest discover -s tests` from CODE. No tkinter here, so many UI tests skip or error. Re-run and update on your PC.

Result:
```
Ran 1117 tests in 128.089s
FAILED (failures=8, errors=20, skipped=173)
```
Failing by name:
```
ERROR: test_individual_speaker_buttons_cover_6_1_2
ERROR: test_capture_folder_name_and_uniqueness
ERROR: test_evidence_and_counts_text
ERROR: test_list_captures_reads_meta_and_skips_other_folders
ERROR: test_safe_label_keeps_only_safe_characters
ERROR: test_tone_buffer_is_one_second_and_loops_without_a_click
ERROR: test_does_not_snap_beyond_threshold
ERROR: test_drag_and_nudge_never_go_below_zero
ERROR: test_fine_drag_is_ten_times_slower
ERROR: test_info_reports_the_target
ERROR: test_never_returns_a_negative_offset
ERROR: test_picks_the_closest_candidate
ERROR: test_readout_text_has_seconds_and_ms
ERROR: test_snaps_clip_end_to_a_candidate
ERROR: test_snaps_clip_start_to_a_candidate_within_threshold
ERROR: test_columns_past_the_end_and_empty_input
ERROR: test_matches_naive_min_max_per_column
ERROR: test_ui_theme_range_matches_settings_range
ERROR: test_tab_layout_module_and_camera_projection
ERROR: test_spatial_phase9 (unittest.loader._FailedTest.test_spatial_phase9)
FAIL: test_mutation_ignoring_the_output_mode_is_caught
FAIL: test_every_non_quad_case_equals_the_d1b_engine_exactly (case='stereo_headphones')
FAIL: test_every_non_quad_case_equals_the_d1b_engine_exactly (case='four_ch_headphones')
FAIL: test_every_non_quad_case_equals_the_d1b_engine_exactly (case='stereo_multi_legacy')
FAIL: test_every_non_quad_case_equals_the_d1b_engine_exactly (case='four_ch_multi_stereo_layout')
FAIL: test_every_non_quad_case_equals_the_d1b_engine_exactly (case='stereo_speakers_xtc')
FAIL: test_100_tracks_through_the_real_callback_stay_under_half_the_block_time
FAIL: test_the_same_with_the_master_fx_rack_busy
```
The stereo bit-exact cases differ by about 1e-8 here: likely float rounding in this environment's libraries, not confirmed.
The two "100 tracks" timing tests depend on machine load: they passed in an earlier run today and failed in this one.
