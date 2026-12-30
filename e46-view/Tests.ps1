using namespace System.Windows
using namespace System.Windows.Controls
using namespace System.Windows.Threading

$testPages=@(@{label='Vid bilen';key='car'},@{label='Utan bil';key='logs'})
$readPlans=[ordered]@{
    check='Motorkontroll'
    faults='Lagrade fel'
    shadow='Skuggminne'
    ron='RON-faktor'
    assembly='ZUSB-kandidat'
    software='Programversion'
    snapshot='VANOS & bränsle'
    idle='Tomgång'
    oxygen='Lambdasonder'
}
$diag=@{ports=@{};port='';check='';buttons=@{};timer=[DispatcherTimer]::new();message=''}
$diag.timer.Interval=[TimeSpan]::FromMilliseconds(400)

function New-ActionButton($panel,$key,$label) {
    $b=[Button]::new()
    $b.Content=$label
    $b.Tag=$key
    [Automation.AutomationProperties]::SetAutomationId($b,"Test_$key")
    $b.Margin='0,0,8,7'
    $b.Padding='13,8'
    [void]$panel.Children.Add($b)
    return $b
}
function Invoke-OfflineAction([string]$key) {
    if($key -cnotin 'ports','baseline','battery','layout','selftest'){throw 'Unknown report'}
    Assert-ReaderFiles
    $info=[Diagnostics.ProcessStartInfo]::new($python)
    $info.WorkingDirectory=$PSScriptRoot
    $info.UseShellExecute=$false
    $info.CreateNoWindow=$true
    $info.RedirectStandardInput=$info.RedirectStandardOutput=$info.RedirectStandardError=$true
    foreach($part in '-I','-B','-S',"$PSScriptRoot\reader_actions.py",$key){$info.ArgumentList.Add($part)}
    $child=[Diagnostics.Process]::Start($info)
    try{
        $child.StandardInput.Close()
        $output=$child.StandardOutput.ReadToEndAsync()
        $errors=$child.StandardError.ReadToEndAsync()
        if(!$child.WaitForExit(10000)){$child.Kill();throw 'Offline timeout'}
        if($child.ExitCode -or $errors.Result.Length -or $output.Result.Length -gt 150000){throw 'Report failed'}
        $result=ConvertFrom-Json -AsHashtable -DateKind String -InputObject $output.Result
        if($result -isnot [Collections.IDictionary]){throw 'Report format'}
        return $result
    }finally{$child.Dispose()}
}
function Test-CheckedCable {
    return ($diag.check -cmatch '\A[0-9]{20}\z' -and $diag.check -ceq $script:groups.check.attempt -and
            $script:groups.check.state -eq 'complete' -and $diag.ports.Contains($diag.port))
}
function Test-ReadAllowed([string]$mode) {
    if($diag.process -or $script:model.state -ne 'ok' -or $mode -cnotin $readPlans.Keys -or
       $diag.port -cnotmatch '\ACOM[1-9][0-9]{0,3}\z' -or !$diag.ports.Contains($diag.port) -or
       $diag.ports[$diag.port] -cnotmatch '\A[a-f0-9]{64}\z'){return $false}
    if($mode -eq 'check'){return $true}
    if(!(Test-CheckedCable) -or !$diag.ack.IsChecked){return $false}
    if($mode -eq 'shadow' -and ($script:groups.shadow.fields | Where-Object {$_[0] -eq 'Råsvar'})){return $false}
    return $true
}
function Sync-ReadControls {
    if($diag.check -and !(Test-CheckedCable)){
        $diag.check=''
        $diag.message='Motorkontrollen har ändrats. Kontrollera loggarna innan du fortsätter.'
    }
    $diag.scan.IsEnabled=!$diag.process
    $diag.picker.IsEnabled=!$diag.process -and $diag.ports.Count -gt 0
    $diag.ack.IsEnabled=!$diag.process -and (Test-CheckedCable)
    if(!(Test-CheckedCable)){$diag.ack.IsChecked=$false}
    foreach($mode in $readPlans.Keys){
        $diag.buttons[$mode].IsEnabled=Test-ReadAllowed $mode
    }
    $diag.buttons.check.Background=if($diag.buttons.check.IsEnabled){$window.Resources['Orange']}else{$window.Resources['Switch']}
    $diag.buttons.check.Foreground=if($diag.buttons.check.IsEnabled){'#13161A'}else{$white}
    $diag.notice.Text=$diag.message
    if((Test-CheckedCable) -and !$diag.process){
        $supply=Get-Value 'check' 'DME-spänning'
        $coolant=Get-Value 'check' 'Kylvätska'
        $diag.notice.Text+="   /   Motorkontroll   $supply V   ·   $coolant °C"
    }
}
function Set-PortChoices {
    $diag.picker.ContextMenu.Items.Clear()
    foreach($key in $diag.ports.Keys){
        $option=[MenuItem]::new()
        $option.Header=$key
        $option.Add_Click({
            $diag.port=$this.Header
            $diag.picker.Content="$($diag.port)   ▾"
            $diag.check=''
            $diag.result.Visibility='Collapsed'
            $diag.message="$($diag.port) vald. Starta med tändningen av. Bekräfta själv i läsarfönstret."
            Sync-ReadControls
        })
        [void]$diag.picker.ContextMenu.Items.Add($option)
    }
}
function Find-ReaderCable {
    if($diag.process){return}
    $diag.check=$diag.port=''
    $diag.ports=@{}
    $diag.result.Visibility='Collapsed'
    $diag.picker.Content='Välj port   ▾'
    $diag.picker.ContextMenu.Items.Clear()
    try{
        $ports=Invoke-OfflineAction 'ports'
        foreach($key in $ports.Keys){
            if($key -cnotmatch '\ACOM[1-9][0-9]{0,3}\z' -or $ports[$key] -cnotmatch '\A[a-f0-9]{64}\z'){throw 'Invalid port'}
        }
        $diag.ports=$ports
        Set-PortChoices
        $diag.message=if($ports.Count){'Välj rätt COM-port i listan. Ingen port har öppnats.'}else{'Ingen godkänd FTDI-kabel hittades. Kontrollera USB och drivrutin.'}
    }catch{$diag.message='Kabelkontrollen misslyckades. Kontrollera e46-status och pyserial.'}
    Sync-ReadControls
}
function New-OperatorStart([string]$mode) {
    if(!(Test-ReadAllowed $mode)){throw 'Not ready'}
    $check=if($mode -eq 'check'){'initial'}else{$diag.check}
    $info=[Diagnostics.ProcessStartInfo]::new($python)
    $info.WorkingDirectory=$PSScriptRoot
    $info.UseShellExecute=$true
    foreach($part in '-I','-B','-S',"$PSScriptRoot\reader_actions.py",'operator',$mode,$diag.port,$diag.ports[$diag.port],$check){
        $info.ArgumentList.Add($part)
    }
    return $info
}
function Start-OperatorRead([string]$mode) {
    if(!$window.IsVisible -or $script:page -ne 'Tests' -or $script:selection -ne 0 -or !(Test-ReadAllowed $mode)){return}
    try{
        Assert-ReaderFiles
        $info=New-OperatorStart $mode
        $diag.mode=$mode
        $diag.started=[datetime]::UtcNow.ToString('yyyyMMddHHmmssffffff',[Globalization.CultureInfo]::InvariantCulture)
        $diag.process=[Diagnostics.Process]::Start($info)
        $diag.result.Visibility='Collapsed'
        $diag.timer.Start()
        $ui.NavBar.IsEnabled=$ui.Reload.IsEnabled=$ui.Choices.IsEnabled=$false
        $diag.message="Läsarfönstret är öppet för $($readPlans[$mode]) på $($diag.port). Följ instruktionerna där."
    }catch{
        $diag.check=''
        $diag.message='Läsaren kunde inte starta. Kontrollera e46-status.'
    }
    Sync-ReadControls
}
function Complete-OperatorRead {
    if(!$diag.process -or !$diag.process.HasExited){return}
    $diag.timer.Stop()
    $exitCode=$diag.process.ExitCode
    $diag.process.Dispose()
    $diag.process=$null
    $ui.NavBar.IsEnabled=$ui.Reload.IsEnabled=$ui.Choices.IsEnabled=$true
    Update-View
    $mode=$diag.mode
    $g=$script:groups[$mode]
    if($exitCode -eq 0 -and $g.state -eq 'complete' -and $g.attempt -cmatch '\A[0-9]{20}\z' -and
       [string]::CompareOrdinal($g.attempt,$diag.started) -ge 0){
        if($mode -eq 'check'){$diag.check=$g.attempt}
        $diag.message="Sparat   ·   $($readPlans[$mode])   ·   $($g.stamp) UTC"
        $diag.result.Visibility='Visible'
    }else{
        $diag.check=''
        $diag.message='Avbrutet eller ofullständigt. Stäng av tändningen och granska loggarna innan du fortsätter.'
        if($mode -eq 'shadow' -and $g.state -eq 'incomplete' -and [string]::CompareOrdinal($g.attempt,$diag.started) -ge 0){
            $diag.message=Get-ShadowNote
        }
    }
    Sync-ReadControls
}
$diag.timer.Add_Tick({Complete-OperatorRead})
$window.Add_Closing({
    if($diag.process){
        $_.Cancel=$true
        [void][MessageBox]::Show($window,'Avsluta läsningen i det separata läsarfönstret innan du stänger appen.','MS43','OK','Information')
    }
})

