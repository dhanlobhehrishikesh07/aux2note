# Live Looper Pro

A full multi-track live looper / mini DAW. No forced "master loop" — every
track is an independent clip you can record, import, drag along a shared
timeline, loop on its own, mix, EQ, and effect however you want.

> **v1.1 — production/UX pass.** This revision fixes several bugs that made
> the app feel broken and adds a handful of quality-of-life features. See
> [`CHANGELOG.md`](CHANGELOG.md) for the full list.

## 1. Install

```bash
pip install -r requirements.txt
```

Notes:
- `sounddevice` needs the PortAudio runtime. On Windows/macOS the pip wheel
  bundles it. On Linux, if you get "PortAudio library not found":
  `sudo apt-get install libportaudio2`
- `lameenc` gives you direct MP3 export with **no external ffmpeg needed**.
  If it's missing, MP3 export automatically falls back to WAV and tells you
  in the log.

## 2. Run

```bash
python main.py
```

## 3. How it works

**On startup** — the log console automatically runs a full driver/device
inventory: every audio device the OS exposes, its driver (WASAPI, CoreAudio,
ASIO, ALSA, etc.), input/output channel counts, and default sample rate,
with the OS default input/output flagged. The input/output dropdowns in
panel [1] are populated from this same scan.

**[1] Hardware panel** — pick your input (mic/instrument interface) and
output device, then "MOUNT AUDIO ENGINE".

**[2] Transport bar**
- `PLAY` / `STOP` — moves the shared playhead across the timeline.
- `REWIND` — jumps the playhead back to the start (or loop start).
- `RECORD ARMED` — records into every track whose `ARM` checkbox is on,
  starting exactly at the current playhead so it lines up automatically.
  This also starts the transport automatically if it wasn't already
  rolling, so any previously recorded tracks play back while you overdub.
- `+ ADD TRACK` — creates a new empty track strip, ready to arm & record.
- `IMPORT AUDIO` — load a wav/mp3/flac/ogg/aiff file in as its own track.
- `EXPORT MIX` — renders everything down to a single MP3 or WAV file.
- `MASTER FX` — the same 5-stage rack (EQ/Comp/Distortion/Delay/Reverb) as
  a track, but applied to the final stereo mix.
- `NEW PROJECT` — clears every track and resets the transport (confirms
  first if you have unsaved recorded audio).
- `SAVE PROJECT` / `OPEN PROJECT` — full project state, re-editable later.
- `ZOOM -/+` — timeline zoom.
- The green checkbox at the bottom of this bar — **"LOOP ARRANGEMENT"** —
  is the one master on/off switch for whether the whole timeline repeats
  once it reaches the end. This is independent of each track's own
  **"LOOP CLIP"** checkbox (see below), so you have full freedom: loop
  individual clips, loop the whole song, or neither.
- **"INPUT LOOPBACK"** (blue checkbox) — always route the raw live input
  straight through to the output, whether or not any track is armed. Use
  this to hear your instrument/mic at all times.
- **"OUTPUT LOOPBACK"** (orange checkbox) — while a track is recording,
  blend everything currently playing back into the audio that gets
  captured, so the new take bakes in what you already hear (classic
  analog-style overdub). Leave it off for clean, independent multitrack
  recording where every track stays separately editable.
- A small **IN / OUT level meter** underneath shows live input and final
  master output loudness (green → amber → red as it approaches clipping).

**[3] Track timeline** — each row is a draggable waveform strip, just like
in a normal audio editor:
- Click-drag the waveform itself to slide the clip earlier/later and line
  it up against the other tracks.
- `ARM` — selects this track to receive the next recording.
- `MUTE` / `SOLO` — standard mixing controls.
- `LOOP CLIP` — this track's own clip repeats indefinitely regardless of
  what any other track is doing.
- `VOL` / `PAN` sliders — per-track intensity/volume and stereo placement.
- `FX` button — opens the full effects rack for that track:
  - **5-band Equalizer** (low shelf, 3 mid peaking bands, high shelf) —
    the "total equalizer setting."
  - **Compressor** (threshold, ratio, attack, release, makeup gain)
  - **Distortion / saturation** (drive, mix)
  - **Delay / Echo** (time, feedback, mix)
  - **Reverb** (room size, damping, mix)
- `X` — removes the track.

**[4] Log console** — diagnostics, errors, confirmations.

## 4. File formats

- **Project files (`.llproj`)** — a zip bundle of a `project.json`
  (positions, volumes, pans, loop flags, all effect parameters) plus one
  lossless WAV per track. Fully re-editable: reopen it and every knob,
  slider, and clip position comes back exactly as you left it.
- **Export (`EXPORT MIX`)** — a final, non-editable mixdown of everything
  currently in the project, in `.mp3` (compressed, portable — good for
  sharing/listening) or `.wav` (uncompressed).

## 5. Project layout

```
main.py              entry point
app.py                main window / UI wiring
audio_engine.py        real-time engine: device I/O, transport, mixing
track.py                one independent track/clip
effects.py              EQ, compressor, distortion, delay, reverb DSP
waveform_widget.py      timeline ruler + draggable waveform strips
fx_dialog.py             per-track effects rack window
project_io.py            save/load .llproj, offline mixdown, WAV/MP3 export
```

## 6. Keyboard shortcuts

- `Space` — Play / Stop
- `R` — Record armed tracks / stop recording
- `Home` — Rewind to start

(Disabled automatically while you're typing in a track name field.)

## 7. Known limitations

- The DSP is pure Python/NumPy/SciPy. With very small buffer sizes and many
  tracks with several effects each enabled, you may hear crackling on
  slower machines — raise `block_size` in `AudioEngine(...)` inside
  `main.py`/`app.py` if that happens.
- Recording and a track's own "LOOP CLIP" are mutually exclusive at the
  same time by design — record first, then flip LOOP CLIP on afterward.


## Running the tests (no sound card needed)

    python -m unittest discover -s tests -t . -v

or, if you installed pytest (`pip install -r requirements-dev.txt`):

    python -m pytest -q

Save/load tests are skipped automatically if `soundfile` is not installed.
`tools/golden.py` writes the DSP reference file used by `tests/test_golden.py`.
