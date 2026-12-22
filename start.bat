@echo off
setlocal
cd /d "%~dp0"

REM Detect FFmpeg/FFprobe even when this terminal has not refreshed PATH aliases.
if not defined AI_VIDEO_FFMPEG (
  for /f "delims=" %%F in ('where.exe ffmpeg 2^>nul') do if not defined AI_VIDEO_FFMPEG set "AI_VIDEO_FFMPEG=%%F"
)
if not defined AI_VIDEO_FFPROBE (
  for /f "delims=" %%F in ('where.exe ffprobe 2^>nul') do if not defined AI_VIDEO_FFPROBE set "AI_VIDEO_FFPROBE=%%F"
)

if defined AI_VIDEO_FFMPEG for %%I in ("%AI_VIDEO_FFMPEG%") do set "CLIPFORGE_FFMPEG_DIR=%%~dpI"
if defined CLIPFORGE_FFMPEG_DIR set "PATH=%CLIPFORGE_FFMPEG_DIR%;%PATH%"
if defined AI_VIDEO_FFMPEG echo [ClipForge] FFmpeg: %AI_VIDEO_FFMPEG%
if not defined AI_VIDEO_FFMPEG echo [ClipForge] WARNING: ffmpeg.exe was not found on PATH.
if defined AI_VIDEO_FFPROBE echo [ClipForge] FFprobe: %AI_VIDEO_FFPROBE%
if not defined AI_VIDEO_FFPROBE echo [ClipForge] WARNING: ffprobe.exe was not found on PATH.

if exist "venv\Scripts\python.exe" (
  set PYTHON_CMD=venv\Scripts\python.exe
) else (
  set PYTHON_CMD=python
)
start "" "http://127.0.0.1:8765"
"%PYTHON_CMD%" -m uvicorn app:app --host 0.0.0.0 --port 8765
if errorlevel 1 (
  echo.
  echo Could not start ClipForge. Run setup.bat first and check FFmpeg.
  pause
)
