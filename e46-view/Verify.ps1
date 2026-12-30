$ErrorActionPreference='Stop'
$d="$env:LOCALAPPDATA\e46modern\dashboard"
function Get-SessionHashes {
    if(!(Test-Path -LiteralPath "$env:LOCALAPPDATA\e46modern\sessions" -PathType Container)){return ''}
    (Get-ChildItem "$env:LOCALAPPDATA\e46modern\sessions" -File | Sort-Object Name | ForEach-Object {$_.Name+(Get-FileHash -LiteralPath $_.FullName).Hash}) -join ','
}
$before=Get-SessionHashes
. "$d\Dashboard.ps1"
if((Get-Snapshot).state -eq 'empty'){
    if($ui.Export.IsEnabled -or $script:model){throw 'Unexpected session'}
    foreach($tab in 'Tests','Garage','Workshop','Tools','Analysis'){
        Show-Page $tab 0
        for($i=0;$i -lt $ui.Choices.Children.Count;$i++){Show-Item $i}
    }
    Show-Page Analysis 2
    $script:lookup.Text='0x12'
    if($script:resultCount.Text -ne '1 träff' -or $codebook.Count -ne 168){throw 'Codebook'}
    & $python -I -B -S "$d\reader_actions.py" selftest
    if($LASTEXITCODE -ne 0){throw 'Offline self-test failed'}
    if($before -cne (Get-SessionHashes)){throw 'Sessions changed'}
    'Offline verification passed without a local IDENT. Saved reports were not tested.'
    return
}
if($script:model.state -ne 'ok' -or $ui.Metrics.Children.Count -ne 4){throw 'Initial state failed'}
function Push-Button($button) {
    $button.RaiseEvent([System.Windows.RoutedEventArgs]::new([System.Windows.Controls.Button]::ClickEvent))
}
# All style checks stay in memory and leave the user's choices untouched.
foreach($colorName in $finishes.Keys){
    Set-Paint $colorName
    if($ui.PaintSwatch.Background -ne $car.FindName('Bodywork').Fill -or
       !($ui.PaintChoice.ContextMenu.Items | Where-Object {$_.Header -eq $colorName -and $_.IsChecked})){
        throw 'Missing paint selection'
    }
}
Set-Paint $finish
if(!$available.Count -or $fontPref.face -cnotin $available -or $fontPref.size -notin $fontSizes){throw 'Terminal preferences'}
if(@($fontMenu.Items|Where-Object IsChecked).Count -ne 2){throw 'Font menu'}
if('IosevkaTerm NFM' -in $available){
    $face=[Windows.Media.Typeface]::new('IosevkaTerm NFM')
    $glyphs=$null
    if(!$face.TryGetGlyphTypeface([ref]$glyphs)){throw 'Font not loaded'}
    foreach($c in 'ÅÄÖåäö─│┌└┐╭╮╰╯▌▐⠋⠙⠸⣀✻✓✔✗⚠⚡✦✢✳✽⏺⎿❯→●·…↳↵➜◆▲'.ToCharArray()){
        if(!$glyphs.CharacterToGlyphMap[[int]$c]){throw "Missing glyph $c"}
    }
}
'Paint, terminal fonts and symbol checks OK'
# Synthetic only. Construct process arguments without starting any reader.
Push-Button $ui.Tests
if($script:page -ne 'Tests' -or $diag.buttons.Count -ne 9 -or $diag.buttons.check.IsEnabled){throw 'Initial state'}
$diag.ports=@{COM7=('a'*64)}
Set-PortChoices
Sync-ReadControls
if($diag.buttons.check.IsEnabled){throw 'Automatic port selection'}
$diag.picker.ContextMenu.Items[0].RaiseEvent([Windows.RoutedEventArgs]::new([Windows.Controls.MenuItem]::ClickEvent))
if(!$diag.buttons.check.IsEnabled -or $diag.buttons.faults.IsEnabled){throw 'Missing check gate'}
$oldCheck=$script:groups.check
$oldShadow=$script:groups.shadow
$script:groups.check=@{attempt='20250101000000000000';state='complete';fields=@()}
$script:groups.shadow=@{state='missing';fields=@()}
$diag.check=$script:groups.check.attempt
Sync-ReadControls
if(!$diag.ack.IsEnabled -or $diag.buttons.ron.IsEnabled){throw 'Missing manual gate'}
$diag.ack.IsChecked=$true
Sync-ReadControls
foreach($plan in 'check','faults','shadow','ron','assembly','software','snapshot','oxygen','idle'){
    if(!$diag.buttons[$plan].IsEnabled){throw "Missing $plan"}
    $info=New-OperatorStart $plan
    $argsList=$info.ArgumentList
    $expected=if($plan -eq 'check'){'initial'}else{$diag.check}
    if($info.FileName -ne $python -or !$info.UseShellExecute -or $info.RedirectStandardInput -or
       $argsList.Count -ne 9 -or $argsList[3] -ne "$d\reader_actions.py" -or
       ($argsList[4..6] -join ' ') -cne "operator $plan COM7" -or $argsList[8] -cne $expected){throw 'Launch configuration'}
}
$script:groups.shadow.fields=,@('Råsvar','Sparat privat för avkodning','')
if(Test-ReadAllowed 'shadow'){throw 'Repeat shadow'}
if((Test-ReadAllowed 'ident') -or (Test-ReadAllowed 'faults --port COM1')){throw 'Unexpected action'}
$diag.process=$true
if(Test-ReadAllowed check){throw 'Concurrent attempt'}
$diag.process=$null
$diag.port='COM7 --port COM1'
if(Test-ReadAllowed check){throw 'Port parsing'}
$diag.port='COM7'
$diag.check='20010101000000000000'
if(Test-ReadAllowed faults){throw 'Stale check'}
$diag.port=$diag.check=$diag.message=''
$diag.ports=@{}
$script:groups.check=$oldCheck
$script:groups.shadow=$oldShadow
Push-Button $ui.Choices.Children[1]
$reportButtons=$ui.ContentPanel.Children[3].Children
foreach($reportButton in $reportButtons[0,1,2,5]){
    Push-Button $reportButton
    if(!$diag.reportBox.Text -or $diag.reportBox.Text -notmatch 'MS43'){throw 'Offline report missing'}
}
Push-Button $reportButtons[4]
if($script:page -ne 'Workshop' -or $script:selection -ne 3){throw 'ZUSB comparison'}
Push-Button $ui.Overview
'Test buttons, port, session and offline reports OK'
Push-Button $ui.SeeFaults
if($script:page -ne 'Readings' -or $ui.ContentPanel.Children[1].Text -ne 'Lagrade fel'){throw 'Fault link'}
Assert-History $script:model.history
if(!$script:model.history.periods.Count){throw 'No history'}
Push-Button $ui.Analysis
Show-Page 'Analysis' 2
if ($script:matchesPanel.Children.Count -ne 8 -or $script:prevCodes.IsEnabled){throw 'Initial codes'}
foreach($entry in $codebook.Values){
    $decimal=@(Find-Codes ([string]$entry.code))
    $hex=@(Find-Codes ('0x{0:X2}' -f $entry.code))
    if($decimal.Count -ne 1 -or $hex.Count -ne 1 -or $decimal[0] -ne $entry -or $hex[0] -ne $entry){throw 'Code lookup'}
}
if((Find-Codes '0x12').code -ne 18 -or (Find-Codes '12').code -ne 12 -or (Find-Codes '0xcb').code -ne 203 -or
   @(Find-Codes 'TÄNDNING').Count -lt 6 -or @(Find-Codes '0xFF').Count){throw 'Search format'}
