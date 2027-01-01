# Known issues
Recorded during documentation. No code was changed by the documentation work. IDs are never reused.

| ID | Problem | Seen in | Evidence | Status |
|---|---|---|---|---|
| KI-001 | Opening an effect tab switches that effect on (compressor, distortion, delay, reverb). The slider's start value triggers the "slider moved" action in `fx_dialog.py`, `FxDialog._slider` | Introduced in M02; present in M03 to M10 and in the M58 effects window. M11 to M57 not checked | Ran: Linux, Tk, effects window only (M10 too). Not tried on Windows | Open |
| KI-002 | "Reset to default" closes the effects window and raises `TclError`, because `do_reset` reads the title of a closed window | M02 to M10 and M58. M11 to M57 not checked | Ran: master rack, Linux. Same code serves track racks (read) | Open |
| KI-003 | A project saved at another sample rate loads into a running engine and plays at the wrong speed. Saving it again labels the audio with the engine rate | M01 to M10 (M04 onwards logs a warning). M11 onwards not checked | Ran: 44.1 kHz project into a 48 kHz engine on M03, M04, M09, M10 (rate kept 48 kHz, re-save relabelled). Other versions read | Open |
| KI-004 | After STOP the same short block keeps sounding (a buzz) | M01 to M08 | Ran: M01 to M08, fake audio devices | Fixed in M09 |
| KI-005 | EXPORT MIX button stays on "RENDERING…" after an export | M02 to M08 | Ran: M02 to M08, Linux | Fixed in M09 |
| KI-006 | Export cuts delay echoes when a clip ends in exact digital silence; live playback keeps them, so the exported file differs from what is heard. The M10 project notes say live playback cuts them too; this was not seen for a track delay. Their report of clicks from a master effect was not checked | M09, M10. Other versions not checked | Ran: M09 and M10, one delay setting, fake audio devices (`project_io.render_mix`) | Open |
| KI-007 | Mouse wheel over a drop-down list raises `AttributeError` in `scroll_frame.py` | M10 | Ran: M10 with a simulated event. Also in the saved Windows log in M10b | Fixed in M11 (simulated event run; not tried on Windows) |
| KI-008 | A Lab tone capture plays the other tracks and keeps effects on, but writes `effects_off: true`. With a loopback cable these sounds enter the recording, so the verdict can blame the wrong thing | M10. M11 onwards not checked | Ran: M10, fake audio devices (other track playing, master distortion on). Code: `tab_lab.py`, `start_capture` and `stop_capture` | Open |
