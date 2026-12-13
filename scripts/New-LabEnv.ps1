<#
.SYNOPSIS
    Creates docker\.env with two random, lab-only database passwords.
.DESCRIPTION
    The passwords are never printed, and git ignores the file.
    It will not overwrite an existing .env, because the database keeps the
    passwords it was first started with.
.EXAMPLE
    .\scripts\New-LabEnv.ps1
#>
[CmdletBinding()]
param([string]$Path)

$ErrorActionPreference = 'Stop'

# Set here, not in param(): PowerShell 5.1 leaves $PSScriptRoot empty there with -File
if (-not $Path) { $Path = Join-Path $PSScriptRoot '..\docker\.env' }

if (Test-Path $Path) {
    Write-Host "Already exists, left unchanged: $Path" -ForegroundColor Yellow
    return
}

function New-RandomPassword {
    # 24 random bytes written as hex: 48 characters, none of which need escaping
    $bytes = New-Object byte[] 24
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    -join ($bytes | ForEach-Object { $_.ToString('x2') })
}

$content = "DB_ROOT_PASSWORD=$(New-RandomPassword)`nDB_PASSWORD=$(New-RandomPassword)`n"
# UTF-8 without BOM, so Docker Compose reads the first line correctly
$fullPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)
[IO.File]::WriteAllText($fullPath, $content, (New-Object Text.UTF8Encoding($false)))
Write-Host "Created $fullPath (passwords not shown)" -ForegroundColor Green
