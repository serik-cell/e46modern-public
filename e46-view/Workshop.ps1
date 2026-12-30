using namespace System.Windows
using namespace System.Windows.Controls

$workshopPages=@(
    @{label='Inför besöket';key='visit'},
    @{label='Följ upp kod 18';key='stored'},
    @{label='Skuggminne';key='shadow'},
    @{label='Kontrollera ZUSB';key='assembly'}
)
function Get-FaultReview($history) {
    $review=@{state='unknown';original=$null;latest=$null;previous=$null}
    if (!$history.periods.Count){return $review}
    $originals=@(foreach($period in $history.periods){
        foreach ($row in $period.attempts) {
            if ($row.original -is [bool] -and $row.original -and $row.mode -eq 'faults' -and
                $row.state -eq 'complete' -and $row['count'] -eq 1 -and $row.codes.Count -eq 1 -and
                $row.codes[0] -eq 18){$row}
        }
    })
    if ($originals.Count -eq 1){$review.original=$originals[0]}
    $rows=@($history.periods[0].attempts|Where-Object mode -eq 'faults')
    if (!$rows.Count) {
        if (!$history.limited){$review.state='missing'}
        return $review
    }
    $now=$rows[0]
    $review.latest=$now
    if($now.state -ne 'complete'){$review.state='incomplete';return $review}
    if($now.order_uncertain -or $review.original.order_uncertain){return $review}
    if ($rows.Count -ge 2){$review.previous=$rows[1]}
    if (!$review.original){return $review}
    if ($now.original){$review.state='original';return $review}
    if ([string]::CompareOrdinal($now.stamp,$review.original.stamp) -le 0){return $review}
    $review.state=if(18 -in $now.codes){'present'}else{'absent'}
    return $review
}
function Get-FaultText($review) {
    switch ($review.state){
        'missing' {'Ingen felkodsläsning sedan senaste identifieringen.'}
        'incomplete' {'Senaste försöket avbröts eller var ofullständigt. Kod 18 är okänd.'}
        'original' {'Kod 18 finns i referensloggen. En ny felkodsläsning saknas.'}
        'present' {'Kod 18 finns i en senare avläsning. Aktiv status är okänd.'}
        'absent' {'Kod 18 saknas i den senare avläsningen. Det bekräftar ingen reparation.'}
        default {'Jämförelsen med ursprungsläsningen saknar verifierat underlag.'}
    }
}
function Get-AssemblyMatch([string]$number,[string]$part,[string]$software,[string]$candidate) {
    if($number -cnotmatch '\A[1-9][0-9]{6}\z'){return 'Ange exakt sju siffror från fältet ZB, ZUSB eller Assembly.'}
    if($number -ceq $part){return 'Detta är BMW-grundnumret. Kontrollera fältnamnet i rapporten.'}
    if($number -ceq $software){return 'Detta är programvarunumret i UIF. Kontrollera fältnamnet i rapporten.'}
    if($candidate -cnotmatch '\A[1-9][0-9]{6}\z'){return 'En giltig ZUSB-kandidat saknas i den aktuella perioden.'}
    if($number -ceq $candidate){return 'Numren stämmer överens. Det avgör inte om en uppdatering passar.'}
    return 'Numren skiljer sig. Kontrollera att rapporten gäller rätt DME och rätt fält.'
}
function Get-ShadowNote {
    $g=$script:groups.shadow
    if ($g.state -eq 'complete'){return "Skuggminne avläst. Antal poster   $(Get-Value 'shadow' 'Antal poster')"}
    if ($g.state -ne 'incomplete'){return 'Ingen avläsning av skuggminnet i denna period.'}
    foreach ($field in $g.fields){
        if($field[0] -eq 'Råsvar' -and $field[1] -eq 'Sparat privat för avkodning'){
            return 'Skuggminnets svar finns sparat privat. Upprepa inte läsningen. Antalet koder är okänt.'
        }
    }
    return 'Skuggminnets innehåll är okänt. Inget verifierat råsvar finns för lokal avkodning.'
}
function Add-VisitText($panel,$text,$tone=$muted) {
    [void]$panel.Children.Add((New-Label $text 15 $tone 'Normal' '0,9,0,3'))
}
function Add-VisitHeading($panel,$text) {
    [void]$panel.Children.Add((New-Label $text 16 $amber 'SemiBold' '0,17,0,0'))
}
function Format-Codes($codes) {
    if(!$codes.Count){return 'Inga'}
    return (($codes | ForEach-Object {'{0} (0x{0:X2})' -f $_}) -join ', ')
}
function Show-Workshop($panel,$item) {
    [void]$panel.Children.Add((New-Label 'Verkstad    /    Sparade avläsningar    /    UTC' 14 $amber 'SemiBold'))
    [void]$panel.Children.Add((New-Label $item.label 26 $white 'SemiBold' '0,3,0,5'))
    if ($script:model.state -ne 'ok'){
        Add-VisitText $panel 'Inget verifierat underlag. Kontrollera loggarna innan du jämför.' $amber
        return
    }
    $g=$script:groups
    $review=Get-FaultReview $script:model.history
    switch ($item.key) {
        'visit' {
            Add-VisitText $panel 'Senaste försök per läge efter identifieringen. Tiderna visar vad som redan finns sparat. Inga funktioner i den här vyn ansluter till bilen.'
            foreach($key in 'check','faults','shadow','software','assembly'){
                $group=$g[$key]
                $state=switch ($group.state) {'complete' {'Avläst'} 'incomplete' {'Ofullständigt'} default {'Saknas'}}
                $tone=if($group.state -eq 'complete'){$white}else{$amber}
                Add-HistoryLine $panel $group.label $group.stamp $state $tone
            }
            Add-VisitHeading $panel 'Att följa upp'
            Add-VisitText $panel (Get-FaultText $review) $white
            Add-VisitText $panel (Get-ShadowNote)
            Add-VisitText $panel 'Be om DME-rapportens ZB/Assembly, felstatus och frysdata. Spara rapporten lokalt. Lämna felminnet orört.'
            $link=Add-GarageAction $panel 'Visa felkodsjämförelse'
            $link.Add_Click({Show-Item 1})
        }
        'stored' {
            Add-VisitText $panel (Get-FaultText $review) $white
            if ($review.original){Add-Row $panel 'Referensläsning' $review.original.stamp}
            if ($g.faults.stamp) {Add-Row $panel 'Senaste försök' $g.faults.stamp}
            if ($review.latest.state -eq 'complete'){
                Add-Row $panel 'Unika lagrade koder' (Format-Codes $review.latest.codes)
            }
            Add-VisitHeading $panel 'De två senaste försöken i samma period'
            if($review.previous.state -eq 'complete' -and $review.latest.state -eq 'complete'){
                $a=$review.previous.codes
                $b=$review.latest.codes
                Add-Row $panel 'Föregående försök' $review.previous.stamp
                Add-Row $panel 'I båda' (Format-Codes @($b|Where-Object {$_ -in $a}))
                Add-Row $panel 'Enbart i senaste' (Format-Codes @($b|Where-Object {$_ -notin $a}))
                Add-Row $panel 'Enbart i föregående' (Format-Codes @($a|Where-Object {$_ -notin $b}))
            }else{
                Add-VisitText $panel 'Två slutförda felkodsläsningar i följd behövs för att jämföra kodlistorna. Ett avbrutet försök räknas också.'
            }
            Add-VisitText $panel 'Kod 18 (0x12) gäller avgaskamaxelgivaren. Koden räcker inte för att avgöra om givaren behöver bytas.'
            Add-VisitText $panel 'Kontrollera att loggarna gäller samma bil. Eventuella raderingar syns inte säkert i loggen.'
            $link=Add-GarageAction $panel 'Visa felkodshistorik'
            $link.Add_Click({Show-Page 'History' 1})
        }
        'shadow' {
            Add-VisitText $panel (Get-ShadowNote) $white
            if ($g.shadow.stamp){Add-Row $panel 'Senaste försök' $g.shadow.stamp}
            foreach ($field in $g.shadow.fields) {
                if ($field[2] -eq 'byte') {Add-Row $panel $field[0] ($field[1]+' byte')}
            }
            Add-VisitHeading $panel 'Separat felminne'
            Add-VisitText $panel 'Lagrade fel och skuggminne läses separat. Ett okänt svar kan aldrig tolkas som noll fel. Svarslängden räcker inte för att räkna poster.'
            Add-VisitText $panel 'Läsaren kan spara ett okänt svar privat för analys. Låt loggen ligga kvar på datorn.'
            $link=Add-GarageAction $panel 'Visa avläsningen'
            $link.Add_Click({Show-Page 'Readings' 5})
        }
        'assembly' {
            Add-VisitText $panel 'Jämför endast med ett separat rapportfält märkt ZUSB, ZB eller Assembly för motorstyrningen. Fältet får inte innehålla VIN.'
            Add-Row $panel 'BMW-grundnummer' (Get-Value 'ident' 'BMW-grundnummer')
            Add-Row $panel 'Programvarunummer i UIF' (Get-Value 'assembly' 'Programvarunummer i UIF, obekräftat')
            Add-Row $panel 'ZUSB-kandidat' (Get-Value 'assembly' 'ZUSB-kandidat, obekräftad') $amber
            if ($g.assembly.state -ne 'complete'){
                Add-VisitText $panel 'Ingen slutförd assembly-avläsning i perioden.'
                return
            }
            $script:zbBox=Add-Field $panel 'ZB i separat rapport'
            $script:zbBox.MaxLength=8
            $compare=Add-GarageAction $panel 'Jämför nummer'
            $script:zbResult=New-Label 'Jämförelsen görs lokalt. Numret sparas inte.' 15 $muted 'Normal' '0,15,0,0'
            [void]$panel.Children.Add($zbResult)
            $zbBox.Add_TextChanged({$script:zbResult.Text=''})
            $compare.Add_Click({
                $script:zbResult.Text=Get-AssemblyMatch $script:zbBox.Text (Get-Value 'ident' 'BMW-grundnummer') (Get-Value 'assembly' 'Programvarunummer i UIF, obekräftat') (Get-Value 'assembly' 'ZUSB-kandidat, obekräftad')
                $ui.DetailScroll.ScrollToEnd()
            })
        }
    }
}
