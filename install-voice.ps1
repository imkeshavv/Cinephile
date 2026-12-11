param(
    [string]$Python = "python"
)

$ErrorActionPreference = "Stop"
$requirements = Join-Path $PSScriptRoot "backend\requirements-voice.txt"
& $Python -m pip install -r $requirements
Write-Host "Optional local audio dependencies installed. Configure local model paths in .env before enabling listening."