Push-Button $script:nextCodes
if($script:offset -ne 8){throw 'Code paging'}
Push-Button $script:prevCodes
Push-Button $script:matchesPanel.Children[0]
if ($script:lookup.Text -ne '1' -or $script:resultCount.Text -ne '1 träff'){throw 'Code detail'}
Push-Button $script:clearCodes
if ($script:matchesPanel.Children.Count -ne 8){throw 'Reset lookup'}
$script:lookup.Text='P0018'
if($script:resultCount.Text -ne 'Ingen träff'){throw 'Generic code'}
'168 MS43 codes, search, details and paging OK'
foreach($tab in 'Analysis','Readings','Tools','Garage','Workshop','History'){
    Push-Button $ui[$tab]
    foreach ($b in $ui.Choices.Children) {
        Push-Button $b
        if ($ui.ContentPanel.Children[1].Text -ne $b.Content) {throw 'Button did not switch'}
    }
    "$tab buttons OK $($ui.Choices.Children.Count)"
}
if ($ui.Export.Visibility -ne 'Collapsed') {throw 'History export ambiguity'}
Push-Button $ui.Reload
if ($ui.ContentPanel.Children[1].Text -ne 'Alla försök') {throw 'Lost history selection'}
Push-Button $ui.Overview
$valid=$python
$python="$d\missing.exe"
Push-Button $ui.Reload
if ($ui.Export.IsEnabled -or $script:groups.Count -or $script:model -or (Get-Value 'check' 'DME-spänning') -ne '—') {throw 'Stale data'}
Push-Button $ui.Readings
if($ui.Choices.Children.Count){throw 'Old readings'}
Push-Button $ui.History
if($ui.Choices.Children.Count){throw 'Old history'}
Show-Page 'Analysis' 2
$script:lookup.Text='0x12'
if($script:resultCount.Text -ne '1 träff'){throw 'Offline lookup'}
Push-Button $ui.History
$python=$valid
Push-Button $ui.Reload
if(!$ui.Export.IsEnabled -or $script:model.state -ne 'ok'){throw 'Refresh failed'}
if($before -cne (Get-SessionHashes)){throw 'Sessions changed'}
'No stale data, refresh restored and session hashes unchanged'
foreach($bad in @($null,$true,'1,2',0.5,[double]::NaN,[double]::NegativeInfinity)){
    $rejected=$false
    try { Assert-Reading $bad 1 5 } catch {$rejected=$true}
    if(!$rejected){throw 'Bad numeric type'}
}
if ((Format-Delta (-0.00001) 2) -ne '0,00'){throw 'Negative zero'}
$sample=@{rpm=765;coolant=87.5;additive=@(-0.15,0.0);multiplicative=@(2.1,-0.5);integrators=@(0.0,0.01);intake=@(69.25,72.0);exhaust=@(-80.25,-78.0)}
$r=@{stamp='2026-01-01   12:00:00';mode='snapshot';state='complete';snapshot=$sample}
Assert-EngineData $r
$display=[Windows.Controls.StackPanel]::new()
Add-EngineSample $display $r 'fuel'
if($display.Children[2].Children[2].Text -ne '+0,150 ms' -or
   $display.Children[3].Children[2].Text -notmatch '2,60 procentenheter$' -or
   $display.Children[3].Children[2].Text -match '^\+'){throw 'Bank direction'}
