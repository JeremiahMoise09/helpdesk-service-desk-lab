# Run with: Invoke-Pester .\tests
# Written for Pester 3.4, the version built into Windows 10. All data here is made up.

$here   = Split-Path -Parent $MyInvocation.MyCommand.Path
$script = Join-Path $here '..\scripts\Get-TicketMetrics.ps1'

function New-TestCsv([string[]]$Lines, [string]$Header = '"ID";"Title";"Opening date";"Resolution date"') {
    $path = Join-Path $TestDrive "$([guid]::NewGuid()).csv"
    @($Header) + $Lines | Set-Content $path -Encoding UTF8
    $path
}

Describe 'Get-TicketMetrics' {
    It 'calculates average, median, max and SLA % (even number of tickets)' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 09:10"',
                           '2;"B";"2026-01-05 09:00";"2026-01-05 09:20"',
                           '3;"C";"2026-01-05 09:00";"2026-01-05 09:40"',
                           '4;"D";"2026-01-05 09:00";"2026-01-05 14:00"'
        $r = & $script -CsvPath $csv
        $r.TicketsCounted | Should Be 4
        $r.AvgMinutes     | Should Be 92.5
        $r.MedianMinutes  | Should Be 30
        $r.MaxMinutes     | Should Be 300
        $r.SlaMetPercent  | Should Be 75
    }

    It 'uses the middle value for an odd number of tickets' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 10:00"',
                           '2;"B";"2026-01-05 09:00";"2026-01-05 09:05"',
                           '3;"C";"2026-01-05 09:00";"2026-01-05 09:15"'
        (& $script -CsvPath $csv).MedianMinutes | Should Be 15
    }

    It 'handles a single ticket' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 09:30"'
        $r = & $script -CsvPath $csv
        $r.TicketsCounted | Should Be 1
        $r.SlaMetPercent  | Should Be 100
    }

    It 'counts correctly when exactly one ticket met the SLA' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 09:30"',
                           '2;"B";"2026-01-05 09:00";"2026-01-05 20:00"'
        (& $script -CsvPath $csv).SlaMetPercent | Should Be 50
    }

    It 'treats exactly 240 minutes as met and 241 as missed' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 13:00"',
                           '2;"B";"2026-01-05 09:00";"2026-01-05 13:01"'
        (& $script -CsvPath $csv).SlaMetPercent | Should Be 50
    }

    It 'handles a ticket that runs past midnight' {
        $csv = New-TestCsv '1;"A";"2026-01-05 23:50";"2026-01-06 00:20"'
        (& $script -CsvPath $csv).AvgMinutes | Should Be 30
    }

    It 'skips unsolved tickets and reports how many' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 09:30"',
                           '2;"B";"2026-01-05 09:00";""'
        $r = & $script -CsvPath $csv -WarningAction SilentlyContinue
        $r.TicketsCounted | Should Be 1
        $r.TicketsSkipped | Should Be 1
    }

    It 'reads comma-separated files too' {
        $csv = New-TestCsv '1,"A","2026-01-05 09:00","2026-01-05 09:30"' '"ID","Title","Opening date","Resolution date"'
        (& $script -CsvPath $csv).AvgMinutes | Should Be 30
    }

    It 'lists the real column names when one is missing' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00"' '"ID";"Title";"Opening date"'
        { & $script -CsvPath $csv } | Should Throw 'Available: ID | Title | Opening date'
    }

    It 'stops when no ticket is solved' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";""'
        { & $script -CsvPath $csv } | Should Throw 'No tickets have both dates'
    }

    It 'writes the markdown summary' {
        $csv = New-TestCsv '1;"A";"2026-01-05 09:00";"2026-01-05 09:30"'
        $md  = Join-Path $TestDrive 'out.md'
        & $script -CsvPath $csv -OutMarkdown $md | Out-Null
        (Get-Content $md -Raw) -match '\| 1 \| 30 \| 30 \| 30 \| 100% \|' | Should Be $true
    }
}
