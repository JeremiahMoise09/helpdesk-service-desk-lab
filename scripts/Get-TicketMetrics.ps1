<#
.SYNOPSIS
    Average/median time to resolve and SLA-met % from a GLPI CSV export.
.DESCRIPTION
    Measures ticket opened -> solved. This is a lab metric, not phone handle time.
    Tickets without a solve date are skipped, and the number skipped is reported.
.EXAMPLE
    .\Get-TicketMetrics.ps1 -CsvPath ..\docs\tickets\tickets-export.csv -OutMarkdown ..\docs\metrics-summary.md
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$CsvPath,
    [string]$OpenedColumn = 'Opening date',
    [string]$SolvedColumn = 'Resolution date',
    [string]$TitleColumn  = 'Title',
    [int]$SlaMinutes = 240,
    [string]$OutMarkdown
)

$ErrorActionPreference = 'Stop'

# GLPI separates columns with ";" by default, but users can change it to ","
$header    = Get-Content $CsvPath -TotalCount 1 -Encoding UTF8
$delimiter = if ($header -match ';') { ';' } else { ',' }
# @() keeps .Count correct in PowerShell 5.1 when there is only one item
$rows = @(Import-Csv -Path $CsvPath -Delimiter $delimiter -Encoding UTF8)
if ($rows.Count -eq 0) { throw "No tickets in $CsvPath" }

$columns = $rows[0].PSObject.Properties.Name
foreach ($c in $OpenedColumn, $SolvedColumn, $TitleColumn) {
    if ($c -notin $columns) { throw "Column '$c' not found. Available: $($columns -join ' | ')" }
}

# GLPI's default date format, with or without seconds
[string[]]$formats = 'yyyy-MM-dd HH:mm', 'yyyy-MM-dd HH:mm:ss'
function ConvertTo-Date([string]$Text) {
    $date = [datetime]::MinValue
    $ok = [datetime]::TryParseExact($Text.Trim(), $formats, [Globalization.CultureInfo]::InvariantCulture,
        [Globalization.DateTimeStyles]::None, [ref]$date)
    if ($ok) { $date }
}

$tickets = @(foreach ($row in $rows) {
    $opened = ConvertTo-Date $row.$OpenedColumn
    $solved = ConvertTo-Date $row.$SolvedColumn
    if ($opened -and $solved) {
        $minutes = ($solved - $opened).TotalMinutes
        [pscustomobject]@{
            Title   = $row.$TitleColumn
            Minutes = [math]::Round($minutes, 1)
            MetSla  = $minutes -le $SlaMinutes
        }
    }
})
if ($tickets.Count -eq 0) { throw 'No tickets have both dates. Check the column names and date format.' }

$sorted = @($tickets.Minutes | Sort-Object)
$middle = [int][math]::Floor($sorted.Count / 2)
$median = if ($sorted.Count % 2) { $sorted[$middle] } else { ($sorted[$middle - 1] + $sorted[$middle]) / 2 }
$stats  = $tickets.Minutes | Measure-Object -Average -Maximum
$metSla = @($tickets | Where-Object MetSla).Count

$summary = [pscustomobject]@{
    TicketsCounted = $tickets.Count
    TicketsSkipped = $rows.Count - $tickets.Count
    AvgMinutes     = [math]::Round($stats.Average, 1)
    MedianMinutes  = [math]::Round($median, 1)
    MaxMinutes     = $stats.Maximum
    SlaMetPercent  = [math]::Round(100 * $metSla / $tickets.Count, 0)
}

$tickets | Format-Table -AutoSize | Out-Host
if ($summary.TicketsSkipped) { Write-Warning "$($summary.TicketsSkipped) ticket(s) skipped: no solve date" }

if ($OutMarkdown) {
    @"
# Lab ticket metrics ($(Get-Date -Format 'yyyy-MM-dd'))

Self-generated lab tickets, not production data. SLA target: $SlaMinutes minutes to resolve.

| Tickets | Avg min | Median min | Max min | SLA met |
|---|---|---|---|---|
| $($summary.TicketsCounted) | $($summary.AvgMinutes) | $($summary.MedianMinutes) | $($summary.MaxMinutes) | $($summary.SlaMetPercent)% |
"@ | Set-Content $OutMarkdown -Encoding UTF8
}

$summary
