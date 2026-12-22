@echo off
setlocal
cd /d "%~dp0"
rem P00a: Two-device timing & click probe (Realtek 6ch + USB 2ch @ 48 kHz)
if "%1"=="" (
  python tools\probe_612.py --help
) else (
  python tools\probe_612.py %*
)
pause
endlocal
