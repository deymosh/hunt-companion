# One-time setup (safe to re-run): ffmpeg, Python 3.12 venv, OBS + its configuration, and the
# auto-start watcher.
#   .\scripts\setup.ps1              everything
#   .\scripts\setup.ps1 -NoObs       skip installing/configuring OBS (NVIDIA clips only: Shorts keep the original mix)
#   .\scripts\setup.ps1 -NoStartup   don't start the watcher at logon
#   .\scripts\setup.ps1 -NoMusic     skip the copyright-safe starter music pack (~42 MB, tools\music_pack.py)
#   .\scripts\setup.ps1 -NoItems     skip the item/price list from huntshowdown.wiki.gg (tools\hunt_items.py)
#   .\scripts\setup.ps1 -NoMaps      skip the blank map images from huntshowdown.wiki.gg (~25 MB, tools\map_images.py)
param([switch]$NoObs, [switch]$NoStartup, [switch]$NoMusic, [switch]$NoItems, [switch]$NoMaps)
$ErrorActionPreference = 'Stop'   # cmdlets only: native programs report through $LASTEXITCODE
$root = Split-Path -Parent $PSScriptRoot   # the checkout (this script lives in scripts\)
Set-Location -LiteralPath $root            # python -m hunt_companion needs the checkout as working folder

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue) -and
    -not (Test-Path "$env:LOCALAPPDATA\Microsoft\WinGet\Packages\Gyan.FFmpeg_*")) {
    winget install --id Gyan.FFmpeg -e --accept-source-agreements --accept-package-agreements
}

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

if (-not $NoObs) {
    if (-not (Test-Path "$env:ProgramFiles\obs-studio\bin\64bit\obs64.exe")) {
        winget install --id OBSProject.OBSStudio -e --accept-source-agreements --accept-package-agreements --silent
    }
    # websocket + HuntCompanion profile/scene collection, then a test replay save (closes OBS if open)
    & $vp -m hunt_companion obs-setup
    if ($LASTEXITCODE -ne 0) { throw "OBS setup failed" }
}

# Optional data. Both are idempotent (existing files are kept / the wiki cache is reused) and a
# network failure only warns: the app works without them and has buttons to retry later.
if (-not $NoMusic) {
    & $vp "$root\tools\music_pack.py"
    if ($LASTEXITCODE -ne 0) { Write-Warning "music pack incomplete; re-run tools\music_pack.py later" }
}
if (-not $NoItems) {
    & $vp "$root\tools\hunt_items.py"
    if ($LASTEXITCODE -ne 0) { Write-Warning "item list not updated; re-run tools\hunt_items.py later" }
}
if (-not $NoMaps) {
    & $vp "$root\tools\map_images.py"
    if ($LASTEXITCODE -ne 0) { Write-Warning "map images incomplete; re-run tools\map_images.py later" }
}

$sh = New-Object -ComObject WScript.Shell
# Desktop shortcut for the app; the shortcut's hotkey works system-wide while it is on the desktop.
$app = $sh.CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Hunt Companion.lnk'))
$app.TargetPath = "$root\venv\Scripts\pythonw.exe"
$app.Arguments = '-m hunt_companion app'
$app.WorkingDirectory = $root
$app.IconLocation = "$root\assets\icon.ico"
$app.Hotkey = 'CTRL+ALT+H'
$app.Description = 'Hunt Companion: clips, tracks and Shorts'
$app.Save()
Write-Host "desktop shortcut 'Hunt Companion' created (Ctrl+Alt+H)"

if (-not $NoStartup) {
    $lnk = Join-Path ([Environment]::GetFolderPath('Startup')) 'Hunt Companion watcher.lnk'
    $s = $sh.CreateShortcut($lnk)
    $s.TargetPath = "$root\venv\Scripts\pythonw.exe"
    $s.Arguments = '-m hunt_companion watcher'
    $s.WorkingDirectory = $root
    $s.Description = 'Hunt Companion: turn NVIDIA Highlights into Shorts'
    $s.Save()
    Write-Host "watcher will start at logon ($lnk)"
    & "$root\scripts\start_watcher.bat"
    Write-Host "watcher started; log: $env:LOCALAPPDATA\HuntCompanion\logs\watcher.log"
}
