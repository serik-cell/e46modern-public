using namespace System.Windows
using namespace System.Windows.Controls

function Format-FuelNumber($value,[string]$format='0.00'){
    return $value.ToString($format,[Globalization.CultureInfo]::GetCultureInfo('sv-SE'))
}
function Show-FillJournal($panel){
    try{$log=Get-FillLog; $report=Measure-Fills $log.entries}
    catch{[void]$panel.Children.Add((New-Label 'Tankjournalen kunde inte verifieras.' 15 $amber));return}
    [void]$panel.Children.Add((New-Label 'Från full tank till full tank. Alla deltankningar däremellan räknas med. Kostnaden bygger på det du betalar för att fylla på.' 14 $muted))
    foreach($key in '95','98'){
        $total=$report.totals[$key]
        if($total){
            $rates=Get-FillRates $total
            Add-Row $panel "$key   ·   $($total.km) km" "$(Format-FuelNumber $rates.usage) l/100 km   ·   $(Format-FuelNumber $rates.perMil) kr/mil" $amber
        }else{Add-Row $panel "$key oktan" 'Inga hela perioder'}
    }
    $status=if(!$report.baseline){'Börja med en full tank som startpunkt.'}else{"Senaste fulla tank vid $($report.baseline.km) km. Nästa fulla tank avslutar perioden."}
    [void]$panel.Children.Add((New-Label $status 14 $white 'Normal' '0,14,0,0'))
    (Add-GarageAction $panel 'Ny tankning').Add_Click({Show-Item 4})
    if(!$log.entries.Count){return}
    [void]$panel.Children.Add((New-Label 'Perioder' 18 $white 'SemiBold' '0,18,0,4'))
    [void]$panel.Children.Add((New-Label "Oktanbyten och första hela perioden efter ett byte redovisas separat. En lucka bryter serien. Antal luckor  $($report.gaps)." 14 $muted))
    for($i=$report.periods.Count-1;$i -ge 0;$i--){
        $period=$report.periods[$i]
        $rates=Get-FillRates $period
        $name=switch($period.key){'change'{'Byte'} 'transition'{'Efter byte'} default{$period.key}}
        Add-Row $panel "$($period.end)   ·   $name   ·   $($period.km) km" "$(Format-FuelNumber $rates.usage) l/100 km   ·   $(Format-FuelNumber $rates.perMil) kr/mil"
    }
    [void]$panel.Children.Add((New-Label 'Kvitton' 18 $white 'SemiBold' '0,18,0,4'))
    (Add-GarageAction $panel 'Rätta senaste tankningen').Add_Click({
        Show-Item 4
        if($script:fillForm.last){Set-LastFill}
    })
    for($i=$log.entries.Count-1;$i -ge 0;$i--){
        $row=$log.entries[$i]
        $type=if($row.full){'Full'}else{'Del'}
        if($row.gap){$type+=' efter lucka'}
        Add-Row $panel "$($row.day)   ·   $($row.km) km   ·   $type" "$($row.grade)   ·   $(Format-FuelNumber $row.litres '0.00#') l   ·   $(Format-FuelNumber $row.price '0.00#') kr/l"
    }
}
function Set-LastFill {
    $form=$script:fillForm
    $row=$form.last
    $form.replace=$true
    $form.day.Text=$row.day
    $form.km.Text=[string]$row.km
    $form.volume.Text=Format-FuelNumber $row.litres '0.00#'
    $form.price.Text=Format-FuelNumber $row.price '0.00#'
    $form.grade.SelectedIndex=if($row.grade -eq '95'){0}else{1}
    $form.level.SelectedIndex=if($row.full){0}else{1}
    $form.gap.IsChecked=$row.gap
    $form.save.Content='Spara rättelse'
    $form.note.Text='Rätta senaste tankningen. Originalet ligger kvar i journalens ändringshistorik.'
}
function Add-FillChoice($panel,$name,$values){
    $line=[DockPanel]::new()
    $line.Margin='0,10,0,0'
    $box=[ComboBox]::new()
    $box.Width=134
    $box.Padding='8,5'
    $box.ItemsSource=$values
    [Automation.AutomationProperties]::SetName($box,$name)
    [DockPanel]::SetDock($box,'Right')
    [void]$line.Children.Add($box)
    [void]$line.Children.Add((New-Label $name 15))
    [void]$panel.Children.Add($line)
    return $box
}
function Show-FillForm($panel){
    $script:fillForm=$null
    try{$log=Get-FillLog}
    catch{[void]$panel.Children.Add((New-Label 'Tankjournalen kunde inte verifieras.' 15 $amber));return}
    $form=@{replace=$false;revision=$log.revision}
    if($log.entries.Count){$form.last=$log.entries[-1]}
    $script:fillForm=$form
    $form.note=New-Label 'Ange uppgifterna från kvittot. Mätarställning anges i km.' 14 $muted
    [void]$panel.Children.Add($form.note)
    $form.day=Add-Field $panel 'Datum (ÅÅÅÅ-MM-DD)' ([datetime]::Today.ToString('yyyy-MM-dd'))
    $form.km=Add-Field $panel 'Mätarställning (km)'
    $form.grade=Add-FillChoice $panel 'Oktantal' @('95','98')
    $form.volume=Add-Field $panel 'Tankat (liter)'
    $form.price=Add-Field $panel 'Pris (kr/l)'
    $form.level=Add-FillChoice $panel 'Tanknivå efteråt' @('Full tank','Deltankning')
    $form.gap=[CheckBox]::new()
    $form.gap.Content='Tankning saknas före detta kvitto'
    $form.gap.Foreground=$white
    $form.gap.Margin='0,16,0,0'
    [void]$panel.Children.Add($form.gap)
    $form.save=Add-GarageAction $panel 'Spara tankning'
    $form.error=New-Label '' 14 $amber 'Normal' '0,6,0,0'
    [void]$panel.Children.Add($form.error)
    $form.save.Add_Click({
        $f=$script:fillForm
        try{
            if($f.level.SelectedIndex -lt 0 -or $f.grade.SelectedIndex -lt 0){throw 'Choice'}
            $level=if($f.level.SelectedIndex -eq 0){'full'}else{'partial'}
            $entry=New-Fill $f.day.Text $f.km.Text $f.grade.SelectedItem $f.volume.Text $f.price.Text $level ([int]$f.gap.IsChecked)
            $current=Get-FillLog
            if($current.revision -ne $f.revision){throw 'Changed'}
            Test-FillOrder $current.entries $entry $f.replace
            $caption="$($entry.day)   ·   $($entry.km) km   ·   $($entry.grade)   ·   $($f.level.SelectedItem)   ·   $($f.volume.Text) l   ·   $($f.price.Text) kr/l"
            if($entry.gap){$caption+='   ·   Lucka'}
            if([MessageBox]::Show($window,$caption,$f.save.Content,'YesNo','Question','No') -ne 'Yes'){return}
            Save-Fill $entry $f.replace $f.revision
            Show-Item 3
        }catch{
            $f.error.Text=switch($_.Exception.Message){
                'Order' {'Ange högre mätarställning och samma eller senare datum.'}
                'Choice' {'Välj oktantal och tanknivå.'}
                'Changed' {'Journalen har ändrats. Öppna tankjournalen igen.'}
                default {'Kunde inte spara. Kontrollera datum, km, liter, pris och journalen.'}
            }
            $f.error.BringIntoView()
        }
    })
}
