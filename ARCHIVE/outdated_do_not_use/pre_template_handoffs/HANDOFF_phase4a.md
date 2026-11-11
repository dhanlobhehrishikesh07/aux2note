# HANDOFF after Phase 4a (Live Looper Pro v2.0 plan)

Status: 4a DONE in code and tests. Phase 4b (settings panel + settings.json) NOT started.
Files changed: audio_engine.py (telemetry hook, cpu_load, pa_cpu_load, no logging in callback), app.py (LOAD graph, status line, dropout log lines), CHANGELOG.md
New files: telemetry.py, tests/test_phase4a.py (13 tests), HANDOFF_phase4a.md
Tests: 86 run, 86 passed (needs `pip install soundfile`). Command: python -m unittest discover -s tests -t . -v
tkinter is not available in the sandbox: the new GUI code was checked with a mocked Tk (graph drawing, dropout log lines), not a real window.

GUI checks the user must do on the PC:
 1. python -m unittest discover -s tests -t . -v  -> expect OK (86 tests)
 2. python main.py, press MOUNT: under the meters you see a LOAD graph and a line like
    "WASAPI EXCL 48000/64 | RTT 15.2 ms (reported) | CPU 5% | xruns 0 | peak 0.00"
 3. Press PLAY with a few tracks and effects: the graph bars move, CPU % changes, text stays green.
 4. Start a heavy app (or turn many effects on at block 64): CPU turns red above 70 %; if the card drops audio, a WARN "dropout(s)" line appears in the log and xruns goes up.
 5. UNMOUNT: line shows "engine not mounted", graph empties.
 (Phase 1/2/3 PC checks from earlier handoffs are still open if you have not done them.)

Known issues / notes:
- "RTT" is still the PortAudio *reported* latency (known wrong by several ms). Measured RTT comes in Phase 5.
- Average CPU is a smoothed value (about the last 20 blocks); worst case is in telemetry.peak_load() and the graph.
- Plan item 4 (status line) and 5 (graph) done; items 3 (panel), 6 (settings.json), 7 (project `audio` section), and the GUI smoke test are 4b.

Decisions made:
- Status text lives in a pure function (telemetry.format_status) so it is testable without Tk.
- Detailed line sits beside the load graph; the top transport label only shows RUNNING/IDLE + state.

Next phase (4b: audio settings panel + settings_store.py + project `audio` section + record-offset field) needs: audio_engine.py, app.py, project_io.py, stream_config.py, telemetry.py, tests/fake_stream.py, this handoff.
Tokens used: about 45k
