@echo off
cd /d "%~dp0"
python -c "import numpy, sounddevice, pycaw.utils as u; u.AudioUtilities.SetDefaultDevice" 2>nul || python -m pip install -U numpy sounddevice pycaw
python auto_xtc.py
pause
