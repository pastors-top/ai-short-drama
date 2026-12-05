$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$request = [Console]::In.ReadToEnd() | ConvertFrom-Json
Add-Type -AssemblyName System.Speech
$recognizers = @([System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | Where-Object { $_.Culture.Name -eq 'zh-CN' -and $_.Id -ceq $request.recognizer_id })
if ($recognizers.Count -ne 1) { throw 'Configured zh-CN recognizer unavailable or ambiguous' }
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($recognizers[0])
try {
    $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $engine.SetInputToWaveFile($request.input_file)
    $segments = [System.Collections.Generic.List[object]]::new()
    while ($null -ne ($result = $engine.Recognize())) {
        $start = [int][math]::Round($result.Audio.AudioPosition.TotalMilliseconds)
        $duration = [int][math]::Round($result.Audio.Duration.TotalMilliseconds)
        if ($duration -gt 0 -and -not [string]::IsNullOrWhiteSpace($result.Text)) {
            $segments.Add(@{ start_ms = $start; end_ms = $start + $duration; text = $result.Text; confidence = $result.Confidence })
        }
        if ($engine.AudioState -eq [System.Speech.Recognition.AudioState]::Stopped) { break }
    }
    @{ engine = 'System.Speech.Recognition'; recognizer_id = $recognizers[0].Id; segments = @($segments.ToArray()) } | ConvertTo-Json -Depth 5 -Compress
} finally { $engine.Dispose() }


