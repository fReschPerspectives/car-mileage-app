param(
    [string]$BindHost = "127.0.0.1",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "Starting Odometer at http://${BindHost}:${Port}"
uv run uvicorn app.main:app --host $BindHost --port $Port
