# Changelog

One short entry for each documented version. Newest first on `main`. The full notes hold the detail, proof level and what was not checked.

The history was rebuilt from saved folders. It is not an original Git record. Dates come from the notes (folder or file dates).

Story: [docs/JOURNEY.md](docs/JOURNEY.md) · Problems: [docs/KNOWN_ISSUES.md](docs/KNOWN_ISSUES.md) · Risk colours: [template rules](docs/governance/VERSION_TEMPLATE.md#rules)

# Main line

## M58 · Fewer overruns by running more in C
2026-12-25 · Performance · Fixed · Added · Risk 🟡 · [full note](docs/versions/M58.md)

Separator masks and direction maths move to C, clock sync ignores overrun spikes, and the AI tab redraws less.

## M57 · Ten models, delay alignment and saved AI settings
2026-12-25 · Fixed · Added · Changed · Risk 🔴 · [full note](docs/versions/M57.md)

Direction analysis is time-aligned with the audio so front voices stay in front; four-band steering and settings restore are added.

## M56 · Seven models, three objects, cinema bass and room
2026-12-24 · Added · Changed · Risk 🔴 · [full note](docs/versions/M56.md)

Adds a third moving object, a synthesised low octave for the sub, an 8-channel room reverb and an optional auto level.

## M55 · Model 5 thread and better rear and height placement
2026-12-24 · Added · Changed · Performance · Risk 🔴 · [full note](docs/versions/M55.md)

Direction analysis moves to its own thread and uses 24 direction templates, with new Rear and Height sliders.

## M54 · 360 degree object engine and 521-class sound model
2026-12-24 · Added · Risk 🔴 · [full note](docs/versions/M54.md)

Sound direction is estimated and moved around all 8 speakers, and an optional model names the sounds.

## M53 · Tone, dereverb and sync upgrade
2026-12-24 · Changed · Fixed · Risk 🔴 · [full note](docs/versions/M53.md)

The overhead and surround tone is re-voiced, dereverb is rebuilt, and AI vocals are about 3 dB louder.

## M52 · Worker without CPU spikes and self-healing sync
2026-12-24 · Fixed · Changed · Performance · Risk 🔴 · [full note](docs/versions/M52.md)

The built-in separator runs in a thread, and the two-clock sync can recover after a stall.

## M51 · Audit fixes, USB drop protection, Setup and AI Live tabs
2026-12-24 · Added · Changed · Fixed · Risk 🔴 · [full note](docs/versions/M51.md)

Sixteen audit fixes, a softer reaction to USB stalls, and two new tabs (Setup and AI Live).

## M50 · Native speed-up and live AI routing
2026-12-23 · Added · Changed · Fixed · Performance · Risk 🔴 · [full note](docs/versions/M50.md)

Parts of the sound processing move to C, an optional AI layer is added, and the sub alignment changes.

## M49 · Imported songs keep left and right
2026-12-23 · Fixed · Changed · Risk 🟡 · [full note](docs/versions/M49.md)

Imported stereo files are stored in stereo and a changed upmixer uses both sides.

## M48 · Live PC audio and a 6.1.2 upmixer
2026-12-23 · Added · Risk 🔴 · [full note](docs/versions/M48.md)

Sound from the computer can be captured live and spread over eight speakers.

## M47 · Screen audit and settings fixes
2026-12-23 · Fixed · Added · Risk 🟡 · [full note](docs/versions/M47.md)

Mounting no longer wipes the saved 6.1.2 USB settings, and the screens show the 6.1.2 controls.

## M46 · Full 6.1.2 integration
2026-12-22 · Added · Changed · Fixed · Risk 🔴 · [full note](docs/versions/M46.md)

The eight-speaker (6.1.2) layout is wired through the engine, USB output, export and screens.

## M45 · Rear left and right swapped; 6.1.2 plan
2026-12-22 · Fixed · Added · Risk 🔴 · [full note](docs/versions/M45.md)

The default map swaps the two rear columns, and a phase plan for 6.1.2 is added.

## M44 · 6.0 wiring default: pink, green, blue
2026-12-22 · Changed · Risk 🔴 · [full note](docs/versions/M44.md)

The default column map now matches front on pink, side on green and rear on blue.

## M43 · Drift summary function
2026-12-22 · Added · Risk 🟢 · [full note](docs/versions/M43.md)

Adds a function that summarises clock drift between the two devices, and changes one label.

## M42 · 6.1.2 test bar in the Audio tab (not shown by the app)
2026-12-22 · Changed · Risk 🟡 · [full note](docs/versions/M42.md)

New Audio tab code with dongle and speaker test buttons, but the app loads the old tab instead.

## M41 · 6.1.2: two height speakers and a sub through a second USB device
2026-12-22 · Added · Risk 🔴 · [full note](docs/versions/M41.md)

The engine can render eight speakers and send the extra two to a USB dongle.

## M40 · Output-only mode and speed and drift fixes
2026-12-22 · Added · Fixed · Risk 🔴 · [full note](docs/versions/M40.md)

You can play without any input device, and wrong playback speed is guarded against.

## M39 · Desk Hex H1 to H8: music on six speakers
2026-12-21 · Added · Changed · Risk 🔴 · [full note](docs/versions/M39.md)

Tracks now play on six speakers, with level sliders, speaker tests and an offline reference.

## M38 · Desk Hex H2: a six-channel output stream
2026-12-21 · Added · Changed · Risk 🔴 · [full note](docs/versions/M38.md)

The app can open 6 output channels, but the mix still plays on front left and right only.

## M37 · Desk Hex H1: preset and settings
2026-12-21 · Added · Risk 🟡 · [full note](docs/versions/M37.md)

A six-speaker layout preset and its settings appear; there is no six-channel sound yet.

## M36 · Desk Hex begins: six-speaker test tool
2026-12-21 · Added · Experiment · Risk 🟡 · [full note](docs/versions/M36.md)

A separate tool pans and tests six speakers on the PC's 5.1 jacks; the app itself is unchanged.

## M35 · Desk Quad phase E: phone calibration tool
2026-12-18 to 2026-12-19 · Added · Risk 🔴 · [full note](docs/versions/M35.md)

A command-line tool measures speaker delay and level from a phone recording and can write them to a layout file.

## M34 · Desk Quad phase D3: live level sliders
2026-12-18 · Added · Changed · Risk 🔴 · [full note](docs/versions/M34.md)

Three sliders (CTK, Altec, Common) now change the speaker levels while playing; the front pair starts 4.8 dB lower.

## M33 · Desk Quad phase D2b: effects and limiter for four channels
2026-12-18 · Added · Changed · Fixed · Risk 🔴 · [full note](docs/versions/M33.md)

Master effects work in quad mode, one limiter covers all four speakers, and mode switches fade briefly.

## M32 · Desk Quad phase D2a: music on four speakers
2026-12-18 · Added · Changed · Risk 🔴 · [full note](docs/versions/M32.md)

With the right setup, tracks now play from all four speakers.

## M31 · Desk Quad phase D1b: live renderer core
2026-12-18 · Added · Performance · Risk 🟢 · [full note](docs/versions/M31.md)

A real-time four-speaker renderer is written and tested, but not yet connected to the engine.

## M30 · Desk Quad phase D1a: offline four-speaker reference
2026-12-18 · Added · Risk 🟢 · [full note](docs/versions/M30.md)

A four-speaker renderer for files (no button), with a second independent implementation to check it.

## M29 · Desk Quad phase C: four-channel output
2026-12-18 · Added · Changed · Risk 🔴 · [full note](docs/versions/M29.md)

The app can open a four-channel stream; music still plays on the front pair only.

## M28 · Desk Quad phase B: speaker test signals
2026-12-18 · Added · Risk 🔴 · [full note](docs/versions/M28.md)

Ten test signals for four speakers, with a command-line player.

## M27 · Desk Quad phase A: geometry and presets
2026-12-18 · Added · Risk 🟡 · [full note](docs/versions/M27.md)

Describes the Altec front and Casio rear speaker setup, with four presets and level settings.

## M26 · Laptop crosstalk cancellation design
2026-12-14 · Changed · Risk 🟡 · [full note](docs/versions/M26.md)

A new default cancellation filter tuned from measured laptop speaker spacing and distance.

## M25 · Fix for the frozen Layout tab, background work and native code
2026-12-01 to 12-05 · Fixed, Performance · Risk 🔴 · [full note](docs/versions/M25.md)

The app no longer loops at start; slow screen work moves to background threads, with optional C code.

## M24 · Export finishing tools and parameter screen
2026-12-01 · Added · Risk 🟡 · [full note](docs/versions/M24.md)

Adds a true-peak limiter and room-free option to export, higher-order AmbiX, and a screen for all spatial settings.

## M23 · Head tracking in the live engine
2026-12-01 · Added · Risk 🟡 · [full note](docs/versions/M23.md)

Live 3D tracks can turn with a head orientation; other phase 8 tools were added as code but are not connected.

## M22 · Calibration and bass management
2026-12-01 · Added · Risk 🟡 · [full note](docs/versions/M22.md)

A calibration module and a Small speaker option that moves bass to the LFE channel in surround export.

## M21 · Room model: real room and virtual room
2026-12-01 · Added · Risk 🟡 · [full note](docs/versions/M21.md)

A room module with materials, reverb time, reflections and an 8-line reverb tail for the virtual room.

## M20 · Source behaviour: direction, closeness, blocking and new motions
2026-12-01 · Added · Risk 🟡 · [full note](docs/versions/M20.md)

Sources can face a direction, be blocked by walls, boost bass when close, and move in new ways.

## M19 · Spatial v3 phases 0 to 4 and the Layout tab
2026-12-01 · Added · Risk 🔴 · [full note](docs/versions/M19.md)

A new 3D audio core (scene, speaker layout, panning, Doppler, binaural) and a seventh tab to place speakers and listener.

## M18 · Faster playback for very large track counts
30 Nov 2026 (folder 13:38, M18a) · Performance · Changed · Risk 🔴 · [full note](docs/versions/M18.md)

3D tracks are mixed in batches, and from 12 tracks a background thread prepares audio ahead.

## M17 · 3D stage tab, 3D sound and multi-format export
30 Nov 2026 (folders 12:35 and 19:04) · Added · Changed · Risk 🔴 · [full note](docs/versions/M17.md)

Tracks can be placed and moved around the listener, and EXPORT MIX now opens a 3D export window.

## M16 · Renamed Aux2Note, with a write-up and figures
17 Nov 2026, 13:29 IST (M16a) · Added · Changed · Risk 🟢 · [full note](docs/versions/M16.md)

The project gets its public name and front page; the app code does not change.

## M15 · Research track for low latency without crackle
14 Nov 2026 (variants also in folders dated 17 Nov) · Added · Experiment · Risk 🟢 · [full note](docs/versions/M15.md)

A study with rules, evidence and measured latency is added; the app code does not change.

## M14 · Split streams on by default, automatic block 160 (rc12)
12 Nov 2026, 19:11 IST · Changed · Fixed · Risk 🔴 · [full note](docs/versions/M14.md)

The default way of opening the sound card changes, and old settings are migrated once.

## M13 · Why do input callbacks arrive too fast? Trace columns and a replay tool
12 Nov 2026, 17:29 IST · Added · Experiment · Risk 🟢 · [full note](docs/versions/M13.md)

The timing trace is read and extended; no audio behaviour changes.

## M12 · Split input and output streams, with a timing trace
12 Nov 2026, 17:03 IST (M12a) · Added · Experiment · Risk 🔴 · [full note](docs/versions/M12.md)

Exclusive mode can open input and output as two separate streams, but captures still showed faults.

## M11 · Crackle findings from real captures, and a mouse-wheel crash fix
12 Nov 2026, 09:29 IST · Fixed · Added · Risk 🟢 · [full note](docs/versions/M11.md)

The first real-PC captures are analysed, and scrolling over a drop-down list no longer crashes.

## M10 · Tabbed full-screen app and the start of Crackle Lab
11 Nov 2026, 11:04 IST (M10a). Not reliable: project notes inside run to 12 Nov · Changed · Added · Experiment · Risk 🔴 · [full note](docs/versions/M10.md)

The single window became a top bar with five tabs, the code moved into `CODE/`, and tools were added to record and analyse crackle.

## M09 · Clean audio: STOP is silent, fewer clicks, gentler limiter
8 Nov 2026, 06:06 IST (M09a) · Fixed · Changed · Added · Risk 🔴 · [full note](docs/versions/M09.md)

Crackle, noise and pops are tackled; new recordings, distortion and loudness all change.

## M08 · The time ruler follows zoom
7 Nov 2026, 10:00 IST · Fixed · Risk 🟢 · [full note](docs/versions/M08.md)

After ZOOM, the times on the ruler now match the clips.

## M07 · Track rows stay visible on small screens
7 Nov 2026, 09:54 IST · Fixed · Changed · Risk 🟢 · [full note](docs/versions/M07.md)

The timeline now keeps a minimum height, so tracks can be seen and armed.

## M06 · AUTO picks the right microphone
7 Nov 2026, 09:42 IST · Fixed · Risk 🔴 · [full note](docs/versions/M06.md)

AUTO had chosen a webcam microphone, which stopped the audio engine from starting; it now finds the default device.

## M05 · Version 2.0 candidate: dropouts traced to the power plan
7 Nov 2026, 09:30 IST · Performance · Changed · Added · Risk 🟡 · [full note](docs/versions/M05.md)

Reverb and compressor got faster, the app warns about a slow Windows power plan, and the default block size became 128.

## M04 · A low-latency engine, calibration and a debug centre
6 Nov 2026, 17:32 IST · Added · Changed · Performance · Fixed · Risk 🔴 · [full note](docs/versions/M04.md)

The looper was rebuilt for live use: exclusive audio mode, much cheaper effects, measured latency, saved settings, logging and tests.

## M03 · A tool to measure real latency
6 Nov 2026 (from result files) · Added · Risk 🟢 · [full note](docs/versions/M03.md)

A separate command-line tool measures how long sound takes to go out and come back; the looper itself is unchanged.

## M02 · Takes are kept, and the master effects now work
3 Jul 2026, 08:06 IST · Fixed · Added · Changed · Risk 🔴 · [full note](docs/versions/M02.md)

A repair and usability pass that stops recordings being lost and makes the master effects audible, but also adds an effects-window fault.

## M01 · The first looper
3 Jul 2026, 04:51 IST · Added · Risk 🔴 · [full note](docs/versions/M01.md)

A multi-track looper that records, places, shapes and exports sound clips.

# Side lines, templates and standalone work

These are on other branches. They have their own numbers.

## Q04 · Quad with the background lookahead renderer
2026-12-17 · Performance · Changed · Risk 🔴 speaker output · [full note](docs/versions/Q04.md)

The background renderer now prepares all four channels.

## Q03 · Live 3D panning on four speakers
2026-12-17 · Added · Risk 🔴 speaker output · [full note](docs/versions/Q03.md)

3D tracks now move between four speakers while the looper plays.

## Q02 · Four output channels in the engine
2026-12-17 · Added · Risk 🔴 output stream · [full note](docs/versions/Q02.md)

The engine can open four outputs for a quad layout. The rear stays silent.

## Q01 · Quad 4.0 tab with its own file player
2026-12-17 · Added · Experiment · Risk 🟡 separate player · [full note](docs/versions/Q01.md)

A new tab places four speakers, tests them and plays a stereo file on all four.

## I02 · Audio tab fix on the first attempt
2026-12-22 · Fixed · Risk 🟡 screen only · [full note](docs/versions/I02.md)

The 6.1.2 controls now appear, on top of the default Audio tab.

## I01 · First 6.1.2 attempt: probe tool and alignment
2026-12-22 · Added · Fixed · Experiment · Risk 🔴 speaker output and column map · [full note](docs/versions/I01.md)

Adds a two-device timing probe and a manual delay to line up the ear speakers with the USB speakers.

## C04 · Incomplete copy of v087
not recorded (folder 2026-12-23) · Added · Experiment · Risk 🔴 startup or output (not tested as a running app) · [full note](docs/versions/C04.md)

Many test, tool and document files are missing; model and cache files are added.

## C03 · v040 plus split test tool
not recorded (folder 2026-11-13) · Added · Experiment · Risk 🟡 separate tools · [full note](docs/versions/C03.md)

Adds the split-stream click test and two recorded runs.

## C02 · v039 plus check tools and quad bridge
not recorded (folder 2026-11-12) · Added · Experiment · Risk 🔴 speaker output level · [full note](docs/versions/C02.md)

Adds audio check scripts, a Windows four-speaker bridge, captures and logs.

## C01 · Partial loose copy of the first app
not recorded (folder 2026-11-06) · Removed · Risk 🔴 startup · [full note](docs/versions/C01.md)

A copy without `app.py` and `requirements.txt`. It does not start.

## T02 · Blank project template with task cards and check tools
8 Nov 2026, 13:05 IST (newest code file date) · Changed · Added · Removed · Risk 🟢 · [full note](docs/versions/T02.md)

The template is reorganised around one task per session, with a checker and a packer.

## T01 · Blank project template, first form
Not a real date (commit says 21 Jun 2026; no reliable file date) · Added · Risk 🟢 · [full note](docs/versions/T01.md)

An empty project folder with rules and prompts for short AI coding sessions.

## S01 · Scripts that build an orchestra project file
15 Dec 2026, 05:02 IST (newest code file date) · Added · Experiment · Risk 🟡 · [full note](docs/versions/S01.md)

Python scripts that turn a MIDI file into a large `.llproj` project with many 3D instrument tracks.

## S02 · Publishing kit: readme, post drafts and figures
17 Nov 2026, 13:11 IST (newest code file date) · Added · Risk 🟢 · [full note](docs/versions/S02.md)

Text and figures to tell people about the latency study.

## S03 · Speaker box design page
16 Dec 2026, 18:54 IST (newest code file date) · Added · Experiment · Risk 🟡 (electrical build) · [full note](docs/versions/S03.md)

A small powered speaker box: build guide, two 3D print files and a 3D viewer.

## S04 · Auto and live crosstalk-cancellation scripts
14 Dec 2026, 13:34 IST (newest code file date) · Added · Experiment · Risk 🔴 (changes the Windows default output) · [full note](docs/versions/S04.md)

Sends all Windows sound through a widening and crosstalk-cancelling filter to the laptop speakers.
