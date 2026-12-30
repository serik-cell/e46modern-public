using namespace System.Windows
using namespace System.Windows.Controls
using namespace System.Windows.Media

function Assert-Reading($value,[double]$low,[double]$high) {
    if (($value -isnot [long] -and $value -isnot [double] -and $value -isnot [int]) -or
        ![double]::IsFinite($value) -or $value -lt $low -or $value -gt $high) {throw 'Invalid reading'}
}
function Assert-Pair($pair,$low,$high) {
    if($pair -isnot [array] -or $pair.Count -ne 2){throw 'Pair required'}
    foreach($n in $pair){Assert-Reading $n $low $high}
}
function Assert-EngineData($r) {
    if($r.ContainsKey('volts')){Assert-Reading $r.volts 0 25.9}
    if($r.ContainsKey('temperatures')){
        $t=$r.temperatures
        if (!$r.ContainsKey('volts') -or $t -isnot [array] -or $t.Count -ne 3){throw 'Engine triplet'}
        Assert-Reading $t[0] -48 143.25
        Assert-Reading $t[1] -48 155
        Assert-Reading $t[2] -48 143.25
    }
    if ($r.mode -ne 'snapshot' -or $r.state -ne 'complete'){
        if ($r.ContainsKey('snapshot')){throw 'Unexpected snapshot'}
        return
    }
    $s=$r.snapshot
    if ($s.rpm -isnot [long] -and $s.rpm -isnot [int]){throw 'RPM required'}
    Assert-Reading $s.coolant -48 143.25
    Assert-Pair $s.additive -131.072 131.068
    Assert-Pair $s.multiplicative -50 50.01
    if ($s.rpm -eq 0){
        foreach ($key in 'intake','exhaust','integrators'){
            if ($s.ContainsKey($key)){throw 'Stopped engine'}
        }
    } else {
        Assert-Reading $s.rpm 500 1200
        Assert-Pair $s.intake 60 155.625
        Assert-Pair $s.exhaust -155.625 -60
        Assert-Pair $s.integrators -50 50
        if ($r.ContainsKey('volts')){throw 'Engine running'}
    }
}
function Format-Delta([double]$value,$places) {
    $rounded=[Math]::Round($value,$places,[MidpointRounding]::AwayFromZero)
    if ($rounded -eq 0){return Format-Number 0 $places}
    $prefix=if ($rounded -gt 0){'+'}else{''}
    return $prefix+(Format-Number $rounded $places)
}
function Add-EnginePair($panel,$name,$values,$places,$unit,$diffUnit,$reverse=$false) {
    $first=Format-Number $values[0] $places
    $second=Format-Number $values[1] $places
    $diff=$values[1]-$values[0]
    if ($reverse){$diff= -$diff}
    $delta=Format-Delta $diff $places
    Add-HistoryLine $panel $name "$first   /   $second $unit" "$delta $diffUnit" $amber
}
function Add-EngineSample($panel,$row,$topic) {
    $s=$row.snapshot
    $state=if ($s.rpm){"$($s.rpm) varv/min"}else{'Motor av'}
    $temp=Format-Number $s.coolant
    [void]$panel.Children.Add((New-Label "$($row.stamp)     ·     $state     ·     Kylvätska $temp °C" 14 $white 'SemiBold' '0,17,0,0'))
    if ($topic -eq 'fuel'){
        Add-HistoryLine $panel 'Anpassning' 'Bank 1   /   Bank 2' 'Bank 2 − bank 1' $muted
        Add-EnginePair $panel 'Additiv' $s.additive 3 'ms' 'ms'
        Add-EnginePair $panel 'Multiplikativ' $s.multiplicative 2 '%' 'procentenheter'
        if ($s.rpm){
            Add-EnginePair $panel 'Lambdaintegrator' $s.integrators 2 '%' 'procentenheter'
        }else{
            [void]$panel.Children.Add((New-Label 'Statiska värden. Lambdaintegratorerna utelämnas vid noll varv.' 14 $muted 'Normal' '0,9,0,0'))
        }
    } elseif ($s.rpm){
        Add-HistoryLine $panel 'Kamaxel' 'Faktiskt   /   Börvärde' 'Faktiskt − börvärde' $muted
        Add-EnginePair $panel 'Insug' $s.intake 3 '°' '°' $true
        Add-EnginePair $panel 'Avgas' $s.exhaust 3 '°' '°' $true
    } else {
        [void]$panel.Children.Add((New-Label 'Motorn stod still vid kontrollen. Ingen jämförelse av kamvinklar.' 14 $muted 'Normal' '0,9,0,0'))
    }
}
function Add-TemperaturePlot($panel,$attempts) {
    $samples=@($attempts|Where-Object {$_.ContainsKey('temperatures')})
    if ($samples.Count -lt 2){return}
    $series=@('Kylvätska','Olja','Insugsluft')
    $colors=@('#FFAB5B','#59D9C1','#8CBFFF')
    $extremes=$samples|ForEach-Object {$_.temperatures}|Measure-Object -Minimum -Maximum
    $low=5*[Math]::Floor(($extremes.Minimum-1)/5)
    $high=5*[Math]::Ceiling(($extremes.Maximum+1)/5)
    $canvas=[Canvas]::new()
    $canvas.Width=650
    $canvas.Height=176
    foreach($tick in 0..2) {
        $legend=New-Label $series[$tick] 14 $colors[$tick] 'SemiBold'
        [Canvas]::SetTop($legend,3)
        [Canvas]::SetLeft($legend,85+180*$tick)
        [void]$canvas.Children.Add($legend)
        $y=40+48*$tick
        $line=[Shapes.Line]::new()
        $line.X1=63; $line.X2=630
        $line.Y1=$line.Y2=$y
        $line.Stroke='#39434D'
        [void]$canvas.Children.Add($line)
        $label=New-Label ((Format-Number ($high-($high-$low)*$tick/2) 1)+' °C') 13 $muted
        [Canvas]::SetTop($label,$y-10)
        [void]$canvas.Children.Add($label)
    }
    for($i=0;$i -lt $attempts.Count;$i++){
        $r=$attempts[$attempts.Count-1-$i]
        if (!$r.ContainsKey('temperatures')){continue}
        $x=72+542*$i/($attempts.Count-1)
        foreach($k in 0..2){
            $value=$r.temperatures[$k]
            $y=40+96*($high-$value)/($high-$low)
            $point=[Shapes.Ellipse]::new()
            $point.Width=$point.Height=10
            $point.Stroke=$colors[$k]
            $point.StrokeThickness=2
            $point.Fill=if($r.state -eq 'complete'){$colors[$k]}else{'#191D22'}
            $point.ToolTip=$r.stamp+' UTC   /   '+$series[$k]+'   '+(Format-Number $value)+' °C'
            [Canvas]::SetTop($point,$y-5)
            [Canvas]::SetLeft($point,$x-5)
            [void]$canvas.Children.Add($point)
        }
    }
    $axis=New-Label 'Äldst      →      Försök i ordning, ojämna tidsintervall      →      Nyast' 13 $muted
    [Canvas]::SetTop($axis,151)
    [Canvas]::SetLeft($axis,140)
    [void]$canvas.Children.Add($axis)
    $view=[Viewbox]::new()
    $view.MaxHeight=184
    $view.Child=$canvas
    $view.Margin='0,10,0,0'
    [void]$panel.Children.Add($view)
}
