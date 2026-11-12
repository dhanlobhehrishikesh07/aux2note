# Crackle matrix

Seconds per run: 20. Clicks/min = clicks found in raw.wav by crackle_core (hypothesis, not proof).

## S3 tone loopback
| | mode | rate | block | clicks/min | drop | xruns | p99 ms | verdict |
|-|-|-|-|-|-|-|-|-|
| * | WASAPI exclusive | 48000 | 512 | 4358.404142 | 0 | 0 | 0.222 | hardware_or_driver_input (high) |
|  | WASAPI exclusive | 44100 | 256 | 5608.463053 | 0 | 0 | 0.226 | hardware_or_driver_input (high) |
|  | WASAPI exclusive | 44100 | 512 | 5684.765625 | 0 | 0 | 0.221 | hardware_or_driver_input (high) |
|  | WASAPI exclusive | 48000 | 256 | 5786.311737 | 0 | 0 | 0.171 | hardware_or_driver_input (high) |
|  | WASAPI exclusive | 44100 | 128 | 8687.223572 | 0 | 0 | 0.232 | software_scheduling (low) |
|  | WASAPI exclusive | 48000 | 128 | 10132.35098 | 0 | 0 | 0.16 | hardware_or_driver_input (medium) |
|  | WASAPI exclusive | 48000 | 64 | 12315.72645 | 0 | 0 | 0.166 | software_scheduling (medium) |
|  | WASAPI exclusive | 44100 | 64 | 12395.342365 | 0 | 0 | 0.174 | software_scheduling (medium) |

