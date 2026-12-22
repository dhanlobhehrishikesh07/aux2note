# 6.1.2 Hardware & Room Measurements

Status: **blank (app works immediately with defaults; fill anytime after PC run)**
Date measured: `____-__-__`

## Quick PC Calibration Steps (run in `aux2note/CODE/`)
1. `run_probe_612.bat list-devices` — record Realtek 6ch, USB 2ch, host APIs, default latencies, and input/mic device (C19).
2. `run_probe_612.bat run --duration 1800` — 30-min drift run + phone recording of FL (2 kHz) / TL (4 kHz, +250 ms) click pairs every 2 s.
3. Five short runs `run_probe_612.bat run --duration 15` — check whether `D = USB arrival - Realtek arrival` repeats across restarts.
4. `run_hex_test.bat --column-map 2,3,0,1,5,4` vs `2,3,0,1,4,5` — settle RL/RR wiring (C12).
5. `tools/speaker_probe.py` (`build_delay_train_612` / `analyze_hex612_delays`) — 8-speaker phone calibration (P08b).

## 1. Devices & Latencies (C17)
| Field | Realtek 6ch | USB Dongle 2ch |
|---|---|---|
| Device name / Host API | | |
| Default low / high latency (ms) | | |
| Actual opened `stream.latency` (ms) | | |

## 2. Clock Drift, Jitter & `outputBufferDacTime` (C20)
| Metric | Realtek | USB Dongle | Pairwise |
|---|---|---|---|
| Measured SR (Hz) / ppm vs 48000 | | | |
| Relative drift (ppm / ms per min) | — | — | |
| Callback jitter p95 / p99 (ms) | | | |
| `outputBufferDacTime` usable / shared base? | | | |

## 3. Path Delay `D` Over 5 Restarts
| Restart # | CSV | `t_usb_cb - t_realtek_cb` (ms) | `t_phone_TL - t_phone_FL` (ms) | Measured `D` (ms) |
|---|---|---|---|---|
| 1 | | | | |
| 2 | | | | |
| 3 | | | | |
| 4 | | | | |
| 5 | | | | |

## 4. Column Map, Geometry & Input Device (C12, C19)
- Confirmed `dh_column_map` (`2,3,0,1,5,4` or `2,3,0,1,4,5`): ` `
- TL / TR azimuth (deg), elevation (deg), height above ear (m), distance (m): ` `
- Altec Volume / Bass knob positions & subwoofer placement: ` `
- Mic / Line-In device (same clock as Realtek or 3rd device?): ` `
