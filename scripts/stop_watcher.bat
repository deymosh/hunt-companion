@echo off
rem Stop the background Hunt Companion watcher.
powershell -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name like 'python%%.exe' or Name = 'Hunt Companion.exe'\" | Where-Object CommandLine -match '-m hunt_companion watcher' | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }; 'watcher stopped'"
