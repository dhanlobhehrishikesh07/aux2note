# The journey of Aux2Note

Aux2Note (earlier name: Live Looper Pro) started as a way to loop a Casio CTK-2500 on a Windows PC using only software. The piano has an audio output but no MIDI.

**Read this first**
- The history was rebuilt from saved folders. It is not an original Git record.
- These links between versions have medium confidence: M01-M02, M02-M03, M03-M04, M15-M16, M28-M29, M38-M39.
- Some version labels appear in project notes but have no folder: v033, v035, v036, v041, v043, v044, v068, v081, v085, v086.
- The dates are folder or file dates. They do not show how long the work took.
- "Added" means the code exists. It does not mean it was heard on real speakers. Each version note states its proof level.

## 1. A first looper (July to 6 November 2026)
The first version records, places, shapes and exports sound clips. The next one stops takes from being lost. Then a separate tool was added to measure how long sound takes to go out and come back.

Versions: [M01](versions/M01.md) [M02](versions/M02.md) [M03](versions/M03.md)

## 2. Less delay, cleaner sound (6 to 8 November)
The looper was rebuilt for live use, with exclusive audio mode, calibration, logging and tests. Dropouts were traced to the Windows power plan. Then work turned to crackle, noise and pops.

Versions: [M04](versions/M04.md) [M05](versions/M05.md) [M06](versions/M06.md) [M07](versions/M07.md) [M08](versions/M08.md) [M09](versions/M09.md)

## 3. Studying the crackle (11 to 17 November)
Crackle Lab records and analyses the sound card input. Real captures were analysed, input and output were split into two streams, and a study with written evidence was added. The project was renamed Aux2Note.

The results are in the [main readme](../README.md#results-so-far). The goal of 20 ms with clean audio was [not met](../README.md#what-is-not-done-yet).

Versions: [M10](versions/M10.md) [M11](versions/M11.md) [M12](versions/M12.md) [M13](versions/M13.md) [M14](versions/M14.md) [M15](versions/M15.md) [M16](versions/M16.md)

## 4. Sound in three dimensions (30 November to 14 December)
Tracks can be placed and moved around the listener. Later versions add speaker layouts, a room model, calibration, head tracking, finishing tools and a laptop filter. Several of these parts are only partly connected: see KI-011 to KI-014 in [known issues](KNOWN_ISSUES.md).

Versions: [M17](versions/M17.md) [M18](versions/M18.md) [M19](versions/M19.md) [M20](versions/M20.md) [M21](versions/M21.md) [M22](versions/M22.md) [M23](versions/M23.md) [M24](versions/M24.md) [M25](versions/M25.md) [M26](versions/M26.md)

## 5. Four speakers on a desk (17 to 19 December)
The Altec pair is the front and the Casio speakers are the rear. Two lines of work exist. The main line builds it in phases: presets, test signals, a four-channel stream, live playback, level sliders and a phone calibration tool. The `quad` branch tries it with its own tab.

Versions: [M27](versions/M27.md) [M28](versions/M28.md) [M29](versions/M29.md) [M30](versions/M30.md) [M31](versions/M31.md) [M32](versions/M32.md) [M33](versions/M33.md) [M34](versions/M34.md) [M35](versions/M35.md) · Branch: [Q01](versions/Q01.md) [Q02](versions/Q02.md) [Q03](versions/Q03.md) [Q04](versions/Q04.md) ([branch page](branches/quad.md))

## 6. Six speakers (21 to 22 December)
A six-speaker test tool came first, then a preset, a six-channel stream and music on six speakers. An output-only mode and speed and drift fixes followed.

Versions: [M36](versions/M36.md) [M37](versions/M37.md) [M38](versions/M38.md) [M39](versions/M39.md) [M40](versions/M40.md)

## 7. 6.1.2: height speakers and a sub (22 to 23 December)
A second USB device carries the two extra speakers. The first attempt is on the `first-612` branch. The main line wired the eight-speaker layout through the engine, export and screens.

Versions: [M41](versions/M41.md) [M42](versions/M42.md) [M43](versions/M43.md) [M44](versions/M44.md) [M45](versions/M45.md) [M46](versions/M46.md) [M47](versions/M47.md) · Branch: [I01](versions/I01.md) [I02](versions/I02.md) ([branch page](branches/first-612.md))

## 8. Live computer audio, AI and speed (23 to 25 December)
Sound from the computer can be captured and spread over eight speakers. Optional AI models, moving sound objects, extra bass and room effects were added. Heavy maths moved into C code. No Windows `.dll` of that C code is in the repository.

Versions: [M48](versions/M48.md) [M49](versions/M49.md) [M50](versions/M50.md) [M51](versions/M51.md) [M52](versions/M52.md) [M53](versions/M53.md) [M54](versions/M54.md) [M55](versions/M55.md) [M56](versions/M56.md) [M57](versions/M57.md) [M58](versions/M58.md)

## Side work
| Work | Notes | Branch page |
|---|---|---|
| Loose and partial copies, check tools | [C01](versions/C01.md) [C02](versions/C02.md) [C03](versions/C03.md) [C04](versions/C04.md) | [c-loose](branches/side-c-loose.md), [v039-extras](branches/side-v039-extras.md), [v040-split-test](branches/side-v040-split-test.md), [v087-partial](branches/side-v087-partial.md) |
| Blank project templates | [T01](versions/T01.md) [T02](versions/T02.md) | [templates](branches/templates.md) |
| Orchestra scripts | [S01](versions/S01.md) | [pipeline-code](branches/standalone-pipeline-code.md) |
| Publishing kit | [S02](versions/S02.md) | [publish-kit](branches/standalone-publish-kit.md) |
| Speaker box design | [S03](versions/S03.md) | [speaker-design](branches/standalone-speaker-design.md) |
| Crosstalk scripts | [S04](versions/S04.md) | [auto-xtc](branches/standalone-auto-xtc.md) |
| First public release line | no version note | [original-v0.1](branches/original-v0.1.md) |

## What is still open
- The main open problems are listed in [known issues](KNOWN_ISSUES.md).
- The documentation checks ran on Linux with fake audio devices. Nothing was heard, and nothing was run on Windows or on real speakers.
- New work starts at M59. Follow [the rules for new work](../RULES_FOR_NEW_WORK.md).
