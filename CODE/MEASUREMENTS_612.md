# 6.1.2 measurements (P00a run, P00b fill in)

## How to run
1. Unmount the audio engine and close other audio apps. Set speaker volume low.
2. `run_probe_612.bat` lists devices. Pick the **Windows WASAPI** entry for each.
3. 1-minute trial: `run_probe_612.bat --realtek N --usb M --minutes 1`
   You should hear a low click on front-left, then a high click on top-left 0.5 s later.
   If Realtek fails to open, add `--shared`. If the low click is elsewhere, try `--fl-column 0..5`.
4. Full run: `--minutes 30`. Keep the PC awake. Phone at the listening seat, not moved.
   Record the first 2 minutes and the last 2 minutes (note the minute each starts).
5. Do 5 short restarts (`--minutes 0.5`) and record each.
6. Send `logs/probe_612_*.csv`, the `.json` files and the recordings.

## Results
| Item | Value |
|---|---|
| Realtek device name / ID / mode | |
| USB device name / ID | |
| Drift (ppm) | |
| Callback jitter | |
| `outputBufferDacTime` usable? Shared time base? | |
| D = USB minus Realtek arrival (ms), 5 restarts | |
| Column map (`2,3,0,1,5,4` or `2,3,0,1,4,5`) | |
| Satellite azimuth / height / distance | |
| Sub position, Altec volume and bass knobs | |
| Mic / line input device | |
