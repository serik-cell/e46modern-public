using namespace System.Windows
using namespace System.Windows.Controls

$analysisPages=@(
    @{label='Motorrapport';key='report'},
    @{label='Motorvärden';key='measurements'},
    @{label='Felkodsbok';key='lookup'}
)
$codebook=[ordered]@{}
$guides=@{}
foreach($row in Import-Csv "$PSScriptRoot\Guide.tsv" -Delimiter ([char]9) -Header Id,Area,Hint -Encoding utf8){
    $guides.Add($row.Id,$row)
}
foreach($row in Import-Csv "$PSScriptRoot\Faults.tsv" -Delimiter ([char]9) -Header Number,Id,Label -Encoding utf8){
    $code=[int]$row.Number
    if(!$guides.ContainsKey($row.Id) -or $code -notin 1..255 -or !$row.Label){throw 'Codebook'}
    $codebook.Add($row.Number,@{code=$code;label=$row.Label;guide=$guides[$row.Id]})
}
if($codebook.Count -ne 168){throw 'Incomplete codebook'}

function Assert-Analysis($model) {
    $a=$model.analysis
    if($a -isnot [Collections.IDictionary]){throw 'Analysis missing'}
    foreach($group in $model.groups){
        if($group.mode -in 'faults','shadow'){
            if($a.Contains($group.mode) -ne ($group.state -eq 'complete')){throw 'Memory state'}
            if($group.state -ne 'complete'){continue}
            $codes=$a[$group.mode]
            if($codes -isnot [array] -or $codes.Count -gt 25){throw 'Fault list'}
            $entries=@(foreach($row in $group.fields){if($row[0] -eq 'BMW-kod, aktiv status okänd'){$row[1]}})
            if($entries.Count -ne $codes.Count){throw 'Fault fields'}
            for($i=0;$i -lt $codes.Count;$i++){
                if($codes[$i] -isnot [long] -or $codes[$i] -notin 1..255 -or
                   $entries[$i] -cne ('{0} (0x{0:X2})' -f $codes[$i])){throw 'Fault number'}
            }
        }
        if($group.mode -eq 'snapshot' -and $a.Contains('sample') -ne ($group.state -eq 'complete')){throw 'Sample state'}
        if($group.mode -eq 'check' -and $group.state -ne 'complete' -and $a.Contains('cooling')){throw 'Temperature state'}
    }
    if($a.Contains('sample')){Assert-EngineData @{snapshot=$a.sample;mode='snapshot';state='complete'}}
    if($a.Contains('cooling')){Assert-Pair $a.cooling -48 143.25}
    if($a.Contains('power')){
        Assert-Reading $a.power.volts 0 25.9
        if($a.power.partial -isnot [bool] -or $a.power.stamp -notmatch '\A\d{4}-\d\d-\d\d   \d\d:\d\d:\d\d\z'){throw 'Supply'}
    }
    foreach($note in $a.links){
        if(!$a.Contains('faults') -or $note -isnot [string] -or $note.Length -gt 180 -or $note -match '[\x00-\x1f]'){throw 'Link'}
    }
}

