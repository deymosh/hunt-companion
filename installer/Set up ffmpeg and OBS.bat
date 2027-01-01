@echo off
rem For the portable copy: installs ffmpeg and OBS Studio (Windows asks before installing OBS), sets OBS up and
rem downloads the item list and the map images. Safe to run again.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\setup.ps1" -NoStartup
echo.
pause
