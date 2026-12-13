<#
.SYNOPSIS
    Checks that the GLPI lab is up, and that only this PC can reach it.
.EXAMPLE
    .\scripts\Test-Glpi.ps1
.NOTES
    Exit code 0 = all checks passed, 1 = at least one failed.
#>
[CmdletBinding()]
param([string]$Url = 'http://localhost:8080')

$script:failed = 0
function Test-Check([string]$Name, [scriptblock]$Check) {
    $ok = $false
    try { $ok = [bool](& $Check) } catch { Write-Verbose $_.Exception.Message }
    if ($ok) { Write-Host "PASS  $Name" -ForegroundColor Green }
    else     { Write-Host "FAIL  $Name" -ForegroundColor Red; $script:failed++ }
}

Test-Check 'Database container is healthy' {
    (docker inspect glpi-db --format '{{.State.Health.Status}}') -eq 'healthy'
}
Test-Check 'GLPI container is running' {
    (docker inspect glpi-app --format '{{.State.Running}}') -eq 'true'
}
Test-Check 'GLPI login page loads' {
    $page = Invoke-WebRequest $Url -UseBasicParsing -TimeoutSec 30
    $page.StatusCode -eq 200 -and $page.Content -match 'login_name|name="fielda|type="password"'
}
Test-Check 'Web port is open to this PC only' {
    (docker port glpi-app 80/tcp) -eq '127.0.0.1:8080'
}
Test-Check 'Database port is not published' {
    -not (docker port glpi-db)
}

if ($script:failed) { Write-Host "$script:failed check(s) failed" -ForegroundColor Red; exit 1 }
Write-Host 'All checks passed' -ForegroundColor Green
exit 0
