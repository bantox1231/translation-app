@echo off
rem One-time setup on a new Windows computer. Needs internet and kotormo_files.zip.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\windows\install.ps1"
pause
