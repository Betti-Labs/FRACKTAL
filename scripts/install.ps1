# Fracktal one-command setup for Windows PowerShell.
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\scripts\install.ps1 [-ProjectDir .] [-ProjectId name] [-Agent claude_code]
# Optional environment variables: PYTHON (e.g. py), VENV_DIR, FRACKTAL_DB
param(
    [string]$ProjectDir = ".",
    [string]$ProjectId = "",
    [string]$Agent = ""
)
$ErrorActionPreference = "Stop"
Write-Host "Fracktal — Infinite projects. Finite context. A Larity Labs product."

$RepoDir = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$VenvDir = if ($env:VENV_DIR) { $env:VENV_DIR } else { Join-Path $RepoDir ".venv" }
$PythonExe = Join-Path $VenvDir "Scripts\python.exe"
$ProjectPath = (Resolve-Path $ProjectDir).Path
if (-not $ProjectId) { $ProjectId = Split-Path -Leaf $ProjectPath }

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
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }
& $PythonExe -m pip install -e $RepoDir zstandard brotli
if ($LASTEXITCODE -ne 0) { throw "Fracktal install failed" }

$SetupArgs = @("-m", "fracktal.cli", "setup", "--project-dir", $ProjectPath, "--project-id", $ProjectId)
if ($env:FRACKTAL_DB) { $SetupArgs += @("--db", $env:FRACKTAL_DB) }
if ($Agent) { $SetupArgs += @("--agent", $Agent) }

Write-Host "==> Setting up project '$ProjectId' at $ProjectPath"
& $PythonExe @SetupArgs
if ($LASTEXITCODE -ne 0) { throw "Fracktal setup failed" }

Write-Host "==> Testing the MCP server connection"
& $PythonExe -m fracktal.cli test-connection
if ($LASTEXITCODE -ne 0) {
    Write-Host "Connection test did not pass. Run: `"$PythonExe`" -m fracktal.cli diagnostics"
}

Write-Host ""
Write-Host "Fracktal is installed (a Larity Labs product)."
Write-Host ""
Write-Host "Project: $ProjectPath ($ProjectId)"
Write-Host "Python:  $PythonExe"
if (-not $Agent) {
    Write-Host "Connect an agent: `"$PythonExe`" -m fracktal.cli connect --project-dir `"$ProjectPath`" --agent claude_code"
}
Write-Host "Dashboard: `"$PythonExe`" -m fracktal.cli desktop"
Write-Host "Docs:      docs\beta\quickstart.md"
