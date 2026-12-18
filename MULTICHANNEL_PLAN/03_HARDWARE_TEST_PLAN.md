# 03. Hardware test plan (step by step)

## 1. Channel counts

The ".1" is a subwoofer channel, not a full speaker.

| Layout | Speakers | Channels |
|---|---|---|
| 4.0 quad (current) | 4 | 4 |
| 5.1 | 5 + sub | 6 |
| 5.1.2 | 5 + 2 height + sub | 8 |
| 7.1 | 7 + sub | 8 |
| 7.1.2 | 7 + 2 height + sub | 10 |
| 7.1.4 | 7 + 4 height + sub | 12 |

## 2. What we have now

- PC onboard audio with 3 stereo jacks (pink, green, blue). Tested in Windows as 5.1: this is 6 channels, one device, one clock. A true 7.1 usually needs a fourth stereo jack for the side speakers; with 3 jacks the side channels have nowhere to go (check by ear).
- Speakers: Altec VS4121 (satellites + sub), Casio CTK-2500 built-in speakers.
- Quad already works on real PC for T1 (beep order correct with `back_panel_to_listener`).

## 3. The clock-drift problem (why more than 6 channels is a different problem)

Each audio device runs on its own clock. Two devices that both say 48,000 Hz still differ by some tens of ppm (general knowledge, not measured on this PC). 50 ppm is about 2.4 samples per second at 48 kHz, while spatial images depend on timing at the level of one sample (about 0.02 ms). So two separate devices drift apart and the image smears.

- Windows has no built-in way to merge devices. Third-party tools exist, but none was verified to be sample-locked.
- The probe tool measures a fixed delay per speaker. It cannot fix a delay that keeps changing.
- The engine opens one stream. Two devices need a second stream, a lock-free buffer, and an adaptive resampler that nudges the ratio by a few ppm from buffer fill, plus underrun and device-removal handling. Real work, new architecture in the audio callback.
- It is not hopeless: the drift is mostly a steady offset and the project already has fractional-delay lines and a drift fit in the probe tool. But also expect temperature drift, USB and Windows jitter, and a different start offset on each mount.

Verdict: treat "onboard + USB dongle" as an experiment, not the plan. The safe route is a single device with enough channels (one clock).

## 4. Step plan

1. **Now, no purchase:** Windows Sound > Speakers > Configure > 5.1, test every speaker. Use the Altec sub (or any powered speaker) as the ".1".
2. **Code, in parallel:** generalise the engine to N speakers (`01_PROJECT_MAP.md`). Start with 5.1 and an LFE rule.
3. **Test 5.1** on the onboard card.
4. **Buy one real 8-channel USB adapter** (class Rs 6,000 to 7,000). One device, one clock: 5.1.2 or 7.1.
5. **Drift experiment** with two cheap stereo dongles (section 6) while waiting for delivery.
6. **10 or 12 channels (7.1.2, 7.1.4):** use a single interface with at least that many outputs, or interfaces built to share a clock. Do not add a second 8-channel dongle. Pro-class purchase, after speakers are calibrated.

## 5. Real 8-channel USB adapter (the one worth buying)

- Example found: StarTech 7.1 USB audio adapter, C-Media CM6206, 8 DAC channels, eight 3.5 mm jacks, 16-bit, 44.1 / 48 kHz, listed in India at about Rs 6,570 (Tanotis). Delivery from import is about 15 to 20 days (user's estimate).
- Check: separate front, surround, rear and centre/bass jacks, a real 8-channel chip, Windows shows it as a 7.1 speaker device.
- Limits: 16-bit and noisier than pro gear: fine for checking spatial behaviour, not for judging final audio quality.
- Avoid "virtual 7.1" dongles (Rs 200 to Rs 500 or with Xear 3D software): stereo output plus software effects, no separate speaker outputs.
- Professional interfaces (Rs 20,000 to Rs 50,000 seen by the user): better converters, lower noise, more channels, sync options. Later.

## 6. Cheap stereo dongles for the drift experiment

Each dongle adds one stereo pair (for example two height speakers). Specification:

| Requirement | Why |
|---|---|
| USB Audio Class 1.0, plug and play, no driver | Shows up as "Speakers (USB Audio Device)" and opens through WASAPI like onboard |
| Plain stereo output, 3.5 mm jack | Only 2 channels needed |
| 48,000 Hz supported | The project fixes the rate per project (44.1 or 48 kHz); use 48 kHz on every device so nothing resamples |
| 16-bit is fine | Enough for the experiment |
| No "virtual surround" software dependence | That processing would alter the signal |

Price seen: about Rs 379 to Rs 499 for external stereo adapters (list dated May 2024; current prices differ). Buy **two from different sellers** to see whether the drift is typical or a one-off.

When they arrive: Windows Sound > Speakers (USB Audio Device) > Properties > Advanced: confirm 2 channel, 16 bit, 48000 Hz. Run Windows' speaker test.

## 7. Drift measurement experiment (to be written)

Planned small script that reuses the sweep finder and drift fit from `tools/speaker_probe.py` (new tool, does not touch the audio engine):
1. Play a click or sweep every second alternately from a speaker on the onboard card and one on a dongle, for 10 to 20 minutes, using two separate streams.
2. Record with the phone, fit arrival-time difference over time.
3. Slope = relative drift in ppm, scatter = jitter, sudden jumps = buffer glitches. Repeat after restarting both streams (start offset).
4. Decision: if drift is a few ppm and steady, compensation is easy (maybe unnecessary for short tests). If it is hundreds of ppm or erratic, wait for the real 8-channel interface.

Even if it works, treat it as a test rig. Each extra dongle has its own clock, so difficulty grows with every one.

## 8. Open questions
- Which exact 8-channel USB adapter model is available and in stock in India? (Chipset must be checked per listing.)
- Does the chosen adapter open in WASAPI exclusive 8-channel, or only shared mode with Windows set to 7.1?
- LFE rule: real subwoofer channel with `lfe_gain_db`, or bass folded into the mains as in desk quad?
- Physical layout for 5.1.2 / 7.1: speaker positions, ceiling or high-mounted speakers for the height pair.
- Real-hardware checks still pending from earlier phases: QA M43 and M45 (screens), M46 to M48 (live quad playback), M49 and M50 (phone probes).
