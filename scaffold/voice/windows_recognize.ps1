# Offline system speech recognizer. Reads a short PCM WAV on stdin only.
# Never chooses a microphone, updates the user's acoustic profile, or writes a file.
param([switch]$Check, [switch]$RequestDraft)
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
    # Without a noun, "playable" collides with "a movie of". In editable
    # drafts the scene rule below keeps it paired with the actual medium.
    if ($RequestDraft) {
        $medium = New-GeniePhrase @('two D','three D','two dimensional','three dimensional','animated','short')
    }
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
    if ($RequestDraft) {
        $caution = New-GeniePhrase @('never','cancel','do not',"don't",'stop','how do I','without','I do not want to')
        $create.Append($caution, 0, 1)
    }
    $create.Append((New-GeniePhrase @('make','create','generate','build','design','draw','render','paint','compose','write','animate','export','prepare','model','illustrate')))
    $create.Append($article, 0, 1)
    $create.Append($medium, 0, 1)
    $create.Append($color, 0, 1)
    $create.Append($object)
    $create.Append($details, 0, 1)
    if ($RequestDraft) {
        # Give the recognizer a way to keep the whole clause. A second
        # action remains visible in the draft and is refused by the planner.
        $tail = New-GeniePhrase @('then','and','and then','after that','but')
        $tail.Append((New-GeniePhrase @('send','share','delete','publish','upload','post','email','open','print','cancel','stop')))
        $tail.Append((New-GeniePhrase @('it','this','that','the file')),0,1)
        $create.Append($tail, 0, 1)
    }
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
    $review = $false
    if ($RequestDraft) {
        # Take a second look at quantities when the recognizer has more
        # than one reading. No candidate value is supplied by the caller.
        function Get-GenieNumbers([string]$phrase) {
            $number = '\b(?:\d+|zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|point|minus|negative)\b'
            return ([regex]::Matches($phrase.ToLowerInvariant(), $number) | ForEach-Object { $_.Value }) -join ' '
        }
        function Test-GenieDraftReview($candidate) {
            if ($candidate.Confidence -lt 0.60) { return $true }
            $heard = Get-GenieNumbers $candidate.Text
            foreach ($choice in $candidate.Alternates) {
                # Compare both ways. A number missing from the best reading matters too.
                if ($heard -ne (Get-GenieNumbers $choice.Text)) { return $true }
                if ($choice.Text -match "\b(never|don['\u2019]t|do not|without|cancel|stop|send|sent|upload(?:ed|ing)?|publish(?:ed)?|post(?:ed)?|shar(?:e|ed)|delet(?:e|ed)|e-?mail(?:ed)?)\b") {
                    return $true
                }
            }
            return $false
        }
        $recognizer.MaxAlternates = 8
        # Each static rule is compiled once. Numeric limits and consent still
        # belong to the planner. Preserve negative requests and second actions.
        $phrases = @'
<grammar xmlns="http://www.w3.org/2001/06/grammar" version="1.0" xml:lang="en-US" root="request">
  <rule id="unit"><one-of><item>one</item><item>two</item><item>three</item><item>four</item><item>five</item><item>six</item><item>seven</item><item>eight</item><item>nine</item></one-of></rule>
  <rule id="small">
    <one-of>
      <item><ruleref uri="#unit"/></item>
      <item>ten</item><item>eleven</item><item>twelve</item><item>thirteen</item><item>fourteen</item>
      <item>fifteen</item><item>sixteen</item><item>seventeen</item><item>eighteen</item><item>nineteen</item>
      <item>
        <one-of><item>twenty</item><item>thirty</item><item>forty</item><item>fifty</item><item>sixty</item><item>seventy</item><item>eighty</item><item>ninety</item></one-of>
        <item repeat="0-1"><ruleref uri="#unit"/></item>
      </item>
    </one-of>
  </rule>
  <rule id="number">
    <one-of>
      <item><ruleref uri="#small"/></item>
      <item>
        <one-of><item>a hundred</item><item>one hundred</item><item>two hundred</item><item>three hundred</item><item>four hundred</item><item>five hundred</item><item>six hundred</item><item>seven hundred</item><item>eight hundred</item><item>nine hundred</item></one-of>
        <item repeat="0-1"><item repeat="0-1">and</item><ruleref uri="#small"/></item>
      </item>
    </one-of>
  </rule>
  <rule id="verb"><one-of><item>make</item><item>create</item><item>design</item><item>build</item><item>generate</item></one-of></rule>
  <rule id="article"><one-of><item>a</item><item>an</item><item>some</item><item>my</item><item>the</item></one-of></rule>
  <rule id="flower">
    <item repeat="0-1">
      <one-of><item>two</item><item>three</item></one-of>
      <one-of><item>D</item><item>dimensional</item></one-of>
    </item>
    <item repeat="0-1">
      <one-of><item>red</item><item>crimson</item><item>blue</item><item>gold</item><item>yellow</item><item>purple</item><item>black</item><item>white</item><item>pink</item><item>orange</item><item>violet</item><item>green</item><item>lavender</item><item>coral</item><item>teal</item></one-of>
    </item>
    <one-of><item>rose</item><item>flower</item><item>road</item><item>rope</item><item>house</item><item>horse</item><item>bird</item><item>robot</item></one-of>
    <item repeat="0-1">with <ruleref uri="#small"/> petals</item>
  </rule>
  <rule id="art">
    <one-of><item><ruleref uri="#verb"/></item><item>animate</item><item>draw</item><item>render</item><item>illustrate</item><item>paint</item><item>model</item></one-of>
    <item repeat="0-1"><ruleref uri="#article"/></item>
    <item repeat="0-1">
      <item repeat="0-1"><one-of><item>short</item><item>playable</item><item>animated</item></one-of></item>
      <one-of><item>game</item><item>film</item><item>video</item><item>movie</item></one-of>
      <one-of><item>of</item><item>about</item><item>with</item><item>featuring</item></one-of>
      <item repeat="0-1"><ruleref uri="#article"/></item>
    </item>
    <ruleref uri="#flower"/>
  </rule>
  <rule id="music">
    <one-of><item><ruleref uri="#verb"/></item><item>compose</item><item>write</item></one-of>
    <item repeat="0-1"><ruleref uri="#article"/></item>
    <item repeat="0-1"><one-of><item>gentle</item><item>dark</item><item>upbeat</item><item>dreamy</item><item>soft</item><item>calm</item><item>bright</item></one-of></item>
    <one-of><item>music</item><item>instrumental</item><item>loop</item><item>song</item><item>beat</item><item>soundtrack</item></one-of>
    <item repeat="0-1">at <ruleref uri="#number"/> beats per minute</item>
    <item repeat="0-1">for <ruleref uri="#small"/> seconds</item>
  </rule>
  <rule id="part">
    <one-of><item>make a</item><item>create a</item><item>build a</item><item>design a</item>
      <item><one-of><item><ruleref uri="#verb"/></item><item>model</item><item>draw</item></one-of>
        <item repeat="0-1"><ruleref uri="#article"/></item></item>
    </one-of>
    <item repeat="0-1"><one-of><item>red</item><item>crimson</item><item>blue</item><item>gold</item><item>yellow</item><item>purple</item><item>black</item><item>white</item><item>pink</item><item>orange</item><item>violet</item><item>green</item><item>lavender</item><item>coral</item><item>teal</item></one-of></item>
    <one-of><item>plate</item><item>tray</item><item>box</item><item>block</item><item>panel</item><item>bracket</item></one-of>
    <ruleref uri="#number"/> by <ruleref uri="#number"/>
    <item repeat="0-1">by <ruleref uri="#number"/></item>
    <one-of><item>millimeters</item><item>centimeters</item><item>inches</item></one-of>
  </rule>
  <rule id="tool">
    <one-of>
      <item>show an example of tool</item><item>show a demo of tool</item><item>show the example for tool</item><item>show the demo for tool</item>
      <item>run an example of tool</item><item>run a demo of tool</item><item>run the example for tool</item><item>run the demo for tool</item>
      <item>try an example of tool</item><item>try a demo of tool</item><item>try the example for tool</item><item>try the demo for tool</item>
    </one-of>
    <one-of>
      <item><item repeat="0-1">number</item><ruleref uri="#number"/></item>
      <item>digits <item repeat="3"><one-of><item>zero</item><item><ruleref uri="#unit"/></item></one-of></item></item>
    </one-of>
  </rule>
  <rule id="picture">
    <one-of><item>this</item><item>the</item><item>my</item></one-of>
    <one-of><item>photo</item><item>picture</item><item>image</item><item>screenshot</item></one-of>
  </rule>
  <rule id="input">
    <one-of>
      <item>
        <one-of><item>use tripo S R on</item><item>use tesseract on</item><item>run tesseract on</item><item>extract the text from</item><item>read the text in</item><item>describe</item><item>identify</item></one-of>
        <ruleref uri="#picture"/>
      </item>
      <item>
        <one-of><item>turn</item><item>convert</item><item>transform</item></one-of>
        <ruleref uri="#picture"/> into a
        <one-of><item>three D model</item><item>three dimensional model</item><item>mesh</item><item>three D mesh</item></one-of>
      </item>
    </one-of>
  </rule>
  <rule id="request" scope="public">
    <item repeat="0-1"><one-of><item>hey genie</item><item>genie</item><item>tee</item><item>please</item><item>can you</item><item>could you</item></one-of></item>
    <item repeat="0-1"><one-of><item>never</item><item>do not</item><item>don't</item><item>cancel</item><item>stop</item><item>I do not want to</item><item>how do I</item><item>without</item></one-of></item>
    <one-of>
      <item><ruleref uri="#art"/></item><item><ruleref uri="#music"/></item><item><ruleref uri="#part"/></item>
      <item><ruleref uri="#tool"/></item><item><ruleref uri="#input"/></item>
    </one-of>
    <item repeat="0-1">
      <one-of><item>then</item><item>and</item><item>and then</item><item>after that</item><item>but</item></one-of>
      <one-of><item>upload</item><item>send</item><item>share</item><item>publish</item><item>post</item><item>delete</item><item>save</item><item>email</item><item>open</item><item>print</item><item>run</item><item>cancel</item><item>stop</item></one-of>
      <item repeat="0-1"><one-of><item>it</item><item>this</item><item>that</item><item>the file</item></one-of></item>
    </item>
  </rule>
</grammar>
'@
        $source = [IO.StringReader]::new($phrases)
        $reader = [Xml.XmlReader]::Create($source)
        try {
            $rules = [System.Speech.Recognition.SrgsGrammar.SrgsDocument]::new($reader)
            $hint = [System.Speech.Recognition.Grammar]::new($rules)
            $hint.Priority = 1
            $recognizer.LoadGrammar($hint)
        } finally {
            $reader.Dispose()
            $source.Dispose()
        }
        # Short, common scene openings are also independent phrase choices.
        # Do not require the recognizer to guess the entire opening from
        # nested optional words. The subject and its count stay separate.
        $scene = [System.Speech.Recognition.GrammarBuilder]::new()
        $scene.Append($prefix, 0, 1)
        $scene.Append($caution, 0, 1)
        $scene.Append((New-GeniePhrase @('make a game','create a game','build a game','make a movie','create a movie','make a film','make a video','create a video')))
        $scene.Append((New-GeniePhrase @('of','about','with','featuring')))
        $scene.Append($article, 0, 1)
        $scene.Append($color, 0, 1)
        $scene.Append($object)
        $scene.Append($details, 0, 1)
        $scene.Append($tail, 0, 1)
        Add-GenieGrammar $scene

        # Leave the subject or body unconstrained. No user text, file names
        # or permissions enter the static rules.
        $free = [System.Speech.Recognition.GrammarBuilder]::new()
        $free.Append($prefix, 0, 1)
        $free.Append($caution, 0, 1)
        $free.Append((New-GeniePhrase @('draw','paint','illustrate','make a portrait of','make a short movie of','make a video of','make a checklist of','write a note about',
            'use stable diffusion XL to draw','use S D X L to draw','use juggernaut to draw','use voicebox to read aloud',
            'use kokoro to read','use L T X to make a video of','use ace step to compose',
            'ask qwen three point five','ask gemma four E four B','ask gemma four twenty six B')))
        $free.AppendDictation()
        Add-GenieGrammar $free

        $compare = [System.Speech.Recognition.GrammarBuilder]::new()
        $compare.Append($prefix, 0, 1)
        $compare.Append($caution, 0, 1)
        $compare.Append('reranker question')
        $compare.AppendDictation()
        $compare.Append('first passage')
        $compare.AppendDictation()
        $compare.Append('next passage')
        $compare.AppendDictation()
        Add-GenieGrammar $compare
    }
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
        if ($RequestDraft) {
            # An uncertain draft stays editable. Never splice in an alternate
            # interpretation or keep the alternatives in the returned data.
            if (Test-GenieDraftReview $result) { $review = $true }
        }
        $text.Add($result.Text)
        if ($text.Count -ge 32) { break }
    } while ($memory.Position -lt $memory.Length)
    [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
    $words = $text -join ' '
    if ($RequestDraft) {
        [Console]::WriteLine((ConvertTo-Json -Compress -InputObject @{text=$words; review=$review}))
    } else {
        [Console]::WriteLine($words)
    }
}
finally {
    $recognizer.Dispose()
    $memory.Dispose()
}
