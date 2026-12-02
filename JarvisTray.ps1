param([switch]$Check)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$root = $PSScriptRoot
$iconPath = Join-Path $root 'frontend\public\jarvis.ico'
$dashboard = 'http://127.0.0.1:5173/'
$python = Join-Path $root 'backend\.venv\Scripts\python.exe'
$diagnostics = Join-Path $root 'backend\smart_briefing.py'
$briefing = Join-Path $root 'StartupBriefing.ps1'
$voiceLauncher = Join-Path $root 'StartJarvisVoice.cmd'
$wakeLauncher = Join-Path $root 'JarvisWakeWord.ps1'

function Get-BatteryLevel {
    param([bool]$OnBattery, [double]$Percent)
    if (-not $OnBattery -or $Percent -lt 0 -or $Percent -gt 100) { return 0 }
    if ($Percent -le 10) { return 2 }
    if ($Percent -le 20) { return 1 }
    return 0
}

if ($Check) {
    foreach ($size in @(16, 24, 32, 48, 64)) {
        $icon = [System.Drawing.Icon]::new($iconPath, $size, $size)
        try {
            if ($icon.Width -ne $size -or $icon.Height -ne $size) { throw 'Tray icon size validation failed.' }
        }
        finally { $icon.Dispose() }
    }
    if ((Get-BatteryLevel $true 21) -ne 0 -or (Get-BatteryLevel $true 20) -ne 1 -or
        (Get-BatteryLevel $true 10) -ne 2 -or (Get-BatteryLevel $false 10) -ne 0 -or
        (Get-BatteryLevel $true -1) -ne 0) { throw 'Battery alert thresholds failed.' }
    Write-Host 'Arc reactor icon and battery alert thresholds verified.'
    return
}

$mutex = [System.Threading.Mutex]::new($false, 'Local\JARVIS.V11.Tray')
$ownsMutex = $false
$icon = $null
$tray = $null
$menu = $null
$timer = $null
$script:wakeProcess = $null
$script:priorBatteryLevel = 0

function Stop-DashboardWake {
    if (-not $script:wakeProcess) { return }
    if (-not $script:wakeProcess.HasExited) {
        Stop-Process -InputObject $script:wakeProcess -ErrorAction SilentlyContinue
    }
    $script:wakeProcess.Dispose()
    $script:wakeProcess = $null
}

function Update-BatteryAlert {
    $power = [System.Windows.Forms.SystemInformation]::PowerStatus
    $flags = $power.BatteryChargeStatus
    $hasBattery = $flags -ne [System.Windows.Forms.BatteryChargeStatus]::Unknown -and
        -not ($flags -band [System.Windows.Forms.BatteryChargeStatus]::NoSystemBattery)
    $onBattery = $hasBattery -and $power.PowerLineStatus -eq [System.Windows.Forms.PowerLineStatus]::Offline
    $percent = [Math]::Round(100 * $power.BatteryLifePercent)
    $level = Get-BatteryLevel $onBattery $percent
    if ($batteryItem.Checked -and $level -gt $script:priorBatteryLevel) {
        $title = if ($level -eq 2) { 'JARVIS critical battery' } else { 'JARVIS low battery' }
        $tray.ShowBalloonTip(6000, $title, ('Battery at {0:0}%. Connect your charger.' -f $percent),
            [System.Windows.Forms.ToolTipIcon]::Warning)
    }
    $script:priorBatteryLevel = if ($batteryItem.Checked -and $onBattery) { [Math]::Max($script:priorBatteryLevel, $level) } else { 0 }
}

try {
    try { $ownsMutex = $mutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $ownsMutex = $true }
    if (-not $ownsMutex) { return }

    $icon = [System.Drawing.Icon]::new($iconPath)
    $tray = [System.Windows.Forms.NotifyIcon]::new()
    $tray.Icon = $icon
    $tray.Text = 'JARVIS V11'
    $menu = [System.Windows.Forms.ContextMenuStrip]::new()
    $dashboardItem = $menu.Items.Add('Open JARVIS Dashboard')
    $voiceItem = $menu.Items.Add('Start Voice Console')
    $wakeItem = $menu.Items.Add('Enable Dashboard Wake Word')
    $briefingItem = $menu.Items.Add('Read Daily Briefing')
    $diagnosticsItem = $menu.Items.Add('System Diagnostics')
    $batteryItem = $menu.Items.Add('Battery Alerts')
    $batteryItem.CheckOnClick = $true
    $batteryItem.Checked = $true
    [void]$menu.Items.Add([System.Windows.Forms.ToolStripSeparator]::new())
    $exitItem = $menu.Items.Add('Exit Tray')

    $dashboardItem.Add_Click({ Start-Process $dashboard })
    $tray.Add_DoubleClick({ Start-Process $dashboard })
    $voiceItem.Add_Click({
        Stop-DashboardWake
        $wakeItem.Text = 'Enable Dashboard Wake Word'
        Start-Process -FilePath $voiceLauncher -WorkingDirectory $root
    })
    $wakeItem.Add_Click({
        if ($script:wakeProcess -and -not $script:wakeProcess.HasExited) {
            Stop-DashboardWake
            $wakeItem.Text = 'Enable Dashboard Wake Word'
            return
        }
        Stop-DashboardWake
        $arguments = '-NoProfile -STA -ExecutionPolicy RemoteSigned -File "{0}"' -f $wakeLauncher
        $script:wakeProcess = Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden -PassThru
        $wakeItem.Text = 'Disable Dashboard Wake Word'
    })
    $briefingItem.Add_Click({
        $arguments = '-NoProfile -ExecutionPolicy RemoteSigned -File "{0}"' -f $briefing
        Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList $arguments -WorkingDirectory $root -WindowStyle Hidden
    })
    $diagnosticsItem.Add_Click({
        try {
            $result = & $python -B $diagnostics --diagnostics
            if ($LASTEXITCODE -ne 0) { throw 'System diagnostics failed.' }
            [void][System.Windows.Forms.MessageBox]::Show(($result -join [Environment]::NewLine), 'JARVIS System Diagnostics')
        }
        catch { [void][System.Windows.Forms.MessageBox]::Show($_.Exception.Message, 'JARVIS Diagnostics') }
    })
    $batteryItem.Add_Click({ Update-BatteryAlert })
    $timer = [System.Windows.Forms.Timer]::new()
    $timer.Interval = 30000
    $timer.Add_Tick({
        if ($script:wakeProcess -and $script:wakeProcess.HasExited) {
            Stop-DashboardWake
            $wakeItem.Text = 'Enable Dashboard Wake Word'
        }
        Update-BatteryAlert
    })
    $exitItem.Add_Click({ [System.Windows.Forms.Application]::Exit() })

    $tray.ContextMenuStrip = $menu
    $tray.Visible = $true
    Update-BatteryAlert
    $timer.Start()
    [System.Windows.Forms.Application]::Run()
}
finally {
    Stop-DashboardWake
    if ($timer) { $timer.Stop(); $timer.Dispose() }
    if ($tray) { $tray.Visible = $false; $tray.Dispose() }
    if ($menu) { $menu.Dispose() }
    if ($icon) { $icon.Dispose() }
    if ($ownsMutex) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
