# Pipeline code (exactly the scripts used to build RealSymphony_Orchestra72.llproj)

## Before running: fix 3 hard-coded paths (search/replace in all files)
- `/home/claude/p2/aux2note/CODE`  and  `/home/claude/p/aux2note/CODE`  -> the folder `aux2note/CODE` of YOUR project (needs project_io.py, track.py, effects.py, spatial_*.py, tests/fake_stream.py)
- `/home/claude/arr/`  -> the folder where you put these scripts (stems are cached there in stems/, stems_vsco/, stems_real2/)
- `/mnt/user-data/uploads/janam-...mid` in analysis.py -> your MIDI file
- sample libraries are expected at /tmp/vsco/, /tmp/vsco2/, /tmp/vcsl/, /tmp/sso/, /tmp/tj/ (see the handoff prompt for the git sparse-checkout folders)

## Python packages:  numpy scipy mido soundfile sf2utils pyloudnorm lameenc matplotlib      System:  fluidsynth + fluid-soundfont-gm (apt)

## Order
1. analysis.py            MIDI -> notes, key, 6-beat chord blocks (module; run to print the chords)
2. synth.py               my own synthesizer (fallback voices + percussion)
3. build.py               melody/part helpers, level smoothing (smooth/lv), legato + portamento, ritardando time-warp TW, render()
4. build51.py build108.py build141.py build_final.py build208.py
                          the instrument PARTS (events) layer by layer: 21 -> 51 -> 108 -> 141 -> 208; build_final.py adds the section-change decorations
5. realsynth.py real_map.py stems_stage.py      FluidR3 (General MIDI SoundFont) renderer + mapping -> stems/*.npy (one 48 kHz mono float32 stem per instrument)
6. vsco_sampler.py vsco_stage.py                 VSCO 2 CE real-recording sampler + mapping -> stems_vsco/*.npy
7. lib_sampler.py real2_stage.py extras_stage.py VCSL + Sonatina + tonejs samplers (pitched banks + one-shot percussion) -> stems_real2/*.npy
8. assemble.py (seating table seat(), SPECIAL orbit modes), assemble_hq.py (motion paths build_path, scene), assemble_ultimate.py (EQ/compressor per group, master chain, ordering/colours),
   assemble_final72.py  (the 72-track selection from final72.json, real-orchestra balance, timing spread)  ->  python assemble_final72.py out.llproj
9. slice_render.py        binaural render in slices (overlap + cross-fade) with master chain;  bed_slice.py / bed_run.py: 7.1.4 + Ambisonic masters
10. minimal_llproj_example.py   the smallest working .llproj writer (start here to understand the format)
