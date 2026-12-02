param([switch]$NoBrowser, [switch]$NoTray, [switch]$Voice, [switch]$Demo,
      [switch]$NoSavedFacts, [switch]$NoChatHistory, [switch]$StopAmbient,
      [switch]$Check, [switch]$CreateStartupShortcut, [switch]$Exit)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$exe = Join-Path $root 'desktop\bin\JARVIS.exe'
$setup = Join-Path $root '.runtime\release\JARVIS-Setup.exe'
if ($StopAmbient) {
    $state = Join-Path $root '.runtime\ambient'
    New-Item -ItemType Directory -Force -Path $state | Out-Null
    foreach ($name in @('stop-requested','microphone-paused')) {
        New-Item -ItemType File -Force -Path (Join-Path $state $name) | Out-Null
    }
    return
}
if ($NoTray -or $NoSavedFacts -or $NoChatHistory) { throw 'Use the native dashboard privacy controls instead of legacy voice flags.' }
if ($Check) {
    foreach ($name in @('desktop\bin\JARVIS.exe','backend\run_desktop.py','backend\.venv\Scripts\python.exe','backend\.ambient-venv\Scripts\python.exe','frontend\dist\index.html')) {
        if (!(Test-Path -LiteralPath (Join-Path $root $name) -PathType Leaf)) { throw "Missing release file: $name" }
    }
    Write-Host 'Native release files present. Physical device and sign-in checks are separate.'
    return
}
if ($CreateStartupShortcut) {
    if (!(Test-Path -LiteralPath $setup)) { throw 'Build the release installer first.' }
    Start-Process -FilePath $setup -ArgumentList '--skip-launch' -WorkingDirectory $root
    return
}
if (!(Test-Path -LiteralPath $exe)) { throw 'Build/install JARVIS V12.1 first.' }
if ($Exit) { Start-Process -FilePath $exe -ArgumentList '--exit' -WorkingDirectory $root }
elseif ($NoBrowser) { Start-Process -FilePath $exe -ArgumentList '--background' -WorkingDirectory $root }
else { Start-Process -FilePath $exe -WorkingDirectory $root }