$display.Children.Clear()
Add-EngineSample $display $r 'cams'
if($display.Children[3].Children[2].Text -notmatch '^[-−]2,250 °$'){throw 'Exhaust sign'}
$trial=@{sample=$sample;cooling=@(85.5,80.25);faults=@([long]18);links=@()}
$mockGroups=@(
    @{mode='check';state='complete'},
    @{mode='snapshot';state='complete'},
    @{mode='faults';state='complete';fields=,@('BMW-kod, aktiv status okänd','18 (0x12)','')}
)
Assert-Analysis @{groups=$mockGroups;analysis=$trial}
$display.Children.Clear()
Show-Measurements $display $trial
if('Faktiskt − börvärde' -notin @($display.Children | Where-Object {$_ -is [Windows.Controls.Grid]} | ForEach-Object {$_.Children[2].Text})){throw 'Cam report'}
$trial.faults=@([long]12)
$rejected=$false
try { Assert-Analysis @{groups=$mockGroups;analysis=$trial} } catch {$rejected=$true}
if(!$rejected){throw 'Code disagrees with report'}
$sample.rpm=0
$rejected=$false
try {Assert-EngineData $r} catch {$rejected=$true}
if(!$rejected){throw 'Zero RPM accepted live cams'}
'Engine units, signs and numeric guards OK'
$originalPath=$garagePath
$temp=[IO.Directory]::CreateTempSubdirectory('offline-ui-')
try{
    $garagePath=$temp.FullName
    Save-Service 'oil' '2020-03-01' '123456'
    Save-Service 'arm' '2020-03-02' ''
    $saved=@(Get-GarageEntries)
    if($saved.Count -ne 2 -or ($saved|Where-Object kind -eq 'oil').km -ne 123456 -or
      $null -ne ($saved|Where-Object kind -eq 'arm').km){throw 'Log readback'}
    foreach($test in @(@('oil','2020-03-01','10'),@('oil','2099-12-01','1'),@('oil','2020-03-04','-1'),@('oil','2020-02-31','2'),@('../unsafe','2020-02-13','1'))){
        $rejected=$false
        try{Save-Service @test}catch{$rejected=$true}
        if(!$rejected){throw 'Invalid entry allowed'}
    }
    if ((Get-GarageEntries|Where-Object kind -eq 'oil').km -ne 123456){throw 'Overwritten'}
    Show-Page 'Garage' 0
    Show-Page 'Garage' 2
    $prices[0].Text='18,00'
    $prices[1].Text='20.00'
    $prices[2].Text='10,8'
    $prices[3].Text='11.2'
    Push-Button ($ui.ContentPanel.Children | Where-Object {$_ -is [Windows.Controls.Button]})
    if ($costText.Text -notmatch '201,60' -or $costText.Text -notmatch '216,00' -or $costText.Text -notmatch '12,00'){throw 'Fuel calculation'}
    $prices[0].Text=''
    if ($costText.Text){throw 'Stale calculation'}
    $prices[0].Text='18,00'; $prices[3].Text=''
    Push-Button ($ui.ContentPanel.Children | Where-Object {$_ -is [Windows.Controls.Button]})
    if ($costText.Text -notmatch '12,00' -or $costText.Text -match 'billigare'){throw 'Break even without assumptions'}
    'Service, duplicates, invalid dates and fuel math OK'
    Save-Fill (New-Fill '2025-01-02' 1000 98 50 21 full 0) $false 0
    Save-Fill (New-Fill '2025-01-02' 1300 98 10 20 partial 0) $false 1
    Save-Fill (New-Fill '2025-01-03' 1500 98 '30,0' 18 full 0) $false 2
    $log=Get-FillLog
    $report=Measure-Fills $log.entries
    $rates=Get-FillRates $report.totals['98']
    if($rates.usage -ne 8 -or $rates.perMil -ne 14.8d){throw 'Receipt totals'}
    $file=Join-Path (Get-FillFolder) '00000003.fill'
    $hash=(Get-FileHash $file).Hash
    Save-Fill (New-Fill '2025-01-03' 1500 95 30 18 full 0) $true 3
    if((Get-FileHash $file).Hash -ne $hash){throw 'Receipt overwritten'}
    $rejected=$false
    try{Save-Fill (New-Fill '2025-01-03' 2000 95 40 19 full 0) $false 3}catch{$rejected=$true}
    if(!$rejected){throw 'Stale receipt revision'}
    Save-Fill (New-Fill '2025-01-04' 2000 95 40 19 full 0) $false 4
    Save-Fill (New-Fill '2025-01-05' 2400 95 30 19 full 0) $false 5
    Save-Fill (New-Fill '2025-01-06' 3200 95 40 19 full 1) $false 6
    $log=Get-FillLog
    $report=Measure-Fills $log.entries
    if(($report.periods.key -join ',') -ne 'change,transition,95' -or $report.gaps -ne 1 -or $report.totals['95'].km -ne 400){throw 'Grade separation'}
    Show-Page 'Garage' 3
    Push-Button ($ui.ContentPanel.Children | Where-Object Content -eq 'Rätta senaste tankningen')
    if(!$script:fillForm.replace -or $script:fillForm.km.Text -ne '3200' -or !$script:fillForm.gap.IsChecked){throw 'Correction form'}
    'Full tanks, partial fills, changes, gaps and corrections OK'
} finally {
    $garagePath=$originalPath
    $temp.Delete($true)
}
foreach($case in @(
    @('7000001','stämmer överens'),
    @('7000000','grundnumret'),
    @('7000002','programvarunumret'),
    @('7000003','skiljer sig'),
    @('7000001 ','exakt sju'),
    @('ABC7000','exakt sju'),
    @('70000010','exakt sju'),
    @('700001','exakt sju'),
    @('0700001','exakt sju')
)){
    if ((Get-AssemblyMatch $case[0] '7000000' '7000002' '7000001') -notmatch $case[1]){throw 'Wrong assembly match'}
}
$refRow=@{mode='faults';state='complete';stamp='2026-01-01   12:00:00';codes=@(18);count=1;original=$true}
$more=@{mode='faults';state='complete';stamp='2026-01-01   12:01:00';codes=@(7,18);count=2}
$none=@{mode='faults';state='complete';stamp='2026-01-01   12:02:00';codes=@();count=0}
$stopped=@{mode='faults';state='stopped';stamp='2026-01-01   12:03:00'}
$shadowRow=@{mode='shadow';state='complete';codes=@(18);count=1}
$period=@{attempts=@($refRow)}
$history=@{periods=@($period);limited=$false}
if ((Get-FaultReview $history).state -ne 'original'){throw 'Reference'}
$period.attempts=@($more,$refRow)
if ((Get-FaultReview $history).state -ne 'present'){throw 'Second code'}
$more.order_uncertain=$true
$unclear=Get-FaultReview $history
if($unclear.state -ne 'unknown' -or $unclear.previous){throw 'Uncertain order'}
$more.Remove('order_uncertain')
$period.attempts=@($shadowRow,$none,$more,$refRow)
if ((Get-FaultReview $history).state -ne 'absent'){throw 'Empty stored set'}
$period.attempts=@($stopped,$none,$refRow)
if ((Get-FaultReview $history).state -ne 'incomplete'){throw 'Stale fault'}
$period.attempts=@($none,$stopped,$refRow)
if ((Get-FaultReview $history).previous.state -ne 'stopped'){throw 'Skipped attempt'}
$history.periods=@(@{attempts=@()},$period)
if ((Get-FaultReview $history).state -ne 'missing'){throw 'Previous period promoted'}
$history.periods=@(@{attempts=@($more)},@{attempts=@($refRow)})
$check=Get-FaultReview $history
if ($check.state -ne 'present' -or $check.previous){throw 'Cross-period lists'}
$history.periods=@(@{attempts=@($more)})
if ((Get-FaultReview $history).state -ne 'unknown'){throw 'Missing reference'}
$script:groups.assembly=@{state='complete';fields=@(@('ZUSB-kandidat, obekräftad','7000001',''),@('Programvarunummer i UIF, obekräftat','7000002',''))}
$script:groups.ident=@{state='complete';fields=,@('BMW-grundnummer','7000000','')}
Show-Page 'Workshop' 3
$script:zbBox.Text='7000001'
Push-Button ($ui.ContentPanel.Children | Where-Object {$_ -is [Windows.Controls.Button]})
if ($script:zbResult.Text -notmatch 'stämmer överens'){throw 'Comparison button'}
$script:zbBox.Text='7000002'
if ($script:zbResult.Text){throw 'Stale assembly'}
Show-Item 0
if($script:zbBox){throw 'Uncleared field'}
$script:groups.shadow=@{state='incomplete';fields=,@('Råsvar','Sparat privat för avkodning','')}
if ((Get-ShadowNote) -notmatch 'Upprepa inte'){throw 'Saved shadow'}
if ($before -cne (Get-SessionHashes)){throw 'Session change'}
'Workshop checks passed'
Show-Page 'Overview'
Push-Button $ui.ChatToggle
$view=$window.Content
$view.Measure([Windows.Size]::new(1144,675))
$view.Arrange([Windows.Rect]::new(0,0,1144,675))
$view.UpdateLayout()
if(!$chat.open -or $ui.ChatPane.ActualWidth -lt 300){throw 'Chat pane'}
if($ui.Metrics.Columns -ne 2){throw 'Split overview'}
$ui.WorkArea.UpdateLayout()
Push-Button $ui.Point
foreach($key in 'supply','coolant','oil','intake','faults','shadow','software','assembly'){
    $target=Get-Anchor $key
    $pt=$target.TranslatePoint([Windows.Point]::new(12,12),$ui.WorkArea)
    if((Get-PointTopic $pt) -ne $key){throw "Pointing at $key returned $(Get-PointTopic $pt)"}
}
Open-Topic 'supply'
Push-Button $ui.NotesTab
$ui.Draft.Text='local note sentinel'
Push-Button $ui.Note
if(!(Test-LocalNotes) -or !$chat.marks.supply -or $ui.Draft.Text){throw 'Note'}
Push-Button $ui.HideChat
Push-Button $ui.ChatToggle
if(!$chat.marks.supply -or $ui.Pins.Children.Count -ne 2){throw 'Pin lost'}
Push-Button $ui.MaximizePane
if(!$chat.wide -or $ui.WorkArea.Visibility -ne 'Collapsed'){throw 'Wide terminal'}
Push-Button $ui.MaximizePane
Show-Page 'History'
Push-Button $chat.marks.supply.last.Children[0]
if($script:page -ne 'Overview' -or $chat.topic -ne 'supply'){throw 'Topic return'}
Reset-Thread
if($chat.marks.Count -or $ui.Thread.Children.Count -ne 1){throw 'Reset'}
Push-Button $ui.CliTab
Push-Button $ui.ClaudeTab
if($chat.tab -ne 'Claude' -or $ui.ClaudeTab.Foreground.ToString() -ne '#FFFFAB5B'){throw 'Claude selection'}
Push-Button $ui.ShellTab
Push-Button $ui.HideChat
if($term.running.Count){throw 'Offline tests started a terminal'}
$view.Measure([Windows.Size]::new(1144,675))
$view.Arrange([Windows.Rect]::new(0,0,1144,675))
$view.UpdateLayout()
if($ui.Metrics.Columns -ne 4 -or $ui.OverviewGrid.Width -ne 1080){throw 'Full overview'}
'Pointing, local notes, tabs, width and reset OK'
# Synthetic WPF data only. Do not access or modify the OS clipboard.
$pasteData=[System.Windows.DataObject]::new()
$pasteData.SetText("åäö"+[char]13+[char]10+"rad2")
if((Get-PasteItem $pasteData 'Codex').text -cne ("åäö"+[char]10+"rad2")){throw 'CRLF'}
if((Convert-PasteText ("hej"+[char]13+[char]10) Bash) -cne 'hej'){throw 'Trailing enter'}
foreach($pair in @(
    @('Bash',("a"+[char]10+"b")),
    @('Codex',([string][char]27+'[201~')),
    @('Codex',('abc'+[char]0x9b)),
    @('Codex',('abc'+[char]0x202e)),
    @('Codex',('x'*7001)),
    @('Codex',([string][char]0xd800))
)){
    $rejected=$false
    try{[void](Convert-PasteText $pair[1] $pair[0])}catch{$rejected=$true}
    if(!$rejected){throw 'Unsafe paste'}
}
$bitmap=[System.Windows.Media.Imaging.BitmapSource]::Create(2,2,96,96,[System.Windows.Media.PixelFormats]::Bgra32,$null,[byte[]]@(1,2,3,255,1,2,3,255,1,2,3,255,1,2,3,255),8)
$pasteData=[System.Windows.DataObject]::new()
$pasteData.SetImage($bitmap)
$png=(Get-PasteItem $pasteData 'Codex').image
if(!(Get-PasteItem $pasteData 'Claude').image.Length){throw 'Claude PNG'}
if((Convert-PasteText ("A"+[char]10+"B") Claude).Length -ne 3){throw 'Claude multiline'}
if([Convert]::ToHexString($png[0..7]) -ne '89504E470D0A1A0A'){throw 'PNG signature'}
$rejected=$false
try{[void](Get-PasteItem $pasteData 'Bash')}catch{$rejected=$true}
if(!$rejected){throw 'Image in Bash'}
'Text, PNG, line endings and control character guards OK'
if(Test-LocalNotes){throw 'Stale notes guard'}
$ui.Draft.Text='Unsaved'
if(!(Test-LocalNotes)){throw 'Missing draft guard'}
$ui.Draft.Clear()
$term.running.Test=@{name='Test';launcher=@{HasExited=$false}}
if((Get-StartingTerminals) -ne 'Test'){throw 'Pending console omitted'}
$term.running.Test.h=1
if(@(Get-StartingTerminals).Count){throw 'Docked console still pending'}
$term.running.Remove('Test')
$term.state.Codex=Get-TerminalExitNotice Codex 65 $false $true
Set-PanelTab Codex
if($ui.ConsoleText.Text -notmatch 'ogiltig' -or $ui.FreshCodex.Visibility -ne 'Visible'){throw 'Invalid link recovery missing'}
Set-PanelTab Claude
if($ui.FreshCodex.Visibility -ne 'Collapsed'){throw 'Wrong recovery tab'}
Set-PanelTab Codex
if($ui.ConsoleText.Text -notmatch 'ogiltig'){throw 'Lost exit reason'}
if((Get-TerminalExitNotice Codex 1 $false $false) -notmatch 'ny session'){throw 'Resume failure'}
if((Get-TerminalExitNotice Claude 69 $false $true) -notmatch 'installerat'){throw 'Claude missing'}
'Pending console, unsaved notes and Codex fallback guards OK'
Set-PanelTab Codex
$ui.TypeHere.Text='Codex draft'
if(!(Test-LocalNotes)){throw 'Terminal draft not protected'}
Set-PanelTab Claude
if($ui.TypeHere.Text -or $ui.InsertText.IsEnabled){throw 'Draft exposed to Claude'}
$ui.TypeHere.Text='Claude draft'
Set-PanelTab Bash
if($ui.TypeHere.Text){throw 'Draft exposed to Bash'}
Set-PanelTab Claude
if($ui.TypeHere.Text -ne 'Claude draft'){throw 'Claude draft lost'}
$ui.TypeHere.Clear()
Set-PanelTab Codex
if($ui.TypeHere.Text -ne 'Codex draft'){throw 'Codex draft lost'}
$ui.TypeHere.Clear()
if(Test-LocalNotes){throw 'Draft not cleared'}
'Isolated terminal drafts and close protection OK'
$window.Close()