function Show-OfflineTests($panel) {
    Add-VisitText $panel 'Analysera sparade svar lokalt. Ingen kabel behövs och ingen ny avläsning sparas.'
    $row=[WrapPanel]::new()
    $row.Margin='0,16,0,3'
    [void]$panel.Children.Add($row)
    $reports=[ordered]@{baseline='Hela rapporten';battery='Batterispänning';layout='Skuggformat';followup='Följ upp kod 18';zusb='Jämför ZUSB';selftest='Självtest av läsaren'}
    foreach($key in $reports.Keys){
        $b=New-ActionButton $row $key $reports[$key]
        $b.Add_Click({
            switch($this.Tag){
                'followup' {Show-Page 'Workshop' 1;return}
                'zusb' {Show-Page 'Workshop' 3;return}
            }
            $diag.reportBox.Text=''
            try{
                $report=Invoke-OfflineAction $this.Tag
                if($report.status -notin 0,1 -or !$report.lines.Count){throw 'Report'}
                $diag.reportTitle.Text=if($report.status){"$($this.Content)   ·   Ofullständigt underlag"}else{"$($this.Content)   ·   Sparat resultat"}
                $diag.reportBox.Text=($report.lines -join [Environment]::NewLine)
            }catch{$diag.reportTitle.Text='Rapporten kunde inte verifieras. Kontrollera e46-status.'}
        })
    }
    $diag.reportTitle=New-Label 'Välj en kontroll ovan' 16 $amber 'SemiBold' '0,14,0,8'
    $diag.reportBox=New-Label 'Jämför ZUSB kräver ett oberoende nummer från en DME-rapport. Skuggformat kontrollerar endast sparade svar.' 14 $muted
    [void]$panel.Children.Add($diag.reportTitle)
    [void]$panel.Children.Add($diag.reportBox)
}
function Show-Tests($panel,$item) {
    [void]$panel.Children.Add((New-Label 'TESTER    /    SIEMENS MS43' 13 $amber 'SemiBold'))
    [void]$panel.Children.Add((New-Label $item.label 26 $white 'SemiBold' '0,2,0,2'))
    if($item.key -eq 'logs'){Show-OfflineTests $panel;return}

    [void]$panel.Children.Add((New-Label '1    Välj kabel och gör motorkontrollen' 17 $white 'SemiBold' '0,10,0,9'))
    $row=[WrapPanel]::new()
    [void]$panel.Children.Add($row)
    $diag.scan=New-ActionButton $row 'ports' 'Sök USB-kabel'
    $diag.scan.Add_Click({Find-ReaderCable})
    $diag.picker=New-ActionButton $row 'port' 'Välj port   ▾'
    $diag.picker.ToolTip='Välj aktuell FTDI-port'
    $diag.picker.ContextMenu=[ContextMenu]::new()
    $diag.picker.Add_Click({
        $this.ContextMenu.PlacementTarget=$this
        $this.ContextMenu.Placement='Bottom'
        $this.ContextMenu.IsOpen=$true
    })
    Set-PortChoices
    if($diag.port){$diag.picker.Content="$($diag.port)   ▾"}
    $diag.buttons=@{}
    $diag.buttons.check=New-ActionButton $row 'check' $readPlans.check
    $diag.notice=New-Label '' 14 $amber 'SemiBold' '0,1,0,4'
    [void]$panel.Children.Add($diag.notice)
    if($script:model.state -ne 'ok'){$diag.message='Sparad identifiering saknas eller kan inte verifieras. Följ e46-guide.'}
    elseif(!$diag.message -or $diag.message.StartsWith('Sparad identifiering')){$diag.message='Sök USB-kabel listar endast FTDI-portar. Ingen port öppnas.'}
    $diag.ack=[CheckBox]::new()
    $diag.ack.Foreground=$white
    $diag.ack.Content=New-Label 'Jag har jämfört spänningen med mätare och kontrollerat temperaturer, 0 km/h och 0 varv/min.' 14 $white
    $diag.ack.Margin='0,8,0,3'
    $diag.ack.Add_Click({Sync-ReadControls})
    [void]$panel.Children.Add($diag.ack)
    [void]$panel.Children.Add((New-Label '2    Välj en avläsning' 17 $white 'SemiBold' '0,12,0,9'))
    $buttons=[WrapPanel]::new()
    [void]$panel.Children.Add($buttons)
    foreach($key in $readPlans.Keys){
        if($key -ne 'check'){$diag.buttons[$key]=New-ActionButton $buttons $key $readPlans[$key]}
        $diag.buttons[$key].Add_Click({Start-OperatorRead $this.Tag})
    }
    $diag.result=New-ActionButton $panel 'result' 'Visa senaste resultatet   →'
    $diag.result.HorizontalAlignment='Left'
    $diag.result.Foreground=$amber
    $diag.result.Visibility='Collapsed'
    $diag.result.Add_Click({
        $index=[array]::IndexOf(@($script:model.groups.mode),$diag.mode)
        if($index -ge 0){Show-Page 'Readings' $index}
    })
    Add-VisitText $panel 'Parkerad bil, motor av, friläge och handbroms. Verifiera bryggan 7–8 med multimeter när kabeln är helt urkopplad. Använd nätström till datorn och batteristöd vid längre arbete. Stäng övriga diagnosprogram.'
    Add-VisitText $panel 'Slå på tändning II först vid läsarens fråga. Skriv bekräftelsen där. Stäng av efter varje prov. Stanna vid fel. En ZUSB-kandidat kräver oberoende bekräftelse.'
    Sync-ReadControls
}
