# Changelog

## v1.1 — Production / UX pass

### Bugs fixed (confirmed with automated regression tests, see below)

1. **Recording data-loss on arm/unarm.** Arming a different track (or
   un-arming one) while a track was mid-recording used to wipe the take
   with `track.recording = False` instead of committing it. Now every
   arm/unarm path routes through `Track.stop_recording()`, so the buffer is
   always saved first.
2. **Master bus effects were mostly decorative.** The compressor,
   distortion, delay and reverb on the Master FX rack were fully modeled,
   editable, and saved/loaded — but the realtime callback and the offline
   exporter only ever ran the EQ stage. Turning on master compression or
   reverb audibly did nothing. Both paths now run the full chain.
3. **Mounting the engine silently started playback.** `open_stream()` used
   to set `is_playing = True`, so the very first press of "PLAY" (which
   still read "PLAY") actually *stopped* the transport. Mounting now only
   starts the I/O stream; the transport stays stopped until you press PLAY.
4. **Solo was ignored on export.** The live engine correctly muted
   non-soloed tracks, but `render_mix()` (used by EXPORT MIX) always
   rendered every unmuted track regardless of solo, so a soloed preview
   never matched the exported file. Export now mirrors solo exactly.
5. **Timeline ruler stopped tracking scroll position.** `TimelineRuler` had
   no `scrollregion` configured, so calling `xview()` on it to keep it in
   sync with the waveform area was a silent no-op — scrolling right showed
   the wrong time markers and ruler-click-to-seek landed in the wrong spot.
6. **Per-track controls scrolled out of view.** Arm/mute/solo/FX/volume/pan
   used to live inside the same horizontally-scrolling strip as the
   waveform, so scrolling right on a long arrangement scrolled your mixing
   controls away too. Controls now live in a frozen header column that only
   scrolls vertically; the waveform area scrolls independently.
7. **FX sliders that appeared to do nothing.** Every effect except EQ starts
   disabled, and the only way to turn one on was a separate, easy-to-miss
   checkbox above the sliders — moving a knob and hearing nothing is the
   #1 "this feels broken" complaint for a rack like this. Touching any
   slider for an effect now auto-enables it (and ticks its checkbox).
8. **Stale checkboxes after arming.** Arming one track auto-unarms every
   other track in the engine, but the other tracks' ARM checkboxes stayed
   visually checked. Every track strip now re-syncs from the model whenever
   any track's state changes.
9. **Recording without pressing Play first recorded in isolation.** You
   could hit RECORD without PLAY; capture worked, but the playhead never
   advanced and existing tracks never played back, so overdubbing was
   impossible without a separate manual PLAY press first. `RECORD ARMED`
   now starts the transport automatically if it isn't already running.
10. **Duplicate FX windows.** Clicking `FX` on a track (or `MASTER FX`)
    twice used to spawn two separate windows editing the same effect state.
    Opening FX on a track/bus that's already open now just focuses the
    existing window.
11. **Race conditions on save / export.** `save_project()` and the export
    worker thread used to read `engine.tracks` directly while the realtime
    audio thread could be mutating it (adding a track, committing a
    recording). Both now take a locked snapshot first.

### New in this pass (production-readiness / usability)

- **REWIND** button + `Home` shortcut.
- **NEW PROJECT** button to start fresh without restarting the app.
- **Getting-started banner** spelling out the exact first-run click order
  (device → mount → add track → arm → record), dismissible.
- **Live numeric readouts** for each track's Volume/Pan sliders (previously
  no way to see the exact value).
- **Empty-state messaging**: "No tracks yet" placeholder in the timeline,
  and "Empty — ARM this track, then hit RECORD ARMED" on blank track
  waveforms, so a new user isn't looking at a blank canvas with no hint.
  The PLAY button also self-corrects if the transport starts/stops from
  something other than the button itself (e.g. auto-play on record).
- **Track count indicator** next to the level meters.
- **Keyboard shortcuts**: `Space` (Play/Stop), `R` (Record), `Home`
  (Rewind) — automatically disabled while typing in a track name field.
- Minor lint cleanup (unused `lfilter_zi` import).

### How this was verified

Per the request, the app was **not** run interactively in this environment
(no audio hardware / display here). Instead:

- Every module was syntax-checked (`py_compile`) and linted (`pyflakes`,
  clean).
- All engine, track, effects, and project I/O logic was exercised with a
  real `sounddevice`/`numpy`/`scipy`/`soundfile` install and a dedicated
  regression script covering each bug above (arm-mid-recording, master FX
  chain, solo-on-export, rewind, save/load round-trip with effect state,
  new-project/snapshotting) — all passing.
- The GUI modules (`app.py`, `waveform_widget.py`, `fx_dialog.py`) were
  statically checked for structural consistency (every referenced method
  has a matching definition) since a live Tk session isn't meaningful
  without a real display or audio device on your end.

You should still do a quick smoke test on your machine (mount a device,
add a track, record a few seconds, export) before relying on it live.
