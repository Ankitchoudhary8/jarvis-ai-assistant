$h = (Get-Date).Hour

if ($h -ge 5 -and $h -lt 12) {
    $g = "morning"
} elseif ($h -ge 12 -and $h -lt 17) {
    $g = "afternoon"
} elseif ($h -ge 17 -and $h -lt 22) {
    $g = "evening"
} else {
    $g = "night"
}

$voice = New-Object -ComObject SAPI.SpVoice
$voice.Speak("Good $g, sir. Welcome back. JARVIS at your service.")
