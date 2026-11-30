@echo off
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: run_render_3d.bat path\to\project.llproj [extra options]
  echo Example: run_render_3d.bat my_song.llproj --preset carousel --formats all
  pause
  exit /b 1
)
python tools\render_3d.py %*
pause
