param([switch]$HostOnly)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$vendor = Join-Path $root '.runtime\webview2-1.0.4370.26'
$output = Join-Path $PSScriptRoot 'bin'
$release = Join-Path $root '.runtime\release'
$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$gac = Join-Path $env:WINDIR 'Microsoft.NET\assembly'
$ico = Join-Path $root 'frontend\public\jarvis.ico'
$manifest = Join-Path $PSScriptRoot 'Jarvis.manifest'
$core = 'Microsoft.Web.WebView2.Core.dll'
$forms = 'Microsoft.Web.WebView2.WinForms.dll'

if (!(Test-Path (Join-Path $vendor "lib\net462\$core") -PathType Leaf)) {
    New-Item -ItemType Directory -Path $vendor -Force | Out-Null
    $package = Join-Path $vendor 'webview2.zip'
    Invoke-WebRequest 'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4370.26/microsoft.web.webview2.1.0.4370.26.nupkg' -UseBasicParsing -OutFile $package
    Expand-Archive -LiteralPath $package -DestinationPath $vendor -Force
}

function Reference([string]$assembly) {
    $file = Get-ChildItem -Path $gac -Filter "$assembly.dll" -Recurse -File | Select-Object -First 1
    if (!$file) { throw "Required Windows runtime assembly missing: $assembly" }
    return "/r:$($file.FullName)"
}

New-Item -ItemType Directory -Path $output, $release -Force | Out-Null
foreach ($name in @($core, $forms)) {
    Copy-Item -LiteralPath (Join-Path $vendor "lib\net462\$name") -Destination $output
}
Copy-Item -LiteralPath (Join-Path $vendor 'runtimes\win-x64\native\WebView2Loader.dll') -Destination $output
Copy-Item -LiteralPath (Join-Path $vendor 'LICENSE.txt') -Destination (Join-Path $output 'WebView2-LICENSE.txt')

foreach ($required in @($compiler, $ico, $manifest)) { if (!(Test-Path -LiteralPath $required -PathType Leaf)) { throw "Missing desktop build prerequisite: $required" } }
$base = @('/nologo', '/target:winexe', '/platform:x64', '/optimize+', "/win32icon:$ico", "/win32manifest:$manifest")
$hostArgs = $base + @(
    (Reference 'System.Net.Http'), (Reference 'System.Windows.Forms'), (Reference 'System.Drawing'), "/r:$(Join-Path $output $core)", "/r:$(Join-Path $output $forms)",
    "/out:$(Join-Path $output 'JARVIS.exe')", (Join-Path $PSScriptRoot 'DesktopHost.cs')
)
& $compiler @hostArgs
if ($LASTEXITCODE) { throw 'JARVIS desktop compilation failed.' }
Write-Host (Join-Path $output 'JARVIS.exe')
if ($HostOnly) { return }

Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$payload = Join-Path $release 'JarvisRelease.zip'
$files = @(
    'Start-Jarvis.cmd', 'Start-Jarvis.ps1', 'SmartStartup.ps1',
    'backend/main.py', 'backend/run_desktop.py', 'backend/ambient_core.py', 'backend/ambient_api.py',
    'backend/ambient_windows.py', 'backend/ambient_worker.py', 'backend/ambient_voice.py',
    'backend/ambient_diagnostics.py', 'backend/ambient_performance.py', 'backend/ambient_speech_policy.py', 'backend/jarvis_voice_client_v10_1_files.py',
    'backend/requirements.txt', 'backend/requirements-ambient.txt',
    'desktop/bin/JARVIS.exe', "desktop/bin/$core", "desktop/bin/$forms",
    'desktop/bin/WebView2Loader.dll', 'desktop/bin/WebView2-LICENSE.txt'
)
$dist = Join-Path $root 'frontend\dist'
if (!(Test-Path -LiteralPath (Join-Path $dist 'index.html') -PathType Leaf)) {
    throw 'Build the production frontend before packaging the installer.'
}
$files += @(Get-ChildItem -LiteralPath $dist -Recurse -File | ForEach-Object {
    $_.FullName.Substring($root.Length + 1).Replace('\', '/')
})
$zip = [IO.Compression.ZipFile]::Open($payload, [IO.Compression.ZipArchiveMode]::Update)
try {
    foreach ($entry in @($zip.Entries)) { $entry.Delete() }
    foreach ($name in $files) {
        [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $zip, (Join-Path $root $name), $name, [IO.Compression.CompressionLevel]::Optimal)
    }
}
finally { $zip.Dispose() }

$setupArgs = $base + @(
    (Reference 'System.IO.Compression'), (Reference 'System.IO.Compression.FileSystem'),
    (Reference 'System.Windows.Forms'), (Reference 'Microsoft.CSharp'),
    "/resource:$payload,JarvisRelease.zip", "/out:$(Join-Path $release 'JARVIS-Setup.exe')",
    (Join-Path $PSScriptRoot 'Setup.cs')
)
& $compiler @setupArgs
if ($LASTEXITCODE) { throw 'JARVIS Setup compilation failed.' }
Write-Host (Join-Path $release 'JARVIS-Setup.exe')
