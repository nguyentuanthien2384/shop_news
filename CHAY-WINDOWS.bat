@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" start.py %*
) else (
  where py >nul 2>nul
  if errorlevel 1 (
    python start.py %*
  ) else (
    py -3 start.py %*
  )
)
if errorlevel 1 (
  echo Khong khoi dong duoc. Kiem tra Python 3.12 va doc README.md.
  pause
  exit /b 1
)
