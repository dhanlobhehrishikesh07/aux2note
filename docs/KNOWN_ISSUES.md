# Known issues
Recorded during documentation. No code was changed by the documentation work. IDs are never reused.

| ID | Problem | Seen in | Evidence | Status |
|---|---|---|---|---|
| KI-001 | Opening an effect tab switches that effect on (compressor, distortion, delay, reverb). The slider's start value triggers the "slider moved" action in `fx_dialog.py`, `FxDialog._slider` | Introduced in M02; present in M03 to M09 and in the M58 effects window. M10 to M57 not checked | Ran: Linux, Tk, effects window only. Not tried on Windows | Open |
| KI-002 | "Reset to default" closes the effects window and raises `TclError`, because `do_reset` reads the title of a closed window | M02 to M09 and M58. M10 to M57 not checked | Ran: master rack, Linux. Same code serves track racks (read) | Open |
| KI-003 | A project saved at another sample rate loads into a running engine and plays at the wrong speed. Saving it again labels the audio with the engine rate | M01 to M09 (M04 onwards logs a warning). M10 onwards not checked | Ran: 44.1 kHz project into a 48 kHz engine on M03, M04, M09 (rate kept 48 kHz, re-save relabelled). Other versions read | Open |
| KI-004 | After STOP the same short block keeps sounding (a buzz) | M01 to M08 | Ran: M01 to M08, fake audio devices | Fixed in M09 |
| KI-005 | EXPORT MIX button stays on "RENDERING…" after an export | M02 to M08 | Ran: M02 to M08, Linux | Fixed in M09 |
