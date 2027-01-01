# Known issues
Recorded during documentation. Not fixed. IDs are never reused.

| ID | Problem | Seen in | Evidence | Status |
|---|---|---|---|---|
| KI-001 | Opening an effect tab switches that effect on (compressor, distortion, delay, reverb). The slider's start value triggers the "slider moved" action in `fx_dialog.py`, `FxDialog._slider` | Introduced in M02; also in M58 effects window. Versions between not checked | Ran: Linux, Tk, effects window only. Not tried on Windows | Open |
| KI-002 | "Reset to default" closes the effects window and raises `TclError`, because `do_reset` reads the title of a closed window | M02 and M58. Versions between not checked | Ran: master rack, Linux. Same code serves track racks (read) | Open |
