param([switch]$NoBrowser, [switch]$Check)
$ErrorActionPreference = 'Stop'
# Compatibility shim for previous startup and watchdog entries.
if ($Check) { & (Join-Path $PSScriptRoot 'Start-Jarvis.ps1') -Check; return }
& (Join-Path $PSScriptRoot 'Start-Jarvis.ps1') -NoBrowser