function Find-Codes([string]$query) {
    $q=$query.Trim()
    if($q -match '\A[0-9]{1,3}\z'){$number=[int]$q}
    elseif($q -match '\A0x([0-9a-f]{1,2})\z'){$number=[Convert]::ToInt32($Matches[1],16)}
    else{
        foreach($entry in $codebook.Values){
            if(("$($entry.label) $($entry.guide.Area)").Contains($q,[StringComparison]::OrdinalIgnoreCase)){$entry}
        }
        return
    }
    if($codebook.Contains([string]$number)){$codebook[[string]$number]}
}
function Add-CodeLinks($panel,$codes) {
    foreach($code in @($codes|Sort-Object -Unique)){
        $name=$codebook[[string]$code].label
        if(!$name){$name='Okänd MS43-kod'}
        $link=New-ActionButton $panel "code$code" ('{0}   /   0x{0:X2}      {1}    →' -f [int]$code,$name)
        $link.Tag=[string]$code
        $link.HorizontalContentAlignment='Left'
        $link.Content=New-Label $link.Content 14 $white 'SemiBold'
        $link.Add_Click({
            $query=$this.Tag
            Show-Page 'Analysis' 2
            $script:lookup.Text=$query
        })
    }
}
function Show-LookupResults {
    $p=$script:matchesPanel
    $p.Children.Clear()
    $rows=@(Find-Codes $script:lookup.Text)
    $start=$script:offset
    $end=[Math]::Min($start+8,$rows.Count)
    $script:prevCodes.IsEnabled=$start -gt 0
    $script:nextCodes.IsEnabled=$end -lt $rows.Count
    $script:prevCodes.Visibility=$script:nextCodes.Visibility=if($rows.Count -gt 8){'Visible'}else{'Collapsed'}
    $script:clearCodes.Visibility=if($script:lookup.Text.Length){'Visible'}else{'Collapsed'}
    $script:resultCount.Text=if($rows.Count -eq 1){'1 träff'}elseif($rows.Count){"$($start+1)–$end av $($rows.Count)"}else{'Ingen träff'}
    if(!$rows.Count){
        Add-VisitText $p 'Koden eller sökordet saknas i den här listan. Kontrollera att numret kommer från MS43 och att du valt rätt talbas.' $amber
    }elseif($rows.Count -eq 1){
        $entry=$rows[0]
        Add-VisitHeading $p ('BMW {0}    /    0x{0:X2}    ·    {1}' -f $entry.code,$entry.guide.Area)
        [void]$p.Children.Add((New-Label $entry.label 21 $white 'SemiBold' '0,5,0,3'))
        Add-VisitText $p $entry.guide.Hint $white
        Add-VisitText $p 'Den här beskrivningen gäller kodens betydelse. Kontrollera om den finns lagrad och vilken status verkstaden har bekräftat.'
        if($script:model.state -eq 'ok'){
            foreach($key in 'faults','shadow'){
                $g=$script:groups[$key]
                $state=if($g.state -ne 'complete'){'Okänt'}elseif($entry.code -in $script:model.analysis[$key]){'Registrerad'}else{'Saknas i provet'}
                $title=if($g.stamp){"$($g.label)   $($g.stamp) UTC"}else{$g.label}
                Add-Row $p $title $state
            }
        }
    }else{
        Add-CodeLinks $p @($rows[$start..($end-1)].code)
    }
}
function Show-Codebook($panel) {
    Add-VisitText $panel '168 BMW-koder för MS43. Sök på namn, decimal kod (18) eller hexkod (0x12). Generiska P-koder använder en annan numrering.'
    $script:lookup=[TextBox]::new()
    $script:lookup.Margin='0,14,0,8'
    $script:lookup.Padding='11,8'
    $script:lookup.FontSize=16
    $script:lookup.MaxLength=70
    $script:lookup.Background='#101317'
    $script:lookup.Foreground=$script:lookup.CaretBrush=$white
    $script:lookup.BorderBrush='#59616B'
    [Automation.AutomationProperties]::SetName($script:lookup,'Sök MS43-kod')
    [Automation.AutomationProperties]::SetAutomationId($script:lookup,'LookupCode')
    [void]$panel.Children.Add($script:lookup)
    $nav=[WrapPanel]::new()
    $script:prevCodes=New-ActionButton $nav 'codePrev' '← Föregående'
    $script:nextCodes=New-ActionButton $nav 'codeNext' 'Nästa →'
    $script:clearCodes=New-ActionButton $nav 'codeReset' 'Rensa sökning'
    $script:clearCodes.Add_Click({$script:lookup.Clear();[void]$script:lookup.Focus()})
    $script:resultCount=New-Label '' 14 $amber 'SemiBold' '6,7,0,0'
    [void]$nav.Children.Add($script:resultCount)
    [void]$panel.Children.Add($nav)
    $script:matchesPanel=[StackPanel]::new()
    [void]$panel.Children.Add($script:matchesPanel)
    $script:offset=0
    $script:lookup.Add_TextChanged({$script:offset=0; Show-LookupResults})
    $script:prevCodes.Add_Click({$script:offset-=8;Show-LookupResults})
    $script:nextCodes.Add_Click({$script:offset+=8;Show-LookupResults})
    Show-LookupResults
}

