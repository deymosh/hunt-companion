# Build what a release ships, from a checkout and a full Python 3.12:
#   dist\HuntCompanion-Portable.zip   the app in a folder: unzip and run
#   dist\HuntCompanion-Setup.exe      the same folder in an installer (needs Inno Setup 6)
#   .\installer\build.ps1                  both
#   .\installer\build.ps1 -StageOnly       only dist\Hunt Companion, the folder they are made from
# The Python inside is a copy of the one that runs this script, without its tests and editor. The
# embeddable package from python.org has no Tk, which the status overlay draws with.
param([string]$Python = 'python', [switch]$StageOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$dist = Join-Path $root 'dist'
$stage = Join-Path $dist 'Hunt Companion'

$base = & $Python -c "import sys; assert sys.version_info[:2] == (3, 12), sys.version; print(sys.base_prefix)"
if ($LASTEXITCODE -ne 0) { throw "a Python 3.12 is needed to build from ($Python)" }
$version = & $Python -c "import sys; sys.path.insert(0, sys.argv[1]); import hunt_companion; print(hunt_companion.__version__)" $root
if ($LASTEXITCODE -ne 0) { throw 'no version in hunt_companion\__init__.py' }

function Copy-Tree([string]$From, [string]$To, [string[]]$SkipDirs = @(), [string[]]$SkipFiles = @()) {
    robocopy $From $To /E /NFL /NDL /NJH /NJS /NP /XD __pycache__ @SkipDirs /XF *.pyc @SkipFiles | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "could not copy $From (robocopy $LASTEXITCODE)" }
}

if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
$py = Join-Path $stage 'python'
New-Item -ItemType Directory -Path $py -Force | Out-Null

foreach ($f in 'python.exe', 'python3.dll', 'python312.dll', 'vcruntime140.dll', 'vcruntime140_1.dll', 'LICENSE.txt') {
    Copy-Item -LiteralPath (Join-Path $base $f) -Destination $py
}
Copy-Tree "$base\DLLs" "$py\DLLs" -SkipFiles '_test*.pyd', '_ctypes_test.pyd', '*.ico', '*.cat'
Copy-Tree "$base\Lib" "$py\Lib" -SkipDirs "$base\Lib\site-packages", "$base\Lib\test", "$base\Lib\idlelib",
    "$base\Lib\turtledemo", "$base\Lib\ensurepip", "$base\Lib\lib2to3"
Copy-Tree "$base\tcl" "$py\tcl" -SkipDirs 'demos', 'tzdata' -SkipFiles '*.lib', '*.sh'
# This file makes Python ignore PYTHONPATH, the registry and the working folder, so another Python on
# the PC can't change what the app imports. Paths are relative to it; ".." is the app's folder.
Set-Content -LiteralPath "$py\python312._pth" -Encoding ASCII -Value 'Lib', 'DLLs', 'Lib\site-packages', '..', 'import site'

& $Python -m pip install -q --disable-pip-version-check --no-compile --target "$py\Lib\site-packages" -r "$root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'pip could not install requirements.txt' }
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue -Path "$py\Lib\site-packages\bin", "$py\Lib\site-packages\numpy\tests"

Copy-Tree "$root\hunt_companion" "$stage\hunt_companion"
Copy-Tree "$root\assets" "$stage\assets"
New-Item -ItemType Directory -Path "$stage\tools", "$stage\scripts" | Out-Null
Copy-Item -Path "$root\tools\hunt_items.py", "$root\tools\map_images.py" -Destination "$stage\tools"
Copy-Item -Path "$root\scripts\setup.ps1", "$root\scripts\start_watcher.bat", "$root\scripts\stop_watcher.bat", "$root\scripts\stop_app.ps1" -Destination "$stage\scripts"
Copy-Item -Path "$root\LICENSE", "$root\CHANGELOG.md" -Destination $stage
& "$root\scripts\build_launcher.ps1" -Force -Out "$stage\Hunt Companion.exe"
# Compiled once here instead of on the player's PC. Checked by content, because unzipping changes dates.
& "$py\python.exe" -m compileall -q --invalidation-mode checked-hash "$py\Lib" "$stage\hunt_companion" "$stage\tools"
if ($LASTEXITCODE -ne 0) { throw 'the app does not compile' }

$mb = (Get-ChildItem -LiteralPath $stage -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("staged Hunt Companion {0} in {1} ({2:N0} MB)" -f $version, $stage, $mb)
if ($StageOnly) { return }

# The portable copy gets ffmpeg and OBS through this file; the installer runs setup.ps1 itself.
$zipStage = Join-Path $dist 'portable'
if (Test-Path -LiteralPath $zipStage) { Remove-Item -LiteralPath $zipStage -Recurse -Force }
New-Item -ItemType Directory -Path $zipStage | Out-Null
Copy-Tree $stage "$zipStage\Hunt Companion"   # without __pycache__: unzipping thousands of small files is slow
Copy-Item -LiteralPath "$PSScriptRoot\Set up ffmpeg and OBS.bat" -Destination "$zipStage\Hunt Companion"
$zip = Join-Path $dist 'HuntCompanion-Portable.zip'
if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($zipStage, $zip, [IO.Compression.CompressionLevel]::Optimal, $false)
Remove-Item -LiteralPath $zipStage -Recurse -Force

$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" }
if (-not (Test-Path -LiteralPath $iscc)) { throw 'Inno Setup 6 is missing (winget install JRSoftware.InnoSetup)' }
& $iscc /Q "/DAppVersion=$version" "/DStage=$stage" "/O$dist" "$PSScriptRoot\HuntCompanion.iss"
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed ($LASTEXITCODE)" }
Get-ChildItem -LiteralPath $dist -File | ForEach-Object {
    Write-Host ("{0}  {1:N1} MB  sha256 {2}" -f $_.Name, ($_.Length / 1MB), (Get-FileHash -LiteralPath $_.FullName).Hash.ToLower())
}
