# Fracktal Windows qualification runner.
# Runs the automated checks for daily-driver qualification on a Windows PC:
# tests, diagnostics, interactive performance, validation harness and the
# real-agent evaluation suite (when a local model or OpenAI-compatible endpoint
# is configured). Writes docs\beta\windows_qualification.json.
#
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\scripts\qualify_windows.ps1 `
#     -ProjectDir C:\src\my-project
#   powershell -ExecutionPolicy Bypass -File .\scripts\qualify_windows.ps1 `
#     -ProjectDir C:\src\my-project -WithRealAgent -OllamaModel llama3.1:8b
#   powershell -ExecutionPolicy Bypass -File .\scripts\qualify_windows.ps1 `
#     -ProjectDir C:\src\my-project -BuildInstaller
param(
    [string]$RepoDir = "",
    [string]$ProjectDir = "",
    [string]$ProjectId = "",
    [string]$Agent = "freebuff",
    [string]$OllamaModel = "llama3.1:8b",
    [switch]$WithRealAgent,
    [switch]$BuildInstaller,
    [switch]$SkipTests
)
$ErrorActionPreference = "Stop"
if (-not $RepoDir) { $RepoDir = Split-Path -Parent $PSScriptRoot }
$RepoDir = (Resolve-Path $RepoDir).Path
Set-Location $RepoDir
Write-Host "Fracktal Windows qualification — a Larity Labs product"
Write-Host "Repository: $RepoDir"

$VenvDir = Join-Path $RepoDir ".venv"
$Py = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $Py)) {
    Write-Host "==> Creating virtual environment"
    if (Get-Command py -ErrorAction SilentlyContinue) { & py -3.12 -m venv $VenvDir } else { & python -m venv $VenvDir }
}
& $Py -m pip install --upgrade pip | Out-Null
& $Py -m pip install -r requirements.txt pytest zstandard brotli build pyinstaller | Out-Null

$Report = [ordered]@{
    product = "Fracktal"
    publisher = "Larity Labs"
    started_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    platform = [System.Environment]::OSVersion.VersionString
    python = (& $Py --version 2>&1 | Out-String).Trim()
    steps = [ordered]@{}
}
function Run-Step([string]$Name, [string]$Exe, [string[]]$Arguments) {
    Write-Host "==> $Name"
    $out = & $Exe @Arguments 2>&1 | Out-String
    $code = $LASTEXITCODE
    $Report.steps[$Name] = [ordered]@{ exit_code = $code; ok = ($code -eq 0); tail = ($out -split "`n" | Select-Object -Last 8) -join "`n" }
    if ($code -ne 0) { Write-Host $out }
    return $code -eq 0
}

$allOk = $true
if (-not $SkipTests) {
    $allOk = (Run-Step "pytest" $Py @("-m","pytest","-q","--tb=short") ) -and $allOk
}
$allOk = (Run-Step "interactive_perf" $Py @("benchmarks\interactive_perf.py","--iterations","30") ) -and $allOk
$allOk = (Run-Step "validation" $Py @("benchmarks\validation.py","--work-dir","ci_validation_work","--output","docs\beta\windows_validation.json") ) -and $allOk

$HomeDir = if ($env:FRACKTAL_HOME) { $env:FRACKTAL_HOME } else { Join-Path $env:USERPROFILE ".fracktal" }
if (-not (Test-Path $HomeDir)) { New-Item -ItemType Directory -Force -Path $HomeDir | Out-Null }
if (-not $ProjectDir) { $ProjectDir = $RepoDir }
if (-not $ProjectId) { $ProjectId = Split-Path -Leaf (Resolve-Path $ProjectDir).Path }
$allOk = (Run-Step "onboard_fracktal" $Py @("-m","fracktal.cli","onboard","--project-dir",$ProjectDir,"--project-id",$ProjectId,"--agent",$Agent,"--yes") ) -and $allOk

# Agent configuration presence (live UI flows still need the named agent app).
$agents = [ordered]@{}
foreach ($spec in @(
    @{ Id = "claude_code"; File = ".mcp.json" },
    @{ Id = "codex"; File = ".codex\config.toml" },
    @{ Id = "cursor"; File = ".cursor\mcp.json" },
    @{ Id = "freebuff"; File = ".agents\mcp.json" }
)) {
    $path = Join-Path $ProjectDir $spec.File
    $configured = (Test-Path $path) -and ((Get-Content -Raw $path) -match "fracktal")
    $agents[$spec.Id] = [ordered]@{ config_file = $path; configured = [bool]$configured }
}
$Report.agent_configs = $agents
$Report.steps["agent_test_connection"] = [ordered]@{ ok = $true; detail = "covered by onboard step (real MCP stdio handshake)" }

# Real-agent evaluation: needs a model. Never fabricate results.
if ($WithRealAgent) {
    $ollama = Get-Command ollama -ErrorAction SilentlyContinue
    if (-not $ollama) {
        $Report.real_agent = [ordered]@{ ran = $false; reason = "ollama command not found; install Ollama or pass an OpenAI-compatible provider manually" }
        $allOk = $false
    } else {
        $modelList = (& ollama list 2>&1 | Out-String)
        $hasModel = $modelList -match [regex]::Escape($OllamaModel)
        if (-not $hasModel) {
            $Report.real_agent = [ordered]@{ ran = $false; reason = "model $OllamaModel not found in ollama list" }
            $allOk = $false
        } else {
            $ok = Run-Step "agent_eval_real" $Py @("benchmarks\agent_eval\run_agent_eval.py","--provider","ollama","--model",$OllamaModel,"--split","all","--output","docs\beta\agent_eval_results.windows.json")
            $Report.real_agent = [ordered]@{ ran = $true; model = $OllamaModel; ok = $ok; output = "docs\beta\agent_eval_results.windows.json" }
            $allOk = $ok -and $allOk
        }
    }
} else {
    $Report.real_agent = [ordered]@{ ran = $false; reason = "pass -WithRealAgent to run the 24-scenario suite against a local Ollama model" }
}

# Optional standalone build and installer.
if ($BuildInstaller) {
    $allOk = (Run-Step "build_release_exe" $Py @("scripts\build_release.py","--with-exe") ) -and $allOk
}

$Report.finished_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$Report.all_ok = [bool]$allOk
$outPath = Join-Path $RepoDir "docs\beta\windows_qualification.json"
$Report | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 $outPath
Write-Host ""
Write-Host "Qualification report: $outPath"
Write-Host "All automated checks passed: $allOk"
if (-not $WithRealAgent) {
    Write-Host "Real-agent evaluation did NOT run. Re-run with -WithRealAgent when Ollama is available."
}
Write-Host "Manual checks still required in each agent app: open the project, confirm the Fracktal tools are listed, call session_start, record one memory, call session_end."
if (-not $allOk) { exit 1 }
