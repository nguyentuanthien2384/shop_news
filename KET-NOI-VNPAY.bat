@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" call CHAY-WINDOWS.bat --setup
if exist ".venv\Scripts\python.exe" ".venv\Scripts\python.exe" manage.py vnpay_ipn_tunnel
if errorlevel 1 pause
