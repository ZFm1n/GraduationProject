param([Parameter(Mandatory = $true)][string]$OutputDirectory)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech
$resolved = (New-Item -ItemType Directory -Path $OutputDirectory -ErrorAction Stop).FullName
$sentences = @(
    'At the garden entrance, the guide explained how the old glass house holds heat during the winter months.',
    'The engineer checked the eastern gate twice before logging the pressure readings from the pump room.',
    'After the overnight snowfall, the bus departed from the lower road and passed the station just before dawn.',
    'The volunteers counted each parcel, marked the damaged boxes, and returned the cart to the loading area.'
)
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    Write-Output $voice.Voice.Name
    for ($index = 0; $index -lt $sentences.Count; $index++) {
        $voice.Rate = @(-2, 1, 0, 2)[$index]
        $voice.SetOutputToWaveFile((Join-Path $resolved "speech$index.wav"))
        $voice.Speak($sentences[$index])
        $voice.SetOutputToNull()
    }
} finally {
    $voice.Dispose()
}
