@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" goto packages
py -3.12 -m venv .venv
if errorlevel 1 goto failed
:packages
set "PY=.venv\Scripts\python.exe"
"%PY%" -c "import sys,struct,tkinter; assert sys.version_info[:2]==(3,12) and struct.calcsize('P')==8" || goto failed
"%PY%" -m pip install --upgrade pip || goto failed
"%PY%" -m pip install torch==2.8.0+cu128 torchaudio==2.8.0+cu128 --index-url https://download.pytorch.org/whl/cu128 || goto failed
"%PY%" -m pip install -r requirements.txt || goto failed
"%PY%" -m pip check || goto failed
"%PY%" -m unittest discover -s tests || goto failed
"%PY%" download.py || goto failed
echo Installation complete. Run start.bat
pause
exit /b 0
:failed
echo Installation failed. See README.md and the error above.
pause
exit /b 1
