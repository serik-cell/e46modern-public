using namespace System.Windows
using namespace System.Windows.Controls
$garagePath=Join-Path $base 'garage'
$garagePages=@(
    @{label='Servicehistorik';key='journal'},
    @{label='Registrera service';key='record'},
    @{label='95 eller 98';key='fuelCost'},
    @{label='Tankjournal';key='journalFuel'},
    @{label='Ny tankning';key='newFuel'}
)
$serviceNames=[ordered]@{
    oil='Motorolja bytt'
    filter='Oljefilter bytt'
    bushes='Bussningar bytta'
    seals='O-ringar bytta'
    arm='Bärarm bytt'
    plugs='Tändstift bytta'
    battery='Batteri bytt'
    exhaust='Kamaxelgivare på avgassidan bytt'
}
function Test-GarageFolder {
    foreach ($path in $base,$garagePath) {
        if ([IO.Directory]::Exists($path) -and ([IO.File]::GetAttributes($path) -band [IO.FileAttributes]::ReparsePoint)){throw 'Invalid service folder'}
    }
}
function Get-GarageEntries {
    Test-GarageFolder
    if (![IO.Directory]::Exists($garagePath)){return}
    foreach ($file in (Get-ChildItem -LiteralPath $garagePath -File -Filter '*.json' -Force)) {
        if($file.Name -ceq 'workshop.json'){continue}
        if($file.Name -cnotmatch '^[0-9]{8}-[a-z]+\.json$' -or
           $file.Length -gt 2048 -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Invalid entry'}
        $entry=ConvertFrom-Json -AsHashtable -DateKind String -InputObject ([IO.File]::ReadAllText($file.FullName))
        if($entry.kind -isnot [string] -or !$serviceNames.Contains($entry.kind) -or $entry.day -isnot [string]){throw 'Invalid action'}
        $date=[datetime]::ParseExact($entry.day,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
        if($date -lt [datetime]::new(1998,1,1) -or $date -gt [datetime]::Today -or
            $file.Name -cne ($date.ToString('yyyyMMdd')+'-'+$entry.kind+'.json')) {throw 'Invalid day'}
        if($null -ne $entry.km -and ($entry.km -isnot [long] -or ($entry.km -lt 0 -or $entry.km -gt 9999999))){throw 'Invalid distance'}
        [pscustomobject]@{kind=$entry.kind;day=$entry.day;km=$entry.km}
    }
}
function Save-Service([string]$kind,[string]$day,[string]$mileage) {
    if (!$serviceNames.Contains($kind)){throw 'Action'}
    $date=[datetime]::ParseExact($day,'yyyy-MM-dd',[Globalization.CultureInfo]::InvariantCulture)
    if ($date -lt [datetime]::new(1998,1,1) -or $date -gt [datetime]::Today){throw 'Date'}
    if ($mileage -cnotmatch '^[0-9]{0,7}$'){throw 'Mileage'}
    $km=if ($mileage.Length){[int]$mileage}else{$null}
    Test-GarageFolder
    [void][IO.Directory]::CreateDirectory($garagePath)
    $name=$date.ToString('yyyyMMdd')+'-'+$kind+'.json'
    $file=Join-Path $garagePath $name
    if ([IO.File]::Exists($file)){throw 'Duplicate'}
    $temp=Join-Path $garagePath ([IO.Path]::GetRandomFileName())
    $json=ConvertTo-Json -Compress -InputObject @{kind=$kind;day=$day;km=$km}
    $f=[IO.File]::Open($temp,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try{
        try{$f.Write([Text.Encoding]::UTF8.GetBytes($json)); $f.Flush($true)} finally {$f.Dispose()}
        [IO.File]::Move($temp,$file)
    }finally{if([IO.File]::Exists($temp)){[IO.File]::Delete($temp)}}
}
function Add-Field($panel,$name,$text='') {
    $container=[Grid]::new()
    $container.Margin='0,10,0,0'
    $control=[TextBox]::new()
    $control.FontSize=16
    $control.Padding='8,5'
    $control.MaxLength=12
    $control.Width=134
    $control.Text=$text
    $control.HorizontalAlignment='Right'
    $control.Background='#252D37'
    $control.Foreground=$white
    $control.CaretBrush=$white
    $control.BorderBrush='#576272'
    [Automation.AutomationProperties]::SetName($control,$name)
    $caption=New-Label $name 15 $white 'Normal' '0,0,145,0'
    $caption.VerticalAlignment='Center'
    [void]$container.Children.Add($caption)
    [void]$container.Children.Add($control)
    [void]$panel.Children.Add($container)
    return $control
}
function Add-GarageAction($panel,$text) {
    $button=[Button]::new()
    $button.Content=$text
    $button.Foreground='#101317'
    $button.Background=$window.Resources['Orange']
    $button.Margin='0,18,0,0'
    $button.HorizontalAlignment='Left'
    [void]$panel.Children.Add($button)
    return $button
}
function Get-FuelCost($price95,$price98,$usage98,$usage95) {
    $values=@($price95,$price98,$usage98)
    if($usage95.Length){$values+=$usage95}
    $numbers=foreach ($inputText in $values) {
        if ($inputText -cnotmatch '^[0-9]{1,3}([.,][0-9]{1,3})?$'){throw 'Number'}
        $n=[decimal]::Parse($inputText.Replace(',','.'),[Globalization.CultureInfo]::InvariantCulture)
        if ($n -le 0){throw 'Positive'}
        $n
    }
    $p95,$p98,$u98,$u95=$numbers
    $result=@{limit=$p98*$u98/$p95;cost98=$p98*$u98}
    if($null -ne $u95){$result.cost95=$p95*$u95}
    return $result
}
function Show-Garage($panel,$item){
    [void]$panel.Children.Add((New-Label 'Garage    /    Egna uppgifter' 14 $amber 'SemiBold'))
    [void]$panel.Children.Add((New-Label $item.label 26 $white 'SemiBold' '0,3,0,8'))
    switch ($item.key){
        'journalFuel' {Show-FillJournal $panel}
        'newFuel' {Show-FillForm $panel}
        'journal' {
            try{$entries=@(Get-GarageEntries | Sort-Object day -Descending)}
            catch{[void]$panel.Children.Add((New-Label 'Serviceloggen kunde inte verifieras.' 15 $amber));return}
            [void]$panel.Children.Add((New-Label 'Manuella uppgifter. De påverkar varken diagnosloggar eller CSV-rapporter.' 14 $muted))
            if (!$entries.Count){[void]$panel.Children.Add((New-Label 'Ingen service registrerad.' 15 $white 'Normal' '0,16,0,0'))}
            foreach ($entry in $entries){
                $km=if ($null -eq $entry.km){'Mätarställning saknas'}else{"$($entry.km) km"}
                Add-HistoryLine $panel $entry.day $serviceNames[$entry.kind] $km $white
            }
        }
        'record' {
            [void]$panel.Children.Add((New-Label 'Välj ett utfört arbete. En post per åtgärd och datum sparas lokalt.' 14 $muted))
            $script:action=[ComboBox]::new()
            $action.Margin='0,13,0,4'
            $action.Padding='8,6'
            [Automation.AutomationProperties]::SetName($action,'Utförd åtgärd')
            foreach ($label in $serviceNames.Values){[void]$action.Items.Add($label)}
            [void]$panel.Children.Add($action)
            $script:dayBox=Add-Field $panel 'Servicedatum (ÅÅÅÅ-MM-DD)' ([datetime]::Today.ToString('yyyy-MM-dd'))
            $script:kmBox=Add-Field $panel 'Mätarställning i km, valfritt'
            $save=Add-GarageAction $panel 'Spara service'
            $script:feedback=New-Label 'Inget sparas förrän du bekräftar.' 14 $muted 'Normal' '0,12,0,0'
            [void]$panel.Children.Add($feedback)
            $save.Add_Click({
                if($action.SelectedIndex -lt 0){$feedback.Text='Välj en åtgärd i listan.';return}
                $key=@($serviceNames.Keys)[$action.SelectedIndex]
                $details=$serviceNames[$key]+'   /   '+$dayBox.Text
                if($kmBox.Text.Length){$details+='   /   '+$kmBox.Text+' km'}
                if([MessageBox]::Show($window,$details,'Spara service?', 'YesNo','Question','No') -ne 'Yes'){return}
                try {
                    Save-Service $key $dayBox.Text $kmBox.Text
                    Show-Item 0
                }catch{
                    $feedback.Foreground=$amber
                    $feedback.Text=if($_.Exception.Message -eq 'Duplicate'){'Åtgärden finns redan för det datumet.'}else{'Kunde inte spara. Kontrollera datum, mätarställning och lokal mapp.'}
                }
            })
        }
        'fuelCost' {
            [void]$panel.Children.Add((New-Label 'Ange literpriser och förbrukning på 98 för att se brytpunkten. Lägg till ett värde för 95 för en jämförelse. Inget sparas.' 14 $muted))
            $script:prices=@(
                Add-Field $panel 'Pris för 95 (kr/l)'
                Add-Field $panel 'Pris för 98 (kr/l)'
                Add-Field $panel 'Förbrukning med 98 (l/100 km)'
                Add-Field $panel 'Förbrukning med 95 (l/100 km), valfritt'
            )
            $preference=Join-Path $garagePath 'reference98.txt'
            if([IO.File]::Exists($preference)){
                try {
                    Test-GarageFolder
                    $file=Get-Item -LiteralPath $preference
                    if($file.Length -le 12 -and !($file.Attributes -band [IO.FileAttributes]::ReparsePoint)){
                        $ref=[IO.File]::ReadAllText($preference).Trim()
                        if($ref -cmatch '^[0-9]{1,3}([.,][0-9]{1,3})?$'){$prices[2].Text=$ref}
                    }
                } catch { $prices[2].Text='' }
            }
            $calculate=Add-GarageAction $panel 'Jämför kostnad'
            $script:costText=New-Label '' 15 $white 'SemiBold' '0,15,0,0'
            [void]$panel.Children.Add($costText)
            foreach($inputBox in $prices){$inputBox.Add_TextChanged({$costText.Text=''})}
            $calculate.Add_Click({
                try{
                    $numbers=@($prices[0].Text,$prices[1].Text,$prices[2].Text,$prices[3].Text)
                    $cost=Get-FuelCost @numbers
                    $text='Samma kostnad vid cirka '+(Format-Number $cost.limit)+' l/100 km med 95.'
                    if ($cost.ContainsKey('cost95')) {
                        $text+=[Environment]::NewLine+'95   '+(Format-Number $cost.cost95)+' kr/100 km     ·     98   '+(Format-Number $cost.cost98)+' kr/100 km'
                        $delta=$cost.cost98-$cost.cost95
                        $text+=[Environment]::NewLine
                        if([Math]::Abs($delta) -lt 0.005){$text+='Samma kostnad avrundat till ören per 100 km.'}
                        else{
                            $grade=if ($delta -gt 0){'95'}else{'98'}
                            $text+=$grade+' är billigare med '+(Format-Number ([Math]::Abs($delta)))+' kr/100 km i detta exempel.'
                        }
                    }
                    $costText.Text=$text
                }catch{$costText.Text='Kontrollera att värdena är positiva tal. Du kan lämna sista fältet tomt.'}
                $ui.DetailScroll.ScrollToEnd()
            })
        }
    }
}
