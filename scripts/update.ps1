# Update Hunt Companion to a published release (the app's update button runs this in its own console).
#   .\scripts\update.ps1 -Tag v0.2.0
# A developer checkout is never touched: on a branch or with uncommitted changes it stops and asks
# for git. A zip install (no .git) downloads the release archive over the checkout and runs setup.
# The download (or git fetch) happens before anything is stopped, and once the app and watcher are
# stopped every failure restarts them. While OBS is open (e.g. Hunt is running) setup leaves OBS
# alone: its configuration is checked the next time setup runs with OBS closed.
# -NoSetup skips scripts\setup.ps1, -NoRestart leaves everything stopped, -NoPause skips the final
# Enter prompt.
param(
    [Parameter(Mandatory = $true)][string]$Tag,
    [string]$Repo = 'deymosh/hunt-companion',
    [switch]$NoSetup,
    [switch]$NoRestart,
    [switch]$NoPause,
    [string]$Root = ''
)
$ErrorActionPreference = 'Stop'

function PauseEnd {
    if (-not $NoPause) { Read-Host 'Press Enter to close' | Out-Null }
}

# pythonw.exe runs the app and watcher when our own exe couldn't be built
$processNames = "Name = 'Hunt Companion.exe' OR Name = 'python.exe' OR Name = 'pythonw.exe'"
$script:stopped = $false   # set once the app and watcher are stopped: a failure restarts them

function Restart {
    if ($NoRestart -or -not $script:stopped) { return }
    $script:stopped = $false
    $program = Join-Path $Root 'venv\Scripts\Hunt Companion.exe'
    if (-not (Test-Path -LiteralPath $program)) { $program = Join-Path $Root 'venv\Scripts\pythonw.exe' }
    if (-not (Test-Path -LiteralPath $program)) {
        Write-Host "No Python environment at $program; run scripts\setup.ps1." -ForegroundColor Red
        return
    }
    $running = @(Get-CimInstance Win32_Process -Filter $processNames |
                 Where-Object { $_.CommandLine -match '-m hunt_companion watcher' })
    if ($running.Count -eq 0) { & (Join-Path $Root 'scripts\start_watcher.bat') }
    Write-Host 'Starting Hunt Companion...'
    Start-Process -FilePath $program -ArgumentList '-m', 'hunt_companion', 'app' -WorkingDirectory $Root
}

function Fail([string]$Message) {
    Write-Host ''
    Write-Host "Update stopped: $Message" -ForegroundColor Red
    Restart
    PauseEnd
    exit 1
}

