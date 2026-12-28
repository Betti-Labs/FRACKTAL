# Fracktal portable Windows installer (no admin rights, no Python needed).
# Usage:
#   powershell -ExecutionPolicy Bypass -File .\install_portable.ps1 [-ProjectDir C:\src\my-project] [-Agent freebuff]
# Installs the bundled fracktal.exe to %LOCALAPPDATA%\Programs\Fracktal, adds a
# Start menu shortcut and saves sample data under %USERPROFILE%\.fracktal.
param(
    [string]$ProjectDir = "",
    [string]$ProjectId = "",
    [string]$Agent = ""
)
$ErrorActionPreference = "Stop"
Write-Host "Fracktal — Infinite projects. Finite context. A Larity Labs product."

$SourceExe = Join-Path $PSScriptRoot "fracktal.exe"
if (-not (Test-Path $SourceExe)) { throw "fracktal.exe not found next to this script." }
$InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Fracktal"
New-Item -ItemType Directory -Force -Path $InstallDir | Out-Null
Copy-Item -Force $SourceExe (Join-Path $InstallDir "fracktal.exe")
if (Test-Path (Join-Path $PSScriptRoot "docs")) {
    Copy-Item -Recurse -Force (Join-Path $PSScriptRoot "docs") (Join-Path $InstallDir "docs")
}
$Exe = Join-Path $InstallDir "fracktal.exe"

# Start menu shortcut
$StartMenu = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
New-Item -ItemType Directory -Force -Path $StartMenu | Out-Null
$Shell = New-Object -ComObject WScript.Shell
foreach ($entry in @(
    @{ Name = "Fracktal Desktop"; Args = "desktop" },
    @{ Name = "Fracktal — Agent setup wizard"; Args = "onboard" },
    @{ Name = "Fracktal Diagnostics"; Args = "diagnostics" }
)) {
    $shortcut = $Shell.CreateShortcut((Join-Path $StartMenu ($entry.Name + ".lnk")))
    $shortcut.TargetPath = $Exe
    $shortcut.Arguments = $entry.Args
    $shortcut.IconLocation = "$Exe,0"
    $shortcut.Description = "Fracktal (A Larity Labs product)"
    $shortcut.Save()
}

if ($ProjectDir) {
    $args = @("setup", "--project-dir", $ProjectDir, "--project-id", $(if ($ProjectId) { $ProjectId } else { Split-Path -Leaf (Resolve-Path $ProjectDir).Path }))
    if ($Agent) { $args += @("--agent", $Agent) }
    & $Exe @args
}
& $Exe diagnostics | Out-Null

Write-Host ""
Write-Host "Fracktal is installed (a Larity Labs product)."
Write-Host "Executable: $Exe"
Write-Host "Uninstall:  remove '$InstallDir' and the Start menu shortcuts. Your memory in %USERPROFILE%\.fracktal is kept."
Write-Host "User data:  $env:USERPROFILE\.fracktal (kept across upgrades and uninstall)"
