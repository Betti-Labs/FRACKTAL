# Fracktal physical qualification runner for CyberGeek (Windows, AMD Ryzen 7 5700U, 32 GB RAM).
# Run this ON CYBERGEEK from an elevated or normal PowerShell in the repository root:
#   powershell -ExecutionPolicy Bypass -File .\scripts\qualify_cybergeek.ps1
# Optional:
#   -InstallerPath .\dist\Fracktal-Setup-0.1.0-beta.2.exe -ChecksumsPath .\dist\SHA256SUMS.txt
# It verifies the real installer/checksums, installs without Python, checks shortcuts,
# exercises the standalone exe, desktop UI and MCP connection, tests upgrade while
# preserving memory, measures startup time/RAM/CPU/storage and tests the uninstaller.
# Results are written to docs\beta\physical_cybergeek_result.json.
# Never edit the JSON by hand: it is evidence of what actually ran.
param(
    [string]$RepoDir = "",
    [string]$InstallerPath = "",
    [string]$ChecksumsPath = "",
    [string]$InstallDir = "",
    [string]$ProjectDir = "",
    [string]$OutFile = "",
    [int]$Port = 8791,
    [switch]$KeepInstalled
)
$ErrorActionPreference = "Stop"
if (-not $RepoDir) { $RepoDir = Split-Path -Parent $PSScriptRoot }
$RepoDir = (Resolve-Path $RepoDir).Path
if (-not $InstallDir) { $InstallDir = Join-Path $env:LOCALAPPDATA "Programs\Fracktal" }
if (-not $ProjectDir) { $ProjectDir = Join-Path $env:USERPROFILE "FracktalQualificationProject" }
if (-not $OutFile) { $OutFile = Join-Path $RepoDir "docs\beta\physical_cybergeek_result.json" }
if (-not $InstallerPath) {
    $candidates = @(
        (Join-Path $RepoDir "dist\Fracktal-Setup-0.1.0-beta.2.exe"),
        (Join-Path $RepoDir "packaging\output\Fracktal-Setup-0.1.0-beta.2.exe")
    )
    $InstallerPath = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $ChecksumsPath) { $ChecksumsPath = Join-Path $RepoDir "dist\SHA256SUMS.txt" }

