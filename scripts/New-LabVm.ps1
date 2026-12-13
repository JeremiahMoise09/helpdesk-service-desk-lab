<#
.SYNOPSIS
    Creates the Windows 11 "user PC" VM in VirtualBox, ready for Windows setup.
.DESCRIPTION
    Builds the VM with what Windows 11 needs (EFI, TPM 2.0, Secure Boot), attaches
    the ISO, and forwards 127.0.0.1:3390 on this PC to Remote Desktop in the VM.
    It does not start the VM, and it stops if the VM already exists.
.EXAMPLE
    .\New-LabVm.ps1 -IsoPath X:\isos\windows11-eval.iso
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$IsoPath,
    [string]$Name       = 'WIN11-USER01',
    [string]$BaseFolder = 'X:\VMs',
    [int]$MemoryMB      = 4096,
    [int]$Cpus          = 2,
    [int]$DiskGB        = 64,   # Windows 11 asks for at least 64 GB
    [int]$RdpPort       = 3390
)

$ErrorActionPreference = 'Stop'
$vbox = 'C:\Program Files\Oracle\VirtualBox\VBoxManage.exe'
if (-not (Test-Path $vbox))    { throw 'VirtualBox is not installed' }
if (-not (Test-Path $IsoPath)) { throw "ISO not found: $IsoPath" }

function Invoke-VBox {
    # VBoxManage writes progress to stderr, so judge success by the exit code only
    $ErrorActionPreference = 'Continue'
    $output = & $vbox @args 2>&1 | ForEach-Object { "$_" }
    if ($LASTEXITCODE) { throw "VBoxManage $($args[0]) failed:`n$($output -join "`n")" }
    $output
}

if (Invoke-VBox list vms | Where-Object { $_ -like "`"$Name`" *" }) { throw "VM '$Name' already exists" }

$disk = Join-Path $BaseFolder "$Name\$Name.vdi"

Invoke-VBox createvm --name $Name --ostype Windows11_64 --basefolder $BaseFolder --register | Out-Null

# Hardware. NAT gives the VM internet without exposing it to the home network.
Invoke-VBox modifyvm $Name --memory $MemoryMB --cpus $Cpus --firmware efi64 --tpm-type 2.0 `
    --graphicscontroller vboxsvga --vram 128 --mouse usbtablet --usb-xhci on `
    --nic1 nat --nat-pf1 "rdp,tcp,127.0.0.1,$RdpPort,,3389" `
    --boot1 dvd --boot2 disk --boot3 none --boot4 none | Out-Null

# Secure Boot with Microsoft's keys
Invoke-VBox modifynvram $Name inituefivarstore     | Out-Null
Invoke-VBox modifynvram $Name enrollmssignatures   | Out-Null
Invoke-VBox modifynvram $Name enrollorclpk         | Out-Null
Invoke-VBox modifynvram $Name secureboot --enable  | Out-Null

# The disk file starts small and grows as Windows uses it
Invoke-VBox createmedium disk --filename $disk --size ($DiskGB * 1024) --variant Standard | Out-Null
Invoke-VBox storagectl $Name --name SATA --add sata --controller IntelAhci --portcount 2 | Out-Null
Invoke-VBox storageattach $Name --storagectl SATA --port 0 --device 0 --type hdd --medium $disk | Out-Null
Invoke-VBox storageattach $Name --storagectl SATA --port 1 --device 0 --type dvddrive --medium $IsoPath | Out-Null

Write-Host "Created $Name ($MemoryMB MB RAM, $Cpus CPUs, $DiskGB GB disk). Not started." -ForegroundColor Green