function Add-ReportActions($panel) {
    $row=[WrapPanel]::new()
    $row.Margin='0,14,0,0'
    $values=New-ActionButton $row 'measure' 'Motorvärden   →'
    $values.Add_Click({Show-Page 'Analysis' 1})
    $memory=New-ActionButton $row 'faultDetails' 'Felposter och mätvärden   →'
    $memory.Add_Click({Show-Page 'Readings' 4})
    $book=New-ActionButton $row 'lookup' 'Sök felkod   →'
    $book.Add_Click({Show-Page 'Analysis' 2})
    [void]$panel.Children.Add($row)
}

function Show-MotorReport($panel,$a) {
    $power=$a.power
    if($power -and ($power.volts -lt 12 -or $power.volts -gt 15)){
        Add-VisitText $panel "Stopp vid senaste provet   ·   $(Format-Number $power.volts) V   ·   $($power.stamp) UTC. Utanför läsarens gränser. Kontrollera matningen oberoende." $amber
    }
    if($script:model.history.periods.Count){
        $check=$script:model.history.periods[0].attempts | Where-Object mode -eq 'check' | Select-Object -First 1
        if($check.state -eq 'unfinished'){
            Add-VisitText $panel 'Senaste motorkontrollen saknar sluttid och kan fortfarande pågå. Se Historik för tidigare motorkontroller.' $amber
        }
    }
    $review=Get-FaultReview $script:model.history
    if($review.original -and $review.state -in 'original','present','absent'){
        Add-VisitText $panel (Get-FaultText $review) $white
    }elseif($review.latest.order_uncertain){
        Add-VisitText $panel 'En äldre avläsning saknar sluttid. Jämförelsen med tidigare felminne är pausad eftersom försöken kan ha överlappat.' $amber
    }
    foreach($key in 'faults','shadow'){
        $g=$script:groups[$key]
        $stamp=if($g.stamp){"$($g.stamp) UTC"}else{'Ej avläst'}
        if($g.state -ne 'complete'){
            Add-VisitHeading $panel "$($g.label)   /   Okänt"
            $reason=if($key -eq 'shadow'){Get-ShadowNote}elseif($g.state -eq 'missing'){'Ingen lagrad avläsning sedan identifieringen.'}else{'Ofullständigt försök. Tidigare koder används inte som resultat.'}
            Add-VisitText $panel "$stamp   ·   $reason"
            continue
        }
        $codes=$a[$key]
        $summary=if(!$codes.Count){'Inga poster i provet'}else{"$($codes.Count) $(if($codes.Count -eq 1){'post'}else{'poster'})"}
        Add-VisitHeading $panel "$($g.label)   /   $summary"
        [void]$panel.Children.Add((New-Label "$stamp   ·   Aktiv status okänd" 13 $muted 'Normal' '0,3,0,8'))
        Add-CodeLinks $panel $codes
        if($key -eq 'faults' -and $codes.Count){
            foreach($note in $a.links){Add-VisitText $panel $note $amber}
            $first=$codebook[[string]$codes[0]]
            if($codes.Count -eq 1 -and $first){Add-VisitText $panel $first.guide.Hint}
            if($codes.Count -gt @($codes|Sort-Object -Unique).Count){Add-VisitText $panel 'En knapp per unik kod. Alla poster finns i Avläsningar.'}
        }
    }
    Add-ReportActions $panel
    $missing=@(foreach($name in 'check','snapshot','oxygen','idle','ron'){
        if($script:groups[$name].state -ne 'complete'){$script:groups[$name].label}
    })
    if($missing.Count){Add-VisitText $panel ("Saknar fullständigt prov   ·   "+($missing -join ', '))}
}

