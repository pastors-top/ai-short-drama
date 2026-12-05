$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
$voice = New-Object -ComObject SAPI.SpVoice
$selected = @($voice.GetVoices() | Where-Object { $_.GetDescription() -ceq $request.voice_id })
if ($selected.Count -ne 1) { throw 'Configured SAPI voice is unavailable or ambiguous' }
$stream = New-Object -ComObject SAPI.SpFileStream
$stream.Format.Type = 22 # SAFT16kHz16BitMono
try {
    $stream.Open($request.output_file, 3, $false)
    $voice.Voice = $selected[0]
    $voice.AudioOutputStream = $stream
    [void]$voice.Speak($request.text, 16) # plain text, never XML
} finally { $stream.Close() }
@{ voice_id = $selected[0].GetDescription(); engine = 'Windows SAPI.SpVoice' } | ConvertTo-Json -Compress

