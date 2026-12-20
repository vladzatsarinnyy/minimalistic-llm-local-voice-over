@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
".venv\Scripts\python.exe" download.py 0.6B-CustomVoice
if not errorlevel 1 echo Select 0.6B-CustomVoice in Settings.
pause
