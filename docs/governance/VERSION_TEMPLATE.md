# Aux2Note version note: final template

Based on the MPSAS method (A, B, C notes and session records). Copy the blank template into `docs/versions/Mnn.md`.

## Rules
0. Owner preference: give every section (A to E) slightly more than a summary: explain the main points in a few sentences or a short list, without repeating facts or padding. Short-depth versions stay brief.
1. Sections stay in this order. A section with nothing to say gets "No change for this audience".
2. Small versions get short notes. A variant (a, b, c) that differs only in documents or data is listed inside its version's note.
3. Missing facts are "not recorded". A reason worked out from the code is marked **(inferred)**.
4. Proof of code: `Read` · `Syntax` · `Ran` · `Hardware`. Never write a higher level than was done.
5. Proof of sound: `Intended` · `Measured` · `Heard`. Measured and Heard name the devices, settings and date.
6. Write in plain language. Each fact is explained once; other sections link to it.
7. Types: Added · Changed · Deprecated · Removed · Fixed · Security · Performance · Experiment.
8. Risk: 🟢 small and local · 🟡 changes behaviour or sound · 🔴 can affect recordings, settings, startup or speaker output level.

## Blank template

````markdown
# Mnn · Short title

> **In one line:** what changed.

| Date | Type | Risk | Branch | Compare |
|---|---|---|---|---|
|  |  |  |  |  |

**Proof:** code ❓ · sound ❓
**Depth:** Deep / Standard / Short · **Code read:** full / main parts / file list only

## 0. Origin
| Built from | Original folder(s) | Old label | Link confidence | Variants |
|---|---|---|---|---|
|  |  |  |  |  |

## A. For Developers
**Before → After:**

| File | Function or class | Change | Type |
|---|---|---|---|
|  |  |  |  |

- **Why:**
- **Behaviour change:**
- **Settings, saved projects and compatibility:**
- **Rule for the future:**
- **Known problems:**
- **Uncertain / not checked:**
- **How to open:** `git checkout Mnn`

## B. For Faculty and Interviewers
| Problem | Solution | Trade-off | Concepts |
|---|---|---|---|
|  |  |  |  |

**Likely question and answer:**

## C. In Plain Words
Two or three lines. An everyday comparison if it helps.

## D. For Sound Engineers
**Signal flow, before → after:**

| Item | Detail |
|---|---|
| Inputs, outputs, channel map |  |
| Processing (gain, filters, effects, limiter, downmix) |  |
| Sample rate, buffer, latency, sync and drift |  |
| Level and loudness (true peak, LUFS) |  |
| Risk to the sound (clipping, clicks, dropouts, phase) |  |
| Equipment needed |  |
| Test: what to play, connect, measure and expect |  |

## E. For Music, Art and Listeners
- **What you can now do:**
- **What it is meant to sound or feel like:**
- **For performers and musicians:**
- **Possible uses (studio, cinema, games, installations):**
- **What must stay the same** (the character of the work that later versions should keep):
- **Try this:** start at low volume.
- **Not yet:**

## Related documents
````

## Branch page (`docs/branches/name.md`)
Where it split · Why (or "not recorded") · Versions in order · What differs from `main` · Did anything return to `main` · State: active, paused or closed · Known problems

## Session method
**Start:** say which commit was cloned. Read the newest note in `docs/sessions/`. Do the one agreed batch.

**Work:** compare each version with the one it was built from, read the project notes, write the notes, then re-check every claim against the code.

**End:** add `docs/sessions/YYYY-MM-DD-name.md` with:
```
Commit read:
Done:
Checks run and results:
NOT CHECKED:
Owner decisions:
Next:
```
Pack the updated kit. The owner pushes the documentation after each session. No force push, no moved tags, no deleted history.

## Depth
Deep: full A to E with signal flow. Standard: all sections, main changes. Short: a few lines per section. Anything that affects recordings, settings or speaker output is at least Standard.

## Order of work
See `PLAN.md` in the documentation kit.

## Where the ideas come from
These are borrowed ideas, not a claim of compliance with any standard.

| Source | What we take |
|---|---|
| [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) | Change types |
| [ITU-R BS.1770-6](https://www.itu.int/rec/R-REC-BS.1770-6-202612-I/en) | Loudness and true-peak terms |
| [Met Museum time-based media templates](https://www.metmuseum.org/essays/sample-documentation-templates) | Record equipment, decisions and each particular setup |
| [ISO 24495-1](https://iso.org/standard/78907.html) | Relevant, findable, understandable, usable |
| MPSAS | A/B/C sections, honest proof, session records |

Version numbers stay M01, M02, ... to match the existing tags.
