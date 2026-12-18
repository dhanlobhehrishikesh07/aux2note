@echo off
setlocal
cd /d "%~dp0"
rem Usage:  run_speaker_test.bat T1 [device] [orientation]
rem   run_speaker_test.bat T1                 identify beeps on the default device
rem   run_speaker_test.bat T1 5               ... on device 5 (see: python tools\speaker_test_cli.py --list-devices)
rem   run_speaker_test.bat T1 5 keys_to_listener
set TEST=%1
set DEV=%2
set ORIENT=%3
if "%TEST%"=="" set TEST=T1
if "%ORIENT%"=="" set ORIENT=back_panel_to_listener
if "%DEV%"=="" (
  python tools\speaker_test_cli.py --test %TEST% --orientation %ORIENT%
) else (
  python tools\speaker_test_cli.py --test %TEST% --device %DEV% --orientation %ORIENT%
)
pause
endlocal
