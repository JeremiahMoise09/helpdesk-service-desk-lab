<#
.SYNOPSIS
    Configures GLPI as a Level 1 desk: categories, SLAs, users, KB categories.
.DESCRIPTION
    Runs configure-glpi.php inside the GLPI container. Safe to run again.
    It sets no passwords. Set those for maria.lopez and jeremiah.tech in GLPI.
.EXAMPLE
    .\scripts\Initialize-Glpi.ps1
#>
[CmdletBinding()]
param()

$source = Join-Path $PSScriptRoot 'configure-glpi.php'
$target = '/tmp/configure-glpi.php'

docker cp $source "glpi-app:$target"
if ($LASTEXITCODE) { Write-Error 'Could not copy the script. Is glpi-app running?'; exit 1 }

docker exec glpi-app php $target
$result = $LASTEXITCODE

# Clean up as root, because docker cp creates the file as root
docker exec -u 0 glpi-app rm -f $target
exit $result
