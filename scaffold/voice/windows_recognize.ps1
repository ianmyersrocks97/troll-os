# Offline system speech recognizer. Reads a short PCM WAV on stdin only.
# Never chooses a microphone, updates the user's acoustic profile, or writes a file.
param([switch]$Check)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$recognizer = [System.Speech.Recognition.SpeechRecognitionEngine]::new('MS-1033-80-DESK')
$memory = [System.IO.MemoryStream]::new()
try {
    $recognizer.UpdateRecognizerSetting('AdaptationOn', 0)
    function New-GeniePhrase([string[]]$words) {
        return [System.Speech.Recognition.Choices]::new($words).ToGrammarBuilder()
    }
    function Add-GenieGrammar([System.Speech.Recognition.GrammarBuilder]$builder) {
        $builder.Culture = $recognizer.RecognizerInfo.Culture
        $recognizer.LoadGrammar([System.Speech.Recognition.Grammar]::new($builder))
    }
    # Bias the recognizer towards creation vocabulary. Dictation below stays available.
    $prefix = New-GeniePhrase @('genie','hey genie','please','can you','could you')
    $article = New-GeniePhrase @('a','an','some','my','the','me a','me an')
    $medium = New-GeniePhrase @('two D','three D','two dimensional','three dimensional','animated','short','playable')
    $color = New-GeniePhrase @('red','crimson','blue','gold','yellow','purple','black','white','pink','orange','violet','green','lavender','coral','teal')
    $count = New-GeniePhrase @('one','two','three','four','five','six','seven','eight','nine','ten','eleven','twelve','thirteen','fourteen','fifteen','sixteen','seventeen','eighteen','nineteen','twenty','thirty')
    $units = New-GeniePhrase @('one','two','three','four','five','six','seven','eight','nine')
    $details = New-GeniePhrase @('with','using')
    $details.Append($count)
    $details.Append($units, 0, 1)
    $details.Append((New-GeniePhrase @('petals','seconds','levels','tracks','slides','pages')))
    $object = New-GeniePhrase @('rose','flower','model','illustration','drawing','photo','image','poster','film','movie','video','game','song','beat','music loop','document','brief','note','presentation')
    $create = [System.Speech.Recognition.GrammarBuilder]::new()
    $create.Append($prefix, 0, 1)
    $create.Append((New-GeniePhrase @('make','create','generate','build','design','draw','render','paint','compose','write','animate','export','prepare','model','illustrate')))
    $create.Append($article, 0, 1)
    $create.Append($medium, 0, 1)
    $create.Append($color, 0, 1)
    $create.Append($object)
    $create.Append($details, 0, 1)
    Add-GenieGrammar $create

    $open = [System.Speech.Recognition.GrammarBuilder]::new()
    $open.Append($prefix, 0, 1)
    $open.Append((New-GeniePhrase @('open','show','launch','start','close')))
    $open.Append($article, 0, 1)
    $open.Append((New-GeniePhrase @('photo editor','video editor','music studio','calendar','files','documents','settings','tasks','games','home','desktop')))
    Add-GenieGrammar $open
    # Read-only questions and interruption commands already in the closed
    # grammar. Do not bias recognition towards approvals or external actions.
    $control = [System.Speech.Recognition.GrammarBuilder]::new()
    $control.Append($prefix, 0, 1)
    $control.Append((New-GeniePhrase @(
        'stop','stop talking','halt','mic off','microphone off','mute the microphone',
        'what was I doing','what am I doing','what are we doing','what was I working on',
        'what are we working on','read that back','say that again','tell me more',
        'why did you do that','show me how','explain the steps'
    )))
    Add-GenieGrammar $control
    $dictation = [System.Speech.Recognition.DictationGrammar]::new()
    $dictation.Weight = 0.4
    $recognizer.LoadGrammar($dictation)
    if ($Check) {
        [Console]::WriteLine('ready')
        exit 0
    }
    [Console]::OpenStandardInput().CopyTo($memory)
    $memory.Position = 0
    $recognizer.SetInputToWaveStream($memory)
    $text = [System.Collections.Generic.List[string]]::new()
    do {
        $result = $recognizer.Recognize([TimeSpan]::FromSeconds(5))
        if ($null -eq $result) { break }
        if ($result.Confidence -lt 0.20) {
            # Never pass a low-confidence fragment on as the user's full request.
            $text.Clear()
            break
        }
        $text.Add($result.Text)
        if ($text.Count -ge 32) { break }
    } while ($memory.Position -lt $memory.Length)
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    [Console]::WriteLine($text -join ' ')
}
finally {
    $recognizer.Dispose()
    $memory.Dispose()
}
