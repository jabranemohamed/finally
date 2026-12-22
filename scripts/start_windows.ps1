<#
.SYNOPSIS
    Start FinAlly (Windows / PowerShell).

.DESCRIPTION
    Builds the image if it is missing, runs the container with the data volume
    and port mapping, waits for /api/health, then prints the URL.

    Idempotent: running it twice replaces the container and leaves the data
    volume untouched.

.EXAMPLE
    .\scripts\start_windows.ps1
    .\scripts\start_windows.ps1 -Build
    .\scripts\start_windows.ps1 -NoBrowser
#>
# No [CmdletBinding()] on purpose: it would reject the long --build /
# --no-browser spellings that the macOS script uses.
param(
    [switch]$Build,
    [switch]$NoBrowser
)

$ErrorActionPreference = "Stop"

# Accept the same long flags as the macOS script, so the documentation is
# identical on both platforms.
if ($args -contains "--build")      { $Build = $true }
if ($args -contains "--no-browser") { $NoBrowser = $true }

$ImageName     = if ($env:FINALLY_IMAGE)     { $env:FINALLY_IMAGE }     else { "finally" }
$ContainerName = if ($env:FINALLY_CONTAINER) { $env:FINALLY_CONTAINER } else { "finally" }
$VolumeName    = if ($env:FINALLY_VOLUME)    { $env:FINALLY_VOLUME }    else { "finally-data" }
$Port          = if ($env:PORT)              { $env:PORT }              else { "8000" }

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Die($Message) {
    Write-Host ""
    Write-Host "Error: $Message" -ForegroundColor Red
    Write-Host ""
    exit 1
}

# Runs docker quietly and returns its exit code plus captured output. The
# preference juggling matters: in Windows PowerShell 5.1, redirecting a native
# command's stderr while $ErrorActionPreference is "Stop" can raise
# NativeCommandError and swallow our own error messages.
function Invoke-Docker([string[]]$DockerArgs) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    $output = & docker @DockerArgs 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    return [pscustomobject]@{ Code = $code; Output = $output }
}

# --- preflight ------------------------------------------------------------

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Die "Docker is not installed. Install Docker Desktop: https://docs.docker.com/get-docker/"
}

if ((Invoke-Docker @("info")).Code -ne 0) {
    Die "Docker is installed but the daemon is not responding. Start Docker Desktop, wait for it to finish starting, then run this script again."
}

if (-not (Test-Path ".env")) {
    Die @"
.env not found in $RepoRoot.
       Create it and add your OpenRouter key:
           Copy-Item .env.example .env
           notepad .env
"@
}

if (Select-String -Path ".env" -Pattern '^\s*OPENROUTER_API_KEY=\s*(your-openrouter-api-key-here)?\s*$' -Quiet) {
    Write-Host "Warning: OPENROUTER_API_KEY is not set in .env - everything works except the AI chat panel." -ForegroundColor Yellow
    Write-Host ""
}

# --- build ----------------------------------------------------------------

if (-not $Build) {
    if ((Invoke-Docker @("image", "inspect", $ImageName)).Code -ne 0) { $Build = $true }
}

if ($Build) {
    Write-Host "Building the $ImageName image (first build takes a few minutes)..."
    # Called directly, not through Invoke-Docker, so progress streams to the
    # console. Unredirected native output is safe under "Stop".
    docker build -t $ImageName .
    if ($LASTEXITCODE -ne 0) { Die "Docker build failed - see the output above." }
}

# --- run ------------------------------------------------------------------

# Idempotent: remove any container of this name, running or not. The named
# volume is deliberately left alone, so the database survives.
if ((Invoke-Docker @("ps", "-aq", "--filter", "name=^$ContainerName$")).Output) {
    Write-Host "Replacing the existing $ContainerName container (data volume kept)..."
    Invoke-Docker @("rm", "-f", $ContainerName) | Out-Null
}

Write-Host "Starting FinAlly..."
$run = Invoke-Docker @(
    "run", "-d",
    "--name", $ContainerName,
    "-p", "${Port}:8000",
    "-v", "${VolumeName}:/app/db",
    "--env-file", ".env",
    "--restart", "unless-stopped",
    $ImageName
)

if ($run.Code -ne 0) {
    $run.Output | ForEach-Object { Write-Host $_ }
    Die @"
Could not start the container. If the message above mentions the port,
       something else is already listening on $Port. Free it, or run:
           `$env:PORT=8080; .\scripts\start_windows.ps1
"@
}

# --- wait for the app to answer -------------------------------------------

Write-Host -NoNewline "Waiting for the app to come up"
$ready = $false
for ($i = 0; $i -lt 60; $i++) {
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$Port/api/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) { $ready = $true; break }
    } catch {
        # Not up yet.
    }

    if (-not (Invoke-Docker @("ps", "-q", "--filter", "name=^$ContainerName$")).Output) {
        Write-Host ""
        Write-Host ""
        Write-Host "The container exited. Last 40 log lines:"
        (Invoke-Docker @("logs", "--tail", "40", $ContainerName)).Output | ForEach-Object { Write-Host $_ }
        Die "FinAlly failed to start."
    }

    Write-Host -NoNewline "."
    Start-Sleep -Seconds 1
}
Write-Host ""
Write-Host ""

if (-not $ready) {
    Write-Host "The container is running but /api/health did not answer within 60s."
    Write-Host "Last 40 log lines:"
    (Invoke-Docker @("logs", "--tail", "40", $ContainerName)).Output | ForEach-Object { Write-Host $_ }
    Die "FinAlly did not become healthy."
}

Write-Host "FinAlly is running at http://localhost:$Port" -ForegroundColor Green
Write-Host "Stop it with: .\scripts\stop_windows.ps1"
Write-Host ""

if (-not $NoBrowser) {
    Start-Process "http://localhost:$Port"
}
