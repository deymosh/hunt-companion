# Stop the app, the watcher and the overlay before the installer replaces or removes their files.
#   -App DIR   the copy in DIR
#   -Any       and any other copy of this user (a checkout)
# Exit code 10: a watcher was running, so an update starts it again.
param([Parameter(Mandatory = $true)][string]$App, [switch]$Any)
$dir = $App.TrimEnd('\') + '\'
$found = @(Get-CimInstance Win32_Process -Filter "Name = 'Hunt Companion.exe' OR Name = 'python.exe' OR Name = 'pythonw.exe'" |
    Where-Object {
        ($_.ExecutablePath -and $_.ExecutablePath.StartsWith($dir, [StringComparison]::OrdinalIgnoreCase)) -or
        ($Any -and $_.CommandLine -match '-m hunt_companion (app|watcher|overlay)')
    })
$watcher = @($found | Where-Object CommandLine -match '-m hunt_companion watcher').Count -gt 0
$found | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
if ($found) { Wait-Process -Id $found.ProcessId -Timeout 10 -ErrorAction SilentlyContinue }
if ($watcher) { exit 10 }
exit 0
