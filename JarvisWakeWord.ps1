$ErrorActionPreference = 'Stop'
# One supervisor owns the microphone; never start a second legacy recognizer.
& (Join-Path $PSScriptRoot 'Start-Jarvis.ps1') -NoBrowser
