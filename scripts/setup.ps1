# One-time setup (safe to re-run): ffmpeg, Python 3.12 venv, Hunt Companion.exe, OBS + its
# configuration, the shortcuts and the start with Windows.
#   .\scripts\setup.ps1              everything
#   .\scripts\setup.ps1 -NoObs       skip installing/configuring OBS (NVIDIA clips only, with voices)
#   .\scripts\setup.ps1 -NoStartup   leave the start with Windows as it is, and don't start the watcher now
#   .\scripts\setup.ps1 -NoItems     skip the item/price list from huntshowdown.wiki.gg (tools\hunt_items.py)
#   .\scripts\setup.ps1 -NoMaps      skip the blank map images from huntshowdown.wiki.gg (~25 MB, tools\map_images.py)
# In the packaged app (installer or portable zip) Python and the program are already there, and the
# installer makes the shortcuts: only ffmpeg, OBS, the wiki data and the start with Windows are left.
param([switch]$NoObs, [switch]$NoStartup, [switch]$NoItems, [switch]$NoMaps)
$ErrorActionPreference = 'Stop'   # cmdlets only: native programs report through $LASTEXITCODE
$root = Split-Path -Parent $PSScriptRoot   # the checkout (this script lives in scripts\)
Set-Location -LiteralPath $root            # python -m hunt_companion needs the checkout as working folder

$packaged = Test-Path -LiteralPath "$root\Hunt Companion.exe"
if ($packaged) {  # the window closes at the end, so what happened is kept
    $logs = "$env:LOCALAPPDATA\HuntCompanion\logs"
    New-Item -ItemType Directory -Path $logs -Force | Out-Null
    Start-Transcript -LiteralPath "$logs\setup.log" | Out-Null
}
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Warning "winget is missing (App Installer in the Microsoft Store): programs that aren't here yet can't be installed"
}

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -and
    -not (Test-Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg_*")) {
    winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
    if ($LASTEXITCODE -ne 0) { throw "ffmpeg could not be installed (winget exit code $LASTEXITCODE)" }
}

if ($packaged) {
    $vp = "$root\python\python.exe"
    $program = "$root\Hunt Companion.exe"
} else {
$py = "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
if (-not (Test-Path $py)) {
    winget install --id Python.Python.3.12 -e --accept-source-agreements --accept-package-agreements --silent
    if (-not (Test-Path $py)) { throw "Python 3.12 could not be installed (winget exit code $LASTEXITCODE)" }
}

if (-not (Test-Path "$root\venv")) {
    & $py -m venv "$root\venv"
    if ($LASTEXITCODE -ne 0) { throw "could not create the Python environment in $root\venv" }
}
$vp = "$root\venv\Scripts\python.exe"
& $vp -m pip install -q --upgrade pip
if ($LASTEXITCODE -ne 0) { Write-Warning "pip could not upgrade itself; continuing with the installed pip" }
& $vp -m pip install -q -r "$root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "pip could not install requirements.txt (offline?); re-run setup" }

# Our own exe, so Windows shows Hunt Companion instead of Python. Without it pythonw.exe does the job.
try { & "$root\scripts\build_launcher.ps1" } catch { Write-Warning "Hunt Companion.exe was not built: $_" }
$program = "$root\venv\Scripts\Hunt Companion.exe"
if (-not (Test-Path -LiteralPath $program)) { $program = "$root\venv\Scripts\pythonw.exe" }
}

if (-not $NoObs) {
    if (-not (Test-Path "$env:ProgramFiles\obs-studio\bin\64bit\obs64.exe")) {
        winget install --id OBSProject.OBSStudio -e --accept-source-agreements --accept-package-agreements --silent
        if ($LASTEXITCODE -ne 0) { throw "OBS Studio could not be installed (winget exit code $LASTEXITCODE)" }
    }
    # websocket + HuntCompanion profile/scene collection, then a test replay save (closes OBS if open)
    & $vp -m hunt_companion obs-setup
    if ($LASTEXITCODE -ne 0) { throw "OBS setup failed" }
}

# Optional data. Both are idempotent (existing files are kept / the wiki cache is reused) and a
# network failure only warns: the app works without them and has buttons to retry later.
if (-not $NoItems) {
    & $vp "$root\tools\hunt_items.py"
    if ($LASTEXITCODE -ne 0) { Write-Warning "item list not updated; re-run tools\hunt_items.py later" }
}
if (-not $NoMaps) {
    & $vp "$root\tools\map_images.py"
    if ($LASTEXITCODE -ne 0) { Write-Warning "map images incomplete; re-run tools\map_images.py later" }
}

if (-not $packaged) {
$sh = New-Object -ComObject WScript.Shell
# Desktop shortcut for the app; the shortcut's hotkey works system-wide while it is on the desktop.
$app = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Hunt Companion.lnk'))
$app.TargetPath = $program
$app.Arguments = '-m hunt_companion app'
$app.WorkingDirectory = $root
$app.IconLocation = "$root\assets\icon.ico"
$app.Hotkey = 'CTRL+ALT+H'
$app.Description = 'Hunt Companion: match history, stats and fights'
$app.Save()
Write-Host "desktop shortcut 'Hunt Companion' created (Ctrl+Alt+H)"
}

if (-not $NoStartup) {
    # one "Hunt Companion" entry (tray icon + watcher); a start the player switched off stays off
    $starts = & $vp -c "from hunt_companion.app import startup; print(startup.setup())"
    if ($LASTEXITCODE -ne 0) { Write-Warning "could not set up the start with Windows; use Settings > App" }
    if ($starts -eq 'True') {
        Write-Host "Hunt Companion starts with Windows (Settings > App turns it off)"
        & "$root\scripts\start_watcher.bat"
        Write-Host "watcher started; log: $env:LOCALAPPDATA\HuntCompanion\logs\watcher.log"
    } else { Write-Host "Hunt Companion doesn't start with Windows (Settings > App turns it on)" }
}