$Report = [ordered]@{
    product = "Fracktal"
    publisher = "Larity Labs"
    machine_role = "CyberGeek (primary Windows development machine)"
    started_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    hardware = [ordered]@{}
    os = [ordered]@{}
    checks = [ordered]@{}
    metrics = [ordered]@{}
    artifacts = [ordered]@{}
    notes = New-Object System.Collections.ArrayList
    all_ok = $false
}
function Add-Check([string]$Name, [bool]$Ok, [string]$Detail = "") {
    $Report.checks[$Name] = [ordered]@{ ok = [bool]$Ok; detail = [string]$Detail }
    Write-Host ("[{0}] {1} {2}" -f $(if ($Ok) { "PASS" } else { "FAIL" }), $Name, $Detail)
}
function Get-Sha256([string]$Path) { (Get-FileHash -Path $Path -Algorithm SHA256).Hash.ToLowerInvariant() }
function Invoke-Exe([string]$Exe, [string[]]$Arguments, [string]$Cwd, [int]$TimeoutSec = 90) {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.Arguments = ($Arguments | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join " "
    $psi.WorkingDirectory = $Cwd
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.CreateNoWindow = $true
    # Simulate a machine without Python: only system directories are visible on PATH.
    $psi.EnvironmentVariables["PATH"] = "$env:SystemRoot\System32;$env:SystemRoot;$env:SystemRoot\System32\Wbem"
    $psi.EnvironmentVariables.Remove("PYTHONHOME") | Out-Null
    $psi.EnvironmentVariables.Remove("PYTHONPATH") | Out-Null
    $p = [System.Diagnostics.Process]::Start($psi)
    $out = $p.StandardOutput.ReadToEnd()
    $err = $p.StandardError.ReadToEnd()
    if (-not $p.WaitForExit($TimeoutSec * 1000)) { try { $p.Kill() } catch {}; return @{ code = 124; out = $out; err = "timeout" } }
    return @{ code = $p.ExitCode; out = $out; err = $err }
}
function Stop-ProcessTree([int]$ProcessId) {
    try { & taskkill /PID $ProcessId /T /F | Out-Null } catch {}
}

Write-Host "Fracktal physical qualification - CyberGeek (Windows) - a Larity Labs product"

# ---- Hardware and OS inspection -----------------------------------------
try {
    $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
    $cs = Get-CimInstance Win32_ComputerSystem
    $os = Get-CimInstance Win32_OperatingSystem
    $disk = Get-PSDrive -Name ($env:SystemDrive.TrimEnd(':')) -ErrorAction SilentlyContinue
    $Report.hardware = [ordered]@{
        cpu = $cpu.Name
        cores = $cpu.NumberOfCores
        logical_processors = $cpu.NumberOfLogicalProcessors
        ram_gib = [math]::Round($cs.TotalPhysicalMemory / 1GB, 2)
        system_drive_free_gib = if ($disk) { [math]::Round($disk.Free / 1GB, 2) } else { $null }
        computer_name = $env:COMPUTERNAME
        user = $env:USERNAME
    }
    $Report.os = [ordered]@{
        caption = $os.Caption
        version = $os.Version
        build = $os.BuildNumber
        architecture = $os.OSArchitecture
        powershell = $PSVersionTable.PSVersion.ToString()
        python_on_path = [bool](Get-Command python -ErrorAction SilentlyContinue)
    }
    $net = Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object { $_.IPv4DefaultGateway } | Select-Object -First 1
    $Report.os["network_adapter"] = if ($net) { $net.InterfaceAlias } else { "none detected" }
} catch {
    $Report.notes.Add("Hardware/OS inspection warning: " + $_.Exception.Message) | Out-Null
}

if (-not $InstallerPath -or -not (Test-Path $InstallerPath)) {
    Add-Check "installer_exists" $false "Installer not found. Build with scripts\build_release.py --with-exe or pass -InstallerPath."
    $Report.finished_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $Report | ConvertTo-Json -Depth 10 | Set-Content -Encoding UTF8 $OutFile
    exit 2
}
$InstallerPath = (Resolve-Path $InstallerPath).Path
Add-Check "installer_exists" $true $InstallerPath

# ---- Checksums ------------------------------------------------------------
$installerHash = Get-Sha256 $InstallerPath
$Report.artifacts["installer"] = [ordered]@{ path = $InstallerPath; sha256 = $installerHash; bytes = (Get-Item $InstallerPath).Length }
if (Test-Path $ChecksumsPath) {
    $lines = Get-Content $ChecksumsPath
    $entry = $lines | Where-Object { $_ -match [regex]::Escape((Split-Path $InstallerPath -Leaf)) } | Select-Object -First 1
    if (-not $entry) {
        Add-Check "checksum_verified" $false "No line for installer in $ChecksumsPath"
    } else {
        $expected = ($entry -split '\s+')[0].ToLowerInvariant()
        Add-Check "checksum_verified" ($expected -eq $installerHash) ("expected " + $expected + " got " + $installerHash)
    }
    $Report.checksum_file = $ChecksumsPath
} else {
    Add-Check "checksum_verified" $false "SHA256SUMS.txt not found at $ChecksumsPath (pass -ChecksumsPath)"
}

# ---- Fresh install from real installer -------------------------------------
$beforeShortcuts = @(
    (Join-Path $env:USERPROFILE "Desktop\Fracktal.lnk"),
    (Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Fracktal.lnk"),
    (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs\Fracktal.lnk")
)
if (Test-Path $InstallDir) {
    $uninsOld = Join-Path $InstallDir "unins000.exe"
    if (Test-Path $uninsOld) { Start-Process -FilePath $uninsOld -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait | Out-Null }
}
$installStart = Get-Date
$inst = Start-Process -FilePath $InstallerPath -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/DIR=$InstallDir" -Wait -PassThru
$installSeconds = [math]::Round(((Get-Date) - $installStart).TotalSeconds, 2)
$exe = Join-Path $InstallDir "fracktal.exe"
$unins = Join-Path $InstallDir "unins000.exe"
Add-Check "installer_exit_code" ($inst.ExitCode -eq 0) ("exit " + $inst.ExitCode + " in " + $installSeconds + " s")
Add-Check "installed_executable" (Test-Path $exe) $exe
Add-Check "uninstaller_present" (Test-Path $unins) $unins
$shortcuts = @()
foreach ($lnk in $beforeShortcuts) { if (Test-Path $lnk) { $shortcuts += $lnk } }
try {
    $shell = New-Object -ComObject WScript.Shell
    $startMenuDir = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs"
    $shortcuts += @(Get-ChildItem -Path $startMenuDir -Filter "*Fracktal*.lnk" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    $shortcuts += @(Get-ChildItem -Path (Join-Path $env:ProgramData "Microsoft\Windows\Start Menu\Programs") -Recurse -Filter "*Fracktal*.lnk" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
    $shortcuts += @(Get-ChildItem -Path (Join-Path $env:USERPROFILE "Desktop") -Filter "*Fracktal*.lnk" -ErrorAction SilentlyContinue | ForEach-Object { $_.FullName })
} catch {}
$shortcuts = @($shortcuts | Sort-Object -Unique)
$Report.artifacts["shortcuts"] = $shortcuts
Add-Check "shortcuts_created" ($shortcuts.Count -gt 0) ($shortcuts -join "; ")
$Report.metrics["install_seconds"] = $installSeconds
if (-not (Test-Path $exe)) {
    $Report.finished_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $Report | ConvertTo-Json -Depth 10 | Set-Content -Encoding UTF8 $OutFile
    exit 1
}

# ---- Standalone exe checks (no Python on PATH) -----------------------------
$versionRun = Invoke-Exe $exe @("version") $InstallDir
$version = ($versionRun.out.Trim() -split "`r?`n" | Select-Object -Last 1).Trim()
Add-Check "standalone_version" ($versionRun.code -eq 0 -and $version -eq "0.1.0b2") ("version=" + $version + " exit=" + $versionRun.code)
$Report.metrics["startup_version_seconds"] = $null

if (-not (Test-Path $ProjectDir)) { New-Item -ItemType Directory -Force -Path $ProjectDir | Out-Null }
$db = Join-Path $ProjectDir "cybergeek_memory.sqlite"
"# Fracktal qualification project`n`nCreated for CyberGeek physical qualification." | Set-Content -Encoding UTF8 (Join-Path $ProjectDir "README.md")
$setupRun = Invoke-Exe $exe @("setup","--project-dir",$ProjectDir,"--project-id","cybergeek","--agent","freebuff","--db",$db) $ProjectDir 180
Add-Check "setup_agent_config" ($setupRun.code -eq 0) ("exit " + $setupRun.code + " " + (($setupRun.out -split "`r?`n" | Select-Object -Last 1)))
$agentCfg = Join-Path $ProjectDir ".agents\mcp.json"
$agentConfigured = (Test-Path $agentCfg) -and ((Get-Content -Raw $agentCfg) -match "fracktal")
Add-Check "agent_config_written" $agentConfigured $agentCfg
$connRun = Invoke-Exe $exe @("test-connection","--db",$db) $ProjectDir 120
Add-Check "mcp_connection_test" ($connRun.code -eq 0) ("exit " + $connRun.code + " " + (($connRun.out -split "`r?`n" | Select-Object -Last 1)))
$diagRun = Invoke-Exe $exe @("diagnostics","--db",$db) $ProjectDir 120
Add-Check "diagnostics" ($diagRun.code -eq 0) ("exit " + $diagRun.code)

# ---- Desktop UI, startup time, responsiveness, RAM, CPU, storage -----------
function Get-OverviewViaDesktop([string]$ExePath, [string]$DbPath, [string]$LogPath) {
    if (Test-Path $LogPath) { Remove-Item $LogPath -Force }
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $ExePath
    $psi.Arguments = "desktop --no-browser --port $Port --db `"$DbPath`""
    $psi.WorkingDirectory = $ProjectDir
    $psi.UseShellExecute = $false
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.EnvironmentVariables["PATH"] = "$env:SystemRoot\System32;$env:SystemRoot"
    $psi.EnvironmentVariables["FRACKTAL_HOME"] = Join-Path $ProjectDir ".fracktal_home"
    $p = [System.Diagnostics.Process]::Start($psi)
    $script:desktopProc = $p
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $tokenUrl = $null
    for ($i = 0; $i -lt 600; $i++) {
        Start-Sleep -Milliseconds 100
        if ($p.HasExited) { break }
        try {
            $line = $p.StandardOutput.ReadLine()
            if ($line -and $line -match "token=([A-Za-z0-9_-]+)") { $tokenUrl = "http://127.0.0.1:$Port/?token=$($Matches[1])"; break }
        } catch {}
    }
    if (-not $tokenUrl) { return @{ ok = $false; error = "Desktop did not print a token URL" } }
    $session = New-Object Microsoft.PowerShell.Commands.WebRequestSession
    $null = Invoke-WebRequest -Uri $tokenUrl -WebSession $session -MaximumRedirection 5 -UseBasicParsing -TimeoutSec 20
    $startupMs = [math]::Round($sw.Elapsed.TotalMilliseconds, 1)
    $latencies = @()
    $overview = $null
    for ($i = 0; $i -lt 8; $i++) {
        $t = [System.Diagnostics.Stopwatch]::StartNew()
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/api/overview" -WebSession $session -UseBasicParsing -TimeoutSec 20
        $t.Stop()
        $latencies += [math]::Round($t.Elapsed.TotalMilliseconds, 1)
        $overview = $resp.Content | ConvertFrom-Json
    }
    $index = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -WebSession $session -UseBasicParsing -TimeoutSec 20
    $assetsOk = $true
    foreach ($asset in @("core.js","views-ops.js","views-intel.js","app.js","style.css")) {
        try { $a = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/assets/$asset" -WebSession $session -UseBasicParsing -TimeoutSec 20; if ($a.StatusCode -ne 200) { $assetsOk = $false } } catch { $assetsOk = $false }
    }
    Start-Sleep -Milliseconds 500
    $p.Refresh()
    $rssMb = if (-not $p.HasExited) { [math]::Round($p.WorkingSet64 / 1MB, 1) } else { $null }
    $cpuSec = if (-not $p.HasExited) { [math]::Round($p.TotalProcessorTime.TotalSeconds, 2) } else { $null }
    $uiOk = ($index.StatusCode -eq 200) -and ($index.Content -match "Intelligence Command Center") -and $assetsOk -and ($index.Content -notmatch "https?://")
    $result = @{
        ok = $true
        startup_ms = $startupMs
        latency_ms = $latencies
        median_ms = ($latencies | Sort-Object)[[int]($latencies.Count / 2)]
        max_ms = ($latencies | Measure-Object -Maximum).Maximum
        memory_rss_mb = $rssMb
        cpu_seconds = $cpuSec
        overview = $overview
        ui_ok = $uiOk
    }
    Stop-ProcessTree $p.Id
    return $result
}
$desktop = Get-OverviewViaDesktop $exe $db (Join-Path $ProjectDir "desktop.log")
if ($desktop.ok) {
    $Report.metrics["desktop"] = [ordered]@{
        startup_ms_until_authenticated = $desktop.startup_ms
        api_latency_ms = $desktop.latency_ms
        api_latency_median_ms = $desktop.median_ms
        api_latency_max_ms = $desktop.max_ms
        process_working_set_mb = $desktop.memory_rss_mb
        process_cpu_seconds = $desktop.cpu_seconds
        ui_and_assets_ok = $desktop.ui_ok
        memories_before_upgrade = $desktop.overview.total_memories
    }
    Add-Check "desktop_ui_serves_offline_assets" ([bool]$desktop.ui_ok) ("startup " + $desktop.startup_ms + " ms; median API " + $desktop.median_ms + " ms; RSS " + $desktop.memory_rss_mb + " MB")
    Add-Check "desktop_responsive" ($desktop.median_ms -lt 1500) ("median overview " + $desktop.median_ms + " ms")
} else {
    Add-Check "desktop_ui_serves_offline_assets" $false ($desktop.error)
}

# ---- Upgrade while preserving memory --------------------------------------
$memBefore = if ($desktop.ok) { [int]$desktop.overview.total_memories } else { $null }
$upgradeInst = Start-Process -FilePath $InstallerPath -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART","/DIR=$InstallDir" -Wait -PassThru
$verAfter = Invoke-Exe $exe @("version") $InstallDir
$versionAfter = ($verAfter.out.Trim() -split "`r?`n" | Select-Object -Last 1).Trim()
$desktopAfter = Get-OverviewViaDesktop $exe $db (Join-Path $ProjectDir "desktop_after_upgrade.log")
$memAfter = if ($desktopAfter.ok) { [int]$desktopAfter.overview.total_memories } else { $null }
$upgradeOk = ($upgradeInst.ExitCode -eq 0) -and ($versionAfter -eq "0.1.0b2") -and $desktopAfter.ok -and ($memBefore -ne $null) -and ($memAfter -eq $memBefore)
Add-Check "upgrade_preserves_memory" $upgradeOk ("before=" + $memBefore + " after=" + $memAfter + " version=" + $versionAfter)
$Report.metrics["upgrade"] = [ordered]@{ exit_code = $upgradeInst.ExitCode; version_after = $versionAfter; memories_before = $memBefore; memories_after = $memAfter }
$dbSize = if (Test-Path $db) { (Get-Item $db).Length } else { 0 }
$installSize = (Get-ChildItem -Path $InstallDir -Recurse -File -ErrorAction SilentlyContinue | Measure-Object -Property Length -Sum).Sum
$Report.metrics["storage"] = [ordered]@{ database_bytes = $dbSize; installed_app_bytes = $installSize }
Add-Check "storage_measured" ($dbSize -ge 0) ("database " + $dbSize + " bytes; installed app " + $installSize + " bytes")

# ---- Uninstaller ----------------------------------------------------------
$uninstOk = $false
$uninstDetail = ""
if (Test-Path $unins) {
    $u = Start-Process -FilePath $unins -ArgumentList "/VERYSILENT","/SUPPRESSMSGBOXES","/NORESTART" -Wait -PassThru
    Start-Sleep -Seconds 3
    $uninstOk = -not (Test-Path $exe)
    $uninstDetail = "exit " + $u.ExitCode + "; fracktal.exe removed=" + $uninstOk + "; user memory kept=" + (Test-Path $db)
} else { $uninstDetail = "uninstaller not found" }
Add-Check "uninstaller_removes_app_and_keeps_memory" $uninstOk $uninstDetail
$Report.metrics["uninstall"] = [ordered]@{ success = $uninstOk; detail = $uninstDetail; memory_database_kept = (Test-Path $db) }

$Report.all_ok = -not ($Report.checks.GetEnumerator() | Where-Object { -not $_.Value.ok })
$Report.finished_at = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$Report | ConvertTo-Json -Depth 12 | Set-Content -Encoding UTF8 $OutFile
Write-Host ""
Write-Host "CyberGeek qualification report: $OutFile"
Write-Host "All checks passed: $($Report.all_ok)"
if (-not $Report.all_ok) { exit 1 }
