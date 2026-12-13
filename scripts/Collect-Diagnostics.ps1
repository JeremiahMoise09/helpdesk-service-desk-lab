<#
.SYNOPSIS
    First-look Level 1 diagnostic report for a Windows PC.
.DESCRIPTION
    Read-only: it changes no settings. Run it as Administrator to include the
    firewall rules. It checks the network in layers (gateway,
    internet by IP, DNS, HTTPS), so the first FAIL points at the broken layer.
    The report contains the PC name, IP addresses and user names. Read it before sharing.
.EXAMPLE
    .\Collect-Diagnostics.ps1 -OutDir C:\temp\diag
#>
[CmdletBinding()]
param([string]$OutDir = "$env:USERPROFILE\Desktop\diag")

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'   # hide Test-NetConnection's progress bar
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
$stamp  = Get-Date -Format 'yyyyMMdd-HHmmss'
$report = Join-Path $OutDir "diag-$env:COMPUTERNAME-$stamp.txt"

function Add-Section([string]$Title, [scriptblock]$Block) {
    # One failing check is written into the report and does not stop the others
    $text = try { & $Block | Out-String -Width 200 } catch { "ERROR: $($_.Exception.Message)" }
    "`r`n===== $Title =====`r`n$($text.Trim())" | Out-File $report -Append -Encoding UTF8
}

$layers = New-Object System.Collections.ArrayList
function Test-Layer([string]$Name, [scriptblock]$Check) {
    $ok = $false
    try { $ok = [bool](& $Check) } catch { Write-Verbose $_.Exception.Message }
    [void]$layers.Add([pscustomobject]@{ Layer = $Name; Result = $(if ($ok) { 'PASS' } else { 'FAIL' }) })
}

# --- Layered network tests, from the PC outward ---
$gateway = (Get-NetIPConfiguration | Where-Object IPv4DefaultGateway | Select-Object -First 1).IPv4DefaultGateway.NextHop
Test-Layer "1. Default gateway ($gateway)"    { $gateway -and (Test-Connection $gateway -Count 2 -Quiet) }
Test-Layer '2. Internet by IP (8.8.8.8)'      { Test-Connection 8.8.8.8 -Count 2 -Quiet }
Test-Layer '3. DNS lookup (example.com)'      { Resolve-DnsName example.com -Type A -DnsOnly -ErrorAction Stop }
Test-Layer '4. HTTPS port (example.com:443)'  { Test-NetConnection example.com -Port 443 -InformationLevel Quiet -WarningAction SilentlyContinue }

Add-Section 'Network layer tests (the first FAIL is where to look)' { $layers | Format-Table -AutoSize }
Add-Section 'System' {
    $os = Get-CimInstance Win32_OperatingSystem
    [pscustomobject]@{
        Computer   = $env:COMPUTERNAME
        Windows    = "$($os.Caption) (build $($os.BuildNumber))"
        LastBoot   = $os.LastBootUpTime
        RamTotalGB = [math]::Round($os.TotalVisibleMemorySize / 1MB, 1)
        RamFreeGB  = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
    } | Format-List
}
Add-Section 'Disk space' {
    Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Select-Object DeviceID,
        @{n = 'SizeGB'; e = { [math]::Round($_.Size / 1GB, 1) } },
        @{n = 'FreeGB'; e = { [math]::Round($_.FreeSpace / 1GB, 1) } } | Format-Table -AutoSize
}
Add-Section 'Busiest processes right now (% of one CPU core)' {
    # Measures over 2 seconds. Total CPU time would hide a process that only just went wrong.
    $before = @{}
    Get-Process | ForEach-Object { $before[$_.Id] = $_.CPU }
    Start-Sleep -Seconds 2
    # $PID is this script, which would otherwise show up as a busy process
    Get-Process | Where-Object { $_.Id -ne $PID -and $before.ContainsKey($_.Id) -and $null -ne $_.CPU } |
        Select-Object Name, Id, @{n = 'CpuPercent'; e = { [math]::Round(($_.CPU - $before[$_.Id]) / 2 * 100, 0) } } |
        Sort-Object CpuPercent -Descending | Select-Object -First 5 | Format-Table -AutoSize
}
Add-Section 'Network adapters' { Get-NetAdapter | Format-Table Name, Status, LinkSpeed -AutoSize }
Add-Section 'IP configuration' { Get-NetIPConfiguration | Format-List InterfaceAlias, IPv4Address, IPv4DefaultGateway }
Add-Section 'DNS servers'      { Get-DnsClientServerAddress -AddressFamily IPv4 | Format-Table InterfaceAlias, ServerAddresses -AutoSize }
Add-Section 'Key services' {
    Get-Service Spooler, TermService, Dnscache, Dhcp, wuauserv -ErrorAction SilentlyContinue |
        Format-Table Name, Status, StartType -AutoSize
}
Add-Section 'Remote Desktop' {
    $deny = (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server').fDenyTSConnections
    "Remote Desktop turned on: $($deny -eq 0)"
    try {
        Get-NetFirewallRule -DisplayGroup 'Remote Desktop' -ErrorAction Stop | Format-Table DisplayName, Enabled, Profile -AutoSize
    } catch {
        "ERROR: firewall rules not read. Run PowerShell as Administrator. ($($_.Exception.Message.Trim()))"
    }
}
Add-Section 'Local users' { Get-LocalUser | Format-Table Name, Enabled, LastLogon -AutoSize }
Add-Section 'System errors, last 24 hours (max 10)' {
    $events = Get-WinEvent -FilterHashtable @{ LogName = 'System'; Level = 2; StartTime = (Get-Date).AddHours(-24) } `
        -MaxEvents 10 -ErrorAction SilentlyContinue
    if ($events) { $events | Format-Table TimeCreated, Id, ProviderName -AutoSize } else { 'None' }
}

$layers | Format-Table -AutoSize | Out-Host
Write-Host "Report saved: $report" -ForegroundColor Green
