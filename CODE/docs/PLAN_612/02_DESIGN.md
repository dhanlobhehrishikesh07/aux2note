# Target design

## Signal path
```
tracks + live input -> 3D renderer (8 logical ch) -> levels -> master FX -> master gain
  -> sub feed added to 6,7 -> one linked limiter (8 ch)
       ch 0-5 -> alignment delay -> column map -> Realtek 5.1 (CLOCK MASTER)
       ch 6-7 -> ring + drift resampler -> USB dongle 2ch -> aux cable -> Altec 2.1
                                                   satellites = TL, TR ; its own crossover feeds the sub
```
| Logical | Speaker | Device |
|---|---|---|
| 0-1 | FL FR | Realtek, pink |
| 2-3 | SL SR | Realtek, green |
| 4-5 | RL RR | Realtek, blue |
| 6-7 | TL TR (+ sub feed) | USB dongle |

## Fixed decisions
- **Realtek is the master clock.** Input, transport and recording live there. The dongle follows.
- **The sub is not a separate channel.** The Altec has one stereo input and splits bass itself.
  So ".1" = a bass feed mixed into TL and TR. The satellites may also play some of it: check by ear.
- **Never fail to silence.** Dongle missing or lost -> 6.0 hex, heights folded into the ear layer
  by the 6-speaker panner, one log line. Dongle back -> 8 again, with a ramp.
- **Heights are always fed**, silence included, while mounted.

## Latency: one setting, two modes (`dh612_latency_mode`)
Extra delay D = (USB path delay) - (Realtek path delay), measured, at least tens of ms today.
| Mode | Playback tracks | Live input monitor | Use |
|---|---|---|---|
| `aligned` | six ear channels delayed by D; heights in time | ear channels, **not** delayed; not sent to heights/sub | listening, mixing |
| `live` | no delay; heights/sub either muted (default) or left late | ear channels, not delayed | playing and recording with lowest latency |
In `aligned` mode the recording offset must add D, or overdubs land late (P05).

## Drift compensation (continuous while mounted)
Two clocks drift apart by some ppm; unknown for your pair until measured. 100 ppm = 6 ms per minute.
1. **Estimate** each device's true rate from callback timestamps (`time_info.outputBufferDacTime`,
   fallback `perf_counter`) with a delay-locked loop. ratio = f_usb / f_master (feed-forward).
2. **Correct** the remaining position error with a slow PI loop on the *presentation-time* error,
   not on raw buffer fill (fill jumps by a block and causes ripple).
3. **Resample** the USB feed by that ratio (Lagrange-3 kept unless tests show it is not enough).
4. **Two speeds:** fast acquire after start or xrun, then narrow tracking. Ratio slew limited.
5. **Remember** the last good ratio per device pair to start locked.
6. **Report:** state (ACQUIRE / LOCKED / HOLD / LOST), ppm, alignment error in ms, fill, xruns.
Targets (to confirm on your PC): locked within 10 s; alignment error within +-0.5 ms; no xruns in 60 min;
pitch change from correction below 1 cent.
Limit: this keeps the two devices in step. It cannot see cable, amp or air delay; that is the
one-time measured offset from P08. Re-check whether D changes after each remount (P00).

## Heights position
The code assumes TL/TR at +-90 deg, +45 deg elevation. Your satellites may really be front-high.
P00 records the real position; P06 makes azimuth and elevation settings.
