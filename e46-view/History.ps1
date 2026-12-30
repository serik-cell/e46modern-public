using namespace System.Windows
using namespace System.Windows.Controls
using namespace System.Windows.Media

$categories=@(
    @{label='DME-spänning';key='volts';note='Motor av. Fylld punkt visar en slutförd avläsning. Ring visar ett giltigt spänningsprov från ett ofullständigt försök. Laddningsgrad och startreserv är okända.'},
    @{label='Lagrade fel';key='faults';note='Kod 18 gäller avgaskamaxelgivaren. En lagrad kod säger inte om felet är aktivt. Raderingar syns inte säkert i loggen.'},
    @{label='Motortemperaturer';key='temperatures';note='Motor av. Varje punkt kommer från en sparad motorkontroll, även i andra läslägen. Ringar markerar delprov. Temperaturen anges i °C.'},
    @{label='Bränsleadaptioner';key='fuel';note='Skillnaden mellan bankerna gäller ett och samma lästillfälle. Lambdaintegratorerna läses vid den inledande motorkontrollen. Anpassningarna läses därefter.'},
    @{label='VANOS';key='cams';note='Kamaxelvinklar i vevaxelgrader. Enstaka värden visar inte hur snabbt regleringen svarar.'},
    @{label='RON-faktor';key='ron';note='Preliminärt anpassningsvärde utan enhet. Det visar inte vilket oktantal som finns i tanken.'},
    @{label='Alla försök';key='all';note='Senaste försöket visas först inom varje period. Ett avbrutet försök kan ha stoppats innan någon förfrågan skickades.'}
)
function Assert-History($history) {
    if ($history.limited -isnot [bool] -or $history.periods -isnot [array] -or $history.periods.Count -gt 3){throw 'History data'}
    $pattern='^\d{4}-\d\d-\d\d   \d\d:\d\d:\d\d$'
    foreach($period in $history.periods){
        if($period.start -notmatch $pattern -or $period.attempts -isnot [array] -or $period.attempts.Count -gt 40){throw 'History period'}
        foreach($row in $period.attempts){
            if($row.stamp -notmatch $pattern -or $row.state -notin 'complete','incomplete','stopped','unfinished' -or
                $row.mode -notin 'check','faults','shadow','software','assembly','ron','snapshot','oxygen','idle'){throw 'History row'}
            if($row.state -eq 'unfinished' -and $row.Keys.Count -ne 3){throw 'Unfinished data'}
            if($row.ContainsKey('order_uncertain') -and $row.order_uncertain -isnot [bool]){throw 'History order'}
            Assert-EngineData $row
            if($row.state -ne 'complete'){continue}
            switch($row.mode){
                'faults' {
                    if ($row['count'] -isnot [long] -or ($row['count'] -gt 0 -and !$row.codes.Count) -or $row.codes -isnot [array] -or $row.codes.Count -gt 25 -or $row['count'] -lt $row.codes.Count -or $row['count'] -gt 25){throw 'Fault count'}
                    foreach ($code in $row.codes) {if ($code -isnot [long] -or $code -lt 1 -or $code -gt 255) {throw 'Code'}}
                }
                'ron' {Assert-Reading $row.ron 0 1.000064}
            }
        }
    }
}
function Format-Number($value,$places=2) {
    return ([double]$value).ToString("F$places",[Globalization.CultureInfo]::GetCultureInfo('sv-SE'))
}
function Add-SupplyPlot($panel,$attempts) {
    $values=@($attempts|Where-Object {$_.ContainsKey('volts')}|ForEach-Object {$_.volts})
    if ($values.Count -lt 2){return}
    $extremes=$values | Measure-Object -Minimum -Maximum
    $low=[Math]::Floor($extremes.Minimum - 0.1)
    $high=[Math]::Ceiling($extremes.Maximum + 0.1)
    $canvas=[Canvas]::new()
    $canvas.Width=650
    $canvas.Height=115
    foreach($tick in 0,1,2){
        $y=12+32*$tick
        $line=[Shapes.Line]::new()
        $line.X1=58; $line.X2=630
        $line.Y1=$line.Y2=$y
        $line.Stroke='#39434D'
        [void]$canvas.Children.Add($line)
        $label=New-Label ((Format-Number ($high-($high-$low)*$tick/2) 1)+' V') 13 $muted
        [Canvas]::SetTop($label,$y-10)
        [void]$canvas.Children.Add($label)
    }
    for($i=0;$i -lt $attempts.Count;$i++){
        $r=$attempts[$attempts.Count-1-$i]
        $x=65+550*$i/($attempts.Count-1)
        if (!$r.ContainsKey('volts')){continue}
        $y=12+64*($high-$r.volts)/($high-$low)
        $point=[Shapes.Ellipse]::new()
        $point.Width=$point.Height=10
        $point.Stroke=$amber
        $point.StrokeThickness=2
        $point.Fill=if($r.state -eq 'complete'){$amber}else{'#191D22'}
        $point.ToolTip=$r.stamp+' UTC   /   '+(Format-Number $r.volts)+' V'
        [Canvas]::SetTop($point,$y-5)
        [Canvas]::SetLeft($point,$x-5)
        [void]$canvas.Children.Add($point)
    }
    $axis=New-Label 'Äldst      →      Försök i ordning, ojämna tidsintervall      →      Nyast' 13 $muted
    [Canvas]::SetTop($axis,90)
    [Canvas]::SetLeft($axis,140)
    [void]$canvas.Children.Add($axis)
    $view=[Viewbox]::new()
    $view.MaxHeight=128
    $view.Child=$canvas
    $view.Margin='0,10,0,0'
    [void]$panel.Children.Add($view)
}
function Add-HistoryLine($panel,$a,$b,$c,$tone) {
    $grid=[Grid]::new()
    foreach ($width in '1.2*','1.2*','1.6*'){
        $col=[ColumnDefinition]::new()
        $col.Width=$width
        $grid.ColumnDefinitions.Add($col)
    }
    $grid.Margin='0,9,0,0'
    $cells=@((New-Label $a 13 $muted),(New-Label $b 14 $white),(New-Label $c 14 $tone 'SemiBold'))
    $cells[2].TextAlignment='Right'
    for($i=0;$i -lt 3;$i++) {
        [Grid]::SetColumn($cells[$i],$i)
        [void]$grid.Children.Add($cells[$i])
    }
    [void]$panel.Children.Add($grid)
}
function Show-History($panel,$item) {
    $history=$script:model.history
    [void]$panel.Children.Add((New-Label 'Historik    /    UTC' 14 $amber 'SemiBold'))
    [void]$panel.Children.Add((New-Label $item.label 26 $white 'SemiBold' '0,3,0,6'))
    [void]$panel.Children.Add((New-Label $item.note 14 $muted))
    if ($history.periods.Count -gt 1) {
        [void]$panel.Children.Add((New-Label 'Varje period börjar med en identifiering. Samma styrdonstyp garanterar inte att det är samma bil.' 14 $amber 'Normal' '0,8,0,0'))
    }
    if ($history.limited){
        [void]$panel.Children.Add((New-Label 'Begränsad historik. Äldre eller osäkra perioder har utelämnats.' 14 $amber 'Normal' '0,8,0,0'))
    }
    $index=0
    foreach ($period in $history.periods) {
        $title=if($index++ -eq 0){'Senaste identifiering'}else{'Tidigare identifiering'}
        [void]$panel.Children.Add((New-Label "$title    /    $($period.start)" 15 $amber 'SemiBold' '0,19,0,3'))
        if($period.attempts.state -contains 'unfinished'){
            [void]$panel.Children.Add((New-Label 'Ett försök saknar sluttid och kan fortfarande pågå. Historiken visar starttider. Inga mätvärden hämtas från det försöket.' 14 $amber 'Normal' '0,8,0,0'))
        }
        $topic=if($item.key -in 'fuel','cams'){'snapshot'}else{$item.key}
        $attempts=@($period.attempts | Where-Object {$topic -in 'all','volts','temperatures' -or $_.mode -eq $topic})
        if (!$attempts.Count){
            $empty=if ($topic -eq 'snapshot'){'Ingen sparad VANOS- och bränsleavläsning i perioden. Värden hämtas från läsläget snapshot.'}else{'Ingen sådan avläsning i perioden.'}
            [void]$panel.Children.Add((New-Label $empty 15 $muted 'Normal' '0,9,0,0'))
            continue
        }
        if ($item.key -eq 'volts') {Add-SupplyPlot $panel $attempts}
        if ($topic -eq 'temperatures') {
            Add-TemperaturePlot $panel $attempts
            Add-HistoryLine $panel 'Tidpunkt' 'Avläsning' 'Kylvätska / olja / insug' $muted
        }
        foreach ($row in $attempts) {
            $tone=if ($row.state -eq 'complete'){$white}else{$muted}
            $state=switch ($row.state) {'complete' {'Avläst'} 'stopped' {'Avbrutet'} 'unfinished' {'Sluttid saknas'} default {'Ofullständigt'}}
            $mid=$state
            $value='Okänt'
            if ($topic -eq 'snapshot' -and $row.state -eq 'complete'){
                Add-EngineSample $panel $row $item.key
                continue
            }
            if ($topic -eq 'temperatures') {
                $mid=$script:groups[$row.mode].label
                if ($row.ContainsKey('temperatures')) {
                    $value=($row.temperatures | ForEach-Object {Format-Number $_}) -join '  /  '
                    if($row.state -ne 'complete'){$mid+='   ·   Delprov'}
                } elseif ($row.state -eq 'complete') {$value='Inget giltigt prov med motor av'}
                else {$value=$state}
            } elseif ($item.key -in 'all','volts'){
                $mid=$script:groups[$row.mode].label
                $value=$state
                if ($item.key -eq 'volts'){
                    if($row.ContainsKey('volts')){
                        $value=(Format-Number $row.volts)+' V'
                        if($row.state -ne 'complete'){$value+='   ·   Delprov'}
                    } elseif($row.state -eq 'complete'){$value='Inget prov med motor av'}
                }
            } elseif ($row.state -eq 'complete') {
                switch ($item.key) {
                    'ron' {$value=Format-Number $row.ron 6}
                    'faults' {
                        $mid="Poster    $($row['count'])"
                        $value=if(!$row.codes.Count){'Ingen lagrad kod'}else{'Kod    '+($row.codes -join ', ')}
                        if(18 -in $row.codes){$tone=$amber}
                    }
                }
            }
            Add-HistoryLine $panel $row.stamp $mid $value $tone
        }
    }
}
