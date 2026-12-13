@echo off
rem Start the Hunt Companion watcher in the background (no window). Log: %LOCALAPPDATA%\HuntCompanion\logs\watcher.log
rem Only one watcher runs at a time; starting it twice is harmless.
cd /d "%~dp0.."
start "" "venv\Scripts\pythonw.exe" -m hunt_companion watcher %*
