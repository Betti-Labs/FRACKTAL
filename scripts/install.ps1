# Fracktal one-command setup for Windows PowerShell.
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 [-ProjectId myproject]
# Optional environment variables: PYTHON (e.g. py), FRACKTAL_DB
param(
    [string]$ProjectId = ""
)
$ErrorActionPreference = "Stop"

$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location $RepoDir

if (-not $ProjectId) { $ProjectId = Split-Path -Leaf (Get-Location) }
$VenvDir = if ($env:VENV_DIR) { $env:VENV_DIR } else { Join-Path $RepoDir ".venv" }
$PythonExe = if ($env:VENV_DIR) { Join-Path $VenvDir "Scripts\python.exe" } else { Join-Path $VenvDir "Scripts\python.exe" }
if ($env:FRACKTAL_DB) {
    $DbPath = $env:FRACKTAL_DB
} else {
    $DbPath = Join-Path $env:USERPROFILE ".fracktal\memory.db"
}

Write-Host "==> Creating virtual environment at $VenvDir"
if ($env:PYTHON) {
    & $env:PYTHON -m venv $VenvDir
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -m venv $VenvDir
} else {
    & python -m venv $VenvDir
}
if ($LASTEXITCODE -ne 0) { throw "Failed to create virtual environment" }
& $PythonExe -m pip install --upgrade pip | Out-Null
& $PythonExe -m pip install -e . pytest zstandard brotli

Write-Host "==> Initializing project '$ProjectId' at $DbPath"
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $DbPath) | Out-Null
& $PythonExe -m fracktal.cli init --project-id $ProjectId --db $DbPath

Write-Host ""
Write-Host "Fracktal is installed."
Write-Host ""
Write-Host "Database: $DbPath"
Write-Host "Python:   $PythonExe"
Write-Host "Server:   `$env:FRACKTAL_DB='$DbPath'; & '$PythonExe' -m mcp_server.server"
Write-Host ""
Write-Host "Add this server to your MCP client (see examples/clients/), then call:"
Write-Host "  restore_working_set(project_id='$ProjectId')"
