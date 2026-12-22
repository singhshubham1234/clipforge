@echo off
setlocal
cd /d "%~dp0"
echo ========================================================
echo        CLIPFORGE AI - FIRST TIME SETUP
echo ========================================================
where py >nul 2>nul
if %errorlevel%==0 (
  set PYTHON_CMD=py
) else (
  set PYTHON_CMD=python
)
if not exist "venv\Scripts\python.exe" (
  echo Creating project virtual environment...
  %PYTHON_CMD% -m venv venv
  if errorlevel 1 goto :error
)
echo Installing Python packages...
"venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :error
"venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :error
if not exist "output" mkdir output
if not exist "music" mkdir music
echo.
echo Setup complete. Install FFmpeg and ensure ffmpeg and ffprobe are in PATH.
echo Then double-click start.bat.
pause
exit /b 0
:error
echo.
echo Setup failed. Review the error above and try again.
pause
exit /b 1
