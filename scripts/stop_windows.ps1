<#
.SYNOPSIS
    Stop FinAlly (Windows / PowerShell).

.DESCRIPTION
    Idempotent: safe to run when nothing is running. The named data volume is
    never removed, so your portfolio, trades and chat history survive.

.EXAMPLE
    .\scripts\stop_windows.ps1
#>
param()

$ErrorActionPreference = "Stop"

$ContainerName = if ($env:FINALLY_CONTAINER) { $env:FINALLY_CONTAINER } else { "finally" }
$VolumeName    = if ($env:FINALLY_VOLUME)    { $env:FINALLY_VOLUME }    else { "finally-data" }

function Die($Message) {
    Write-Host ""
    Write-Host "Error: $Message" -ForegroundColor Red
    Write-Host ""
    exit 1
}

# See scripts/start_windows.ps1 for why docker is called through a wrapper.
function Invoke-Docker([string[]]$DockerArgs) {
    $previous = $ErrorActionPreference
    $ErrorActionPreference = "SilentlyContinue"
    $output = & docker @DockerArgs 2>&1
    $code = $LASTEXITCODE
    $ErrorActionPreference = $previous
    return [pscustomobject]@{ Code = $code; Output = $output }
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    Die "Docker is not installed, so there is nothing to stop."
}

if ((Invoke-Docker @("info")).Code -ne 0) {
    Die "Docker is installed but the daemon is not responding. Start Docker Desktop and try again."
}

if ((Invoke-Docker @("ps", "-aq", "--filter", "name=^$ContainerName$")).Output) {
    Write-Host "Stopping FinAlly..."
    Invoke-Docker @("rm", "-f", $ContainerName) | Out-Null
    Write-Host "FinAlly stopped. Your data is still in the '$VolumeName' volume."
} else {
    Write-Host "FinAlly is not running. Nothing to do."
}

Write-Host ""
Write-Host "To start again:        .\scripts\start_windows.ps1"
Write-Host "To erase saved data:   docker volume rm $VolumeName   (not done here)"
