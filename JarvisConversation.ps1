
$ErrorActionPreference = "Stop"

Add-Type -AssemblyName System.Speech

$culture = [System.Globalization.CultureInfo]::new("en-US")
$voice = New-Object -ComObject SAPI.SpVoice

$voice.Rate = 0
$voice.Volume = 100

function Speak-Jarvis {
    param([string]$Text)

    Write-Host "JARVIS: $Text" -ForegroundColor Cyan
    [void]$voice.Speak($Text)
}

function Listen-Command ()

    $engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($culture)

    try {
        $grammar = [System.Speech.Recognition.DictationGrammar]::new()

        $engine.LoadGrammar($grammar)
        $engine.SetInputToDefaultAudioDevice()

        $engine.BabbleTimeout = [TimeSpan]::FromSeconds(5)

        Write-Host "Listening to your command..." -ForegroundColor Green

        $result = $engine.Recognize(
            [TimeSpan]::FromSeconds(10)
        )

        if ($null -eq $result) {
            return $null
        }

        Write-Host "YOU: $($result.Text)" -ForegroundColor Yellow
        Write-Host "Confidence: $($result.Confidence)"

        if ($result.Confidence -ge 0.60) {
            return $result.Text
        }

        return $null
    }
    finally {
        $engine.Dispose()
    }
}

Write-Host "==================================" -ForegroundColor Cyan
Write-Host " JARVIS CONVERSATIONAL ENGINE" -ForegroundColor Cyan
Write-Host "==================================" -ForegroundColor Cyan

Speak-Jarvis "Yes sir. How may I assist you?"

$command = Listen-Command

if ([string]::IsNullOrWhiteSpace($command)) {

    Speak-Jarvis "Apologies sir. I could not understand your command."

}
else {

    Speak-Jarvis "I heard you say, $command"

    Speak-Jarvis "Voice recognition test successful, sir."
}

Write-Host "Conversation test completed." -ForegroundColor Green
