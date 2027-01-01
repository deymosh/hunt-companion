# CI only: install, use, upgrade and remove what installer\build.ps1 made, on a machine without Hunt Companion.
param([string]$Dist = (Join-Path (Split-Path -Parent $PSScriptRoot) 'dist'))
$ErrorActionPreference = 'Stop'
if (-not $env:CI) { throw 'this installs, stops and removes Hunt Companion: it is meant for CI' }

$app = "$env:LOCALAPPDATA\Programs\Hunt Companion"
$exe = "$app\Hunt Companion.exe"
$setup = Join-Path $Dist 'HuntCompanion-Setup.exe'
$work = Join-Path $env:RUNNER_TEMP 'hc_smoke'
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'Hunt Companion.lnk'
$starts = Join-Path ([Environment]::GetFolderPath('Startup')) 'Hunt Companion.lnk'
New-Item -ItemType Directory -Path $work -Force | Out-Null

function Check([bool]$Ok, [string]$What) { if (-not $Ok) { throw "FAILED: $What" }; Write-Host "ok  $What" }
function Wait-For([scriptblock]$Test, [int]$Seconds = 40) {
    for ($i = 0; $i -lt $Seconds * 2; $i++) { try { if (& $Test) { return $true } } catch { }; Start-Sleep -Milliseconds 500 }
    return $false
}
function Install([string[]]$More = @()) {
    # not -Wait: that also waits for what the installer starts, and the app it opens never ends
    $p = Start-Process -FilePath $setup -PassThru -ArgumentList (@('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/TOOLS=0', "/LOG=$work\setup.log") + $More)
    $null = $p.Handle  # without it Windows PowerShell forgets the exit code
    if (-not $p.WaitForExit(300000)) { Get-Content "$work\setup.log" -Tail 60; throw 'the installer did not end in 5 minutes' }
    if ($p.ExitCode -ne 0) { Get-Content "$work\setup.log" -Tail 60; throw "the installer ended with $($p.ExitCode)" }
}
function Processes([string]$Command) {
    @(Get-CimInstance Win32_Process -Filter "Name = 'Hunt Companion.exe'" | Where-Object CommandLine -match "-m hunt_companion $Command")
}
function Test-App([string]$Program, [string]$Kind, [int]$Port) {
    $base = Join-Path $work "base_$Kind"
    $p = Start-Process -FilePath $Program -PassThru -WorkingDirectory (Split-Path $Program) `
        -ArgumentList '-m', 'hunt_companion', 'app', '--no-window', '--port', $Port, '--base', "`"$base`""
    $url = "http://127.0.0.1:$Port"
    Check (Wait-For { (Invoke-RestMethod "$url/api/status").version }) "the $Kind app answers"
    Check ((Invoke-RestMethod "$url/api/update").kind -eq $Kind) "it knows it is $Kind"
    Check ((Invoke-WebRequest "$url/" -UseBasicParsing).StatusCode -eq 200) 'it serves its page'
    Stop-Process -Id $p.Id -Force
}

Install
Check (Test-Path -LiteralPath $exe) 'the app is installed'
Check (Test-Path -LiteralPath $menu) 'the Start menu entry exists'
Test-App $exe 'installed' 8793
& "$app\python\python.exe" -c "import tkinter, webview, numpy, clr; from hunt_companion import overlay"
Check ($LASTEXITCODE -eq 0) 'Tk, the window and numpy load'

if (Get-Command winget -ErrorAction SilentlyContinue) {
    & powershell -NoProfile -ExecutionPolicy Bypass -File "$app\scripts\setup.ps1" -NoObs -NoStartup -NoItems -NoMaps
    Check ($LASTEXITCODE -eq 0) 'setup.ps1 runs in the installed app'
    & "$app\python\python.exe" -c "import os, sys; from hunt_companion.ffmpeg import FFMPEG; print(FFMPEG); sys.exit(not os.path.exists(FFMPEG))"
    Check ($LASTEXITCODE -eq 0) 'ffmpeg is found without a new PATH'
} else { Write-Host '--  no winget here: ffmpeg not tried' }

# An upgrade, as the app starts it, with the app and the watcher running
Start-Process -FilePath $exe -ArgumentList '-m', 'hunt_companion', 'watcher' -WorkingDirectory $app
Start-Process -FilePath $exe -ArgumentList '-m', 'hunt_companion', 'app', '--tray' -WorkingDirectory $app
Check (Wait-For { (Processes 'watcher') -and (Processes 'app') }) 'the watcher and the tray app run'
$before = (Processes '(app|watcher)').ProcessId
Set-Content -LiteralPath "$app\hunt_companion\left_over.py" -Value '# from an older version'
Install '/OPEN=1'
Check (-not (Test-Path -LiteralPath "$app\hunt_companion\left_over.py")) 'files of the older version are gone'
Check (Wait-For { (Processes 'watcher') -and (Processes 'app') }) 'the upgrade starts both again'
Check (-not ((Processes '(app|watcher)').ProcessId | Where-Object { $_ -in $before })) 'the old processes ended'

$clip = "$env:USERPROFILE\Videos\Hunt Clips\raw\mine.mp4"
New-Item -ItemType Directory -Path (Split-Path $clip) -Force | Out-Null
Set-Content -LiteralPath $clip -Value 'a clip'
Set-Content -LiteralPath $starts -Value 'a shortcut'
# the uninstaller copies itself and returns at once, so its work is waited for
Start-Process -FilePath "$app\unins000.exe" -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait
Check (Wait-For { -not (Test-Path -LiteralPath $app) }) 'nothing is left in its folder'
Check (-not (Processes '(app|watcher|overlay)')) 'nothing of it runs'
Check (-not (Test-Path -LiteralPath $menu)) 'the Start menu entry is gone'
Check (-not (Test-Path -LiteralPath $starts)) 'it no longer starts with Windows'
Check (Test-Path -LiteralPath $clip) 'the clips stay'

Expand-Archive -LiteralPath (Join-Path $Dist 'HuntCompanion-Portable.zip') -DestinationPath "$work\portable copy"
$portable = "$work\portable copy\Hunt Companion"
Test-App "$portable\Hunt Companion.exe" 'portable' 8794
Check (Test-Path -LiteralPath "$portable\Set up ffmpeg and OBS.bat") 'the portable copy can get ffmpeg and OBS'
