# Build "venv\Scripts\Hunt Companion.exe" (launcher\Launcher.cs) with the C# compiler of the .NET
# Framework that ships with Windows. Skipped when the exe is newer than everything it is made from.
param([switch]$Force, [string]$Out)   # -Out: another path for the exe (CI)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$exe = if ($Out) { $Out } else { Join-Path $root 'venv\Scripts\Hunt Companion.exe' }
$sources = 'launcher\Launcher.cs', 'launcher\app.manifest', 'assets\icon.ico', 'hunt_companion\__init__.py' |
    ForEach-Object { Get-Item -LiteralPath (Join-Path $root $_) }
if (-not $Force -and (Test-Path -LiteralPath $exe)) {
    $built = (Get-Item -LiteralPath $exe).LastWriteTime
    if (-not ($sources | Where-Object { $_.LastWriteTime -gt $built })) { Write-Host "launcher is up to date"; return }
}
$csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path -LiteralPath $csc)) { throw "the .NET Framework C# compiler is missing ($csc)" }
$init = Get-Content -LiteralPath (Join-Path $root 'hunt_companion\__init__.py') -Raw
if ($init -notmatch '__version__\s*=\s*"(\d+\.\d+\.\d+)') { throw 'no __version__ in hunt_companion\__init__.py' }
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("hc_launcher_" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    # Windows shows the title as the program's name (Task Manager, Startup apps)
    $info = @"
using System.Reflection;
[assembly: AssemblyTitle("Hunt Companion")]
[assembly: AssemblyProduct("Hunt Companion")]
[assembly: AssemblyDescription("Companion app for Hunt: Showdown 1896")]
[assembly: AssemblyVersion("$($Matches[1]).0")]
"@
    Set-Content -LiteralPath (Join-Path $tmp 'Info.cs') -Value $info -Encoding UTF8
    $new = Join-Path $tmp 'Hunt Companion.exe'
    & $csc /nologo /target:winexe /platform:x64 /optimize+ "/out:$new" "/win32icon:$root\assets\icon.ico" `
        "/win32manifest:$root\launcher\app.manifest" "$root\launcher\Launcher.cs" (Join-Path $tmp 'Info.cs')
    if ($LASTEXITCODE -ne 0) { throw "the launcher did not compile (exit code $LASTEXITCODE)" }
    # A running exe can't be overwritten but can be renamed; the old one goes on the next build.
    Get-ChildItem -LiteralPath (Split-Path $exe) -Filter 'Hunt Companion.exe.*.old' | Remove-Item -Force -ErrorAction SilentlyContinue
    if (Test-Path -LiteralPath $exe) { Move-Item -LiteralPath $exe "$exe.$([guid]::NewGuid().ToString('N')).old" }
    Move-Item -LiteralPath $new $exe
    Get-ChildItem -LiteralPath (Split-Path $exe) -Filter 'Hunt Companion.exe.*.old' | Remove-Item -Force -ErrorAction SilentlyContinue
    Write-Host "built $exe"
} finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
