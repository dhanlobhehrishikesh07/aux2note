@echo off
setlocal
cd /d "%~dp0"
rem Usage:  run_speaker_probe.bat play --mode delay [--device 5]
rem         run_speaker_probe.bat analyze recording.wav --mode delay --layout my_layout.json
rem         run_speaker_probe.bat play --mode delay --apply-layout my_layout.json     (verify)
rem         run_speaker_probe.bat play --mode level
rem         run_speaker_probe.bat selftest                                            (no hardware)
rem Unmount the audio engine first (the tool opens its own 4-channel stream).
rem List devices:  python tools\speaker_probe.py list-devices
if "%1"=="" (
  python tools\speaker_probe.py --help
) else (
  python tools\speaker_probe.py %*
)
pause
endlocal
