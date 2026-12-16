@echo off
setlocal
cd /d "%~dp0"
echo UTH - http://127.0.0.1:18091
echo Keep this window open. Press Ctrl+C to stop.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\defense.ps1"
if errorlevel 1 pause