function Show-Measurements($panel,$a) {
    Add-VisitHeading $panel 'DME-spänning med motorn av'
    if($a.power){
        $kind=if($a.power.partial){'Delprov från ett avbrutet försök'}else{'Senaste provet'}
        $hint=if($a.power.volts -lt 12 -or $a.power.volts -gt 15){'Utanför läsarens intervall 12–15 V.'}else{'Laddningsgrad och startreserv är okända.'}
        Add-Row $panel $kind "$(Format-Number $a.power.volts) V"
        Add-VisitText $panel "$($a.power.stamp) UTC   ·   $hint"
    }else{Add-VisitText $panel 'Det senaste försöket saknar verifierat spänningsprov med motorn av.'}

    $check=$script:groups.check
    Add-VisitHeading $panel 'Temperaturer'
    if($check.state -eq 'complete'){
        Add-VisitText $panel "$($check.stamp) UTC   ·   Stillastående motor"
        Add-Row $panel 'Kylvätska   /   Olja   /   Insug' "$(Get-Value check Kylvätska)   /   $(Get-Value check Olja)   /   $(Get-Value check Insugsluft) °C"
        if($a.cooling){
            $outlet=Format-Number $a.cooling[1]
            $delta=Format-Delta ($a.cooling[0] - $a.cooling[1]) 2
            Add-Row $panel 'Kylarutlopp   /   Motor − utlopp' "$outlet °C   /   $delta °C"
        }
        Add-VisitText $panel 'Ett stillastående prov visar varken termostatens förlopp eller oljetrycket.'
    }else{Add-VisitText $panel 'Senaste motorkontrollen saknas eller avbröts.'}

    Add-VisitHeading $panel 'Bränsleanpassning och VANOS'
    if($a.sample){
        $s=$a.sample
        Add-EngineSample $panel @{stamp=$script:groups.snapshot.stamp;snapshot=$s} 'fuel'
        Add-VisitText $panel 'Positiv skillnad betyder högre värde på bank 2. Jämför samma typ av anpassning. Skillnaden ensam kan inte bekräfta ett insugsläckage.'
        if($s.rpm){
            Add-HistoryLine $panel 'Kamaxel' 'Faktiskt   /   Börvärde' 'Faktiskt − börvärde' $muted
            Add-EnginePair $panel 'Insug' $s.intake 3 '°' '°' $true
            Add-EnginePair $panel 'Avgas' $s.exhaust 3 '°' '°' $true
            Add-VisitText $panel 'Vinklar i vevaxelgrader. Ett positivt värde ligger över börvärdet. Regleringens hastighet går inte att avgöra.'
        }else{Add-VisitText $panel 'Motor av. Kamvinklar och lambdaintegratorer utelämnas.'}
    }else{
        Add-VisitText $panel 'Ingen fullständig ögonblicksbild. Bankerna och kamvinklarna kan inte jämföras.'
    }
    foreach($key in 'oxygen','idle','ron'){
        $g=$script:groups[$key]
        if($g.state -ne 'complete'){continue}
        Add-VisitHeading $panel "$($g.label)   /   $($g.stamp) UTC"
        foreach($row in $g.fields){Add-Row $panel $row[0] (($row[1]+' '+$row[2]).Trim())}
        if($key -eq 'oxygen'){Add-VisitText $panel 'Fyra värden lästa i följd kan inte visa hur sonderna växlar över tid.'}
        if($key -eq 'ron'){Add-VisitText $panel 'En inlärd knackanpassning kan inte avslöja tankens oktantal.'}
    }
}
function Show-Analysis($panel,$item) {
    [void]$panel.Children.Add((New-Label 'MS43    /    ANALYS    /    OFFLINE' 13 $amber 'SemiBold'))
    [void]$panel.Children.Add((New-Label $item.label 26 $white 'SemiBold' '0,3,0,3'))
    if($item.key -eq 'lookup'){Show-Codebook $panel;return}
    if($script:model.state -ne 'ok'){
        Add-VisitText $panel 'Inga verifierade loggar. Felkodsboken är fortfarande tillgänglig.' $amber
        return
    }
    [void]$panel.Children.Add((New-Label 'Senaste försök per läge sedan identifieringen. Proverna kan vara från olika besök. Preliminära värden.' 14 $muted))
    if($item.key -eq 'report'){Show-MotorReport $panel $script:model.analysis}
    else{Show-Measurements $panel $script:model.analysis}
}
