
$ErrorActionPreference = "Stop"

$root = $PSScriptRoot

$python = Join-Path $root "backend\.venv\Scripts\python.exe"

$briefing = Join-Path $root "backend\smart_briefing.py"

$voice = New-Object -ComObject SAPI.SpVoice

$voice.Rate = 0
$voice.Volume = 100

Write-Host "JARVIS is preparing your daily briefing..." -ForegroundColor Cyan

[void]$voice.Speak("Sir, I am preparing your system report and daily briefing.")

try {
    $output = & $python $briefing

    if ($LASTEXITCODE -ne 0) {
        throw "Briefing generation failed."
    }

    $report = ($output | Where-Object {
        $_ -notmatch '^Good (morning|afternoon|evening|night), sir\.'
    }) -join "`n"

    if ([string]::IsNullOrWhiteSpace($report)) {
        throw "No briefing information received."
    }

    Write-Host $report

    [void]$voice.Speak($report)
}
catch {
    Write-Host $_.Exception.Message -ForegroundColor Red

    [void]$voice.Speak("Apologies sir. Your daily briefing is currently unavailable.")
}