try {
    if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }   # this script lives in scripts\
    $Root = (Resolve-Path -LiteralPath $Root).Path
    if (-not (Test-Path -LiteralPath (Join-Path $Root 'hunt_companion'))) {
        Fail "$Root does not look like the Hunt Companion checkout."
    }
    if ($Tag -notmatch '^v\d+\.\d+\.\d+$') {
        Fail "Invalid tag '$Tag': expected v<major>.<minor>.<patch>, e.g. v0.2.0."
    }

    Write-Host "Hunt Companion update to $Tag" -ForegroundColor Cyan
    Write-Host "Folder: $Root"

    # Pre-flight: refuse a developer checkout before stopping anything, so a refusal changes nothing.
    $isGit = Test-Path -LiteralPath (Join-Path $Root '.git')
    if ($isGit) {
        if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
            Fail "This is a git checkout but git is not installed; update it with git."
        }
        $branch = & git -C $Root symbolic-ref -q --short HEAD 2>$null
        if ($LASTEXITCODE -eq 0 -and $branch) {
            Fail ("This checkout is on branch {0}: update it with git (git pull, or git checkout {1})." -f $branch, $Tag)
        }
        $dirty = & git -C $Root status --porcelain 2>$null
        if ($LASTEXITCODE -ne 0) {
            Fail "git status failed in $Root."
        }
        if ($dirty) {
            Fail "This checkout has uncommitted changes: commit or stash them, then update with git."
        }
    }

    # Fetch or download before stopping anything, so a network failure changes nothing.
    $temp = $null
    if ($isGit) {
        Write-Host 'Fetching the release...'
        & git -C $Root fetch --tags --force origin
        if ($LASTEXITCODE -ne 0) { Fail 'git fetch failed.' }
        & git -C $Root rev-parse -q --verify "refs/tags/$Tag" | Out-Null
        if ($LASTEXITCODE -ne 0) { Fail "No tag $Tag in the repository." }
    } else {
        $temp = Join-Path ([System.IO.Path]::GetTempPath()) ('hunt-companion-' + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $temp | Out-Null
        $zip = Join-Path $temp 'release.zip'
        $url = "https://github.com/$Repo/archive/refs/tags/$Tag.zip"
        Write-Host "Downloading $url"
        try {
            Invoke-WebRequest -Uri $url -OutFile $zip -UseBasicParsing
        } catch {
            Fail "Could not download $url ($($_.Exception.Message)). Is $Tag a published release?"
        }
        $stream = [System.IO.File]::OpenRead($zip)
        try {
            $head = New-Object byte[] 2
            $read = $stream.Read($head, 0, 2)
        } finally {
            $stream.Close()
        }
        if ($read -lt 2 -or $head[0] -ne 0x50 -or $head[1] -ne 0x4B) {  # 'PK'
            Fail 'The download is not a zip: GitHub answered with an error page instead of the release.'
        }
        $unpacked = Join-Path $temp 'src'
        Expand-Archive -LiteralPath $zip -DestinationPath $unpacked -Force
        $src = Get-ChildItem -LiteralPath $unpacked -Directory | Select-Object -First 1
        if (-not $src) { Fail 'The release archive contains no folder.' }
        if (-not (Test-Path -LiteralPath (Join-Path $src.FullName 'hunt_companion'))) {
            Fail 'The release archive does not contain Hunt Companion.'
        }
    }

    # Stop the watcher and the app; both hold files and their own port/mutex.
    Write-Host 'Stopping Hunt Companion...'
    $script:stopped = $true
    $stopWatcher = Join-Path $Root 'scripts\stop_watcher.bat'
    if (Test-Path -LiteralPath $stopWatcher) { & $stopWatcher }
    Get-CimInstance Win32_Process -Filter $processNames |
        Where-Object { $_.CommandLine -match '-m hunt_companion app' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        $alive = @(Get-CimInstance Win32_Process -Filter $processNames |
                   Where-Object { $_.CommandLine -match '-m hunt_companion (app|watcher)' })
        if ($alive.Count -eq 0) { break }
        Start-Sleep -Milliseconds 250
    }
    if ($alive.Count -gt 0) {
        Write-Host "warning: $($alive.Count) Hunt Companion process(es) still running" -ForegroundColor Yellow
    }

    if ($isGit) {
        Write-Host 'Updating the checkout...'
        & git -C $Root checkout --detach $Tag
        if ($LASTEXITCODE -ne 0) { Fail "git checkout $Tag failed." }
    } else {
        Write-Host "Copying $(Split-Path -Leaf $src.FullName) over $Root"
        & robocopy $src.FullName $Root /E /XD venv .git __pycache__ /NFL /NDL /NJH /NJS /NP
        if ($LASTEXITCODE -ge 8) { Fail "robocopy failed (exit code $LASTEXITCODE)." }
    }

    if (-not $NoSetup) {
        Write-Host 'Running setup (requirements and shortcuts; your settings are kept)...'
        $setupArgs = @{}
        if ($NoRestart) { $setupArgs.NoStartup = $true }   # setup would start the watcher
        if (Get-Process -Name obs64 -ErrorAction SilentlyContinue) {
            Write-Host 'OBS is open: its configuration is left as it is.' -ForegroundColor Yellow
            $setupArgs.NoObs = $true
        }
        & (Join-Path $Root 'scripts\setup.ps1') @setupArgs
    }
    Restart

    Write-Host "Hunt Companion $Tag is installed." -ForegroundColor Green
} catch {
    Fail $_.Exception.Message
} finally {
    if ($temp) { Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue }
}
PauseEnd
