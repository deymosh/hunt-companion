@echo off
rem Start the Hunt Companion watcher in the background (no window). Log: %LOCALAPPDATA%\HuntCompanion\logs\watcher.log
rem Only one watcher runs at a time; starting it twice is harmless.
cd /d "%~dp0.."
set "HC=Hunt Companion.exe"
if not exist "%HC%" set "HC=venv\Scripts\Hunt Companion.exe"
if not exist "%HC%" set "HC=venv\Scripts\pythonw.exe"
start "" "%HC%" -m hunt_companion watcher %*
