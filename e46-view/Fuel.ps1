# Fuel receipts live outside the application and the diagnostic sessions.
function Get-FillFolder {
    Test-GarageFolder
    $folder=Join-Path $garagePath 'fuel'
    if (Test-Path -LiteralPath $folder) {
        $info=Get-Item -LiteralPath $folder -Force
        if (!$info.PSIsContainer -or ($info.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Folder'}
    }
    return $folder
}
function ConvertTo-FillDecimal([string]$text,[string]$field) {
    if($text -cnotmatch '\A[0-9]{1,3}([,.][0-9]{1,3})?\z'){throw $field}
    $number=[decimal]::Parse($text.Replace(',','.'),[Globalization.NumberStyles]::AllowDecimalPoint,[Globalization.CultureInfo]::InvariantCulture)
    if ($number -le 0){throw $field}
    return $number
}
function New-Fill([string]$day,[string]$km,[string]$grade,[string]$litres,[string]$price,[string]$level,[string]$gap) {
    $culture=[Globalization.CultureInfo]::InvariantCulture
    try {$date=[datetime]::ParseExact($day,'yyyy-MM-dd',$culture)}catch{throw 'Day'}
    if ($date -lt [datetime]::new(1998,1,1) -or $date -gt [datetime]::Today){throw 'Day'}
    if ($km -cnotmatch '\A[0-9]{1,7}\z'){throw 'Mileage'}
    if ($grade -cnotin '95','98'){throw 'Grade'}
    if ($level -cnotin 'full','partial' -or $gap -cnotin '0','1'){throw 'Level'}
    $volume=ConvertTo-FillDecimal $litres 'Volume'
    $rate=ConvertTo-FillDecimal $price 'Price'
    $line=$day,[int]$km,$grade,$volume.ToString($culture),$rate.ToString($culture),$level,$gap -join '|'
    return [pscustomobject]@{day=$day;km=[int]$km;grade=$grade;litres=$volume;price=$rate;full=($level -ceq 'full');gap=($gap -ceq '1');line=$line}
}
function Test-FillOrder($entries,$entry,[bool]$replace) {
    $n=$entries.Count
    if($replace){if(!$n){throw 'Changed'}; $n--}
    if($n -and ($entry.km -le $entries[$n-1].km -or [string]::CompareOrdinal($entry.day,$entries[$n-1].day) -lt 0)){throw 'Order'}
}
function Get-FillLog {
    $folder=Get-FillFolder
    $entries=[Collections.Generic.List[object]]::new()
    $revision=0
    if ([IO.Directory]::Exists($folder)) {
        $files=Get-ChildItem -LiteralPath $folder -Force -File | Sort-Object Name
        foreach ($file in $files) {
            if ($file.Name -cmatch '\A[0-9a-f]{32}\.tmp\z'){continue}
            $revision++
            if($file.Name -cne ('{0:D8}.fill' -f $revision) -or $file.Length -gt 128 -or
                ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'Journal'}
            $line=[IO.File]::ReadAllText($file.FullName)
            $parts=$line.Split('|')
            if ($parts.Count -ne 8 -or $parts[0] -cnotin 'add','replace'){throw 'Journal'}
            $replace=$parts[0] -ceq 'replace'
            $values=$parts[1..7]
            $entry=New-Fill @values
            if ($line -cne ($parts[0]+'|'+$entry.line)){throw 'Journal'}
            Test-FillOrder $entries $entry $replace
            if ($replace){$entries.RemoveAt($entries.Count-1)}
            $entries.Add($entry)
        }
    }
    return @{entries=$entries;revision=$revision}
}
function Save-Fill($entry,[bool]$replace,[int]$expectedRevision) {
    $log=Get-FillLog
    if ($log.revision -ne $expectedRevision){throw 'Changed'}
    $values=$entry.line.Split('|')
    if ($values.Count -ne 7){throw 'Journal'}
    $entry=New-Fill @values
    Test-FillOrder $log.entries $entry $replace
    $folder=Get-FillFolder
    [void][IO.Directory]::CreateDirectory($folder)
    $folder=Get-FillFolder
    $path=Join-Path $folder ('{0:D8}.fill' -f ($log.revision+1))
    $temp=Join-Path $folder ([guid]::NewGuid().ToString('N')+'.tmp')
    $prefix=if($replace){'replace|'}else{'add|'}
    $f=[IO.File]::Open($temp,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try{
        try{$f.Write([Text.Encoding]::UTF8.GetBytes($prefix+$entry.line)); $f.Flush($true)} finally {$f.Dispose()}
        [IO.File]::Move($temp,$path)
    }finally{if([IO.File]::Exists($temp)){[IO.File]::Delete($temp)}}
}
function Measure-Fills($entries) {
    $periods=[Collections.Generic.List[object]]::new()
    $totals=@{}
    $start=$null
    $transition=$false
    $gaps=0
    $lastGrade=$null
    foreach($row in $entries){
        if($row.gap){
            $start=$null
            $gaps++
            $transition=$false
            $lastGrade=$null
        }
        if($lastGrade -and $lastGrade -cne $row.grade -and !$start){$transition=$true}
        $lastGrade=$row.grade
        if ($start) {
            $litres+=$row.litres
            $cost+=$row.litres*$row.price
            if ($row.grade -cne $start.grade){$mixed=$true}
            if($row.full){
                $km=$row.km-$start.km
                $key=if($mixed){'change'}elseif($transition){'transition'}else{$start.grade}
                $periods.Add([pscustomobject]@{start=$start.day;end=$row.day;km=$km;key=$key;litres=$litres;cost=$cost})
                if(!$totals.ContainsKey($key)){$totals[$key]=@{km=0;litres=0d;cost=0d;periods=0}}
                $total=$totals[$key]
                $total.km+=$km
                $total.litres+=$litres
                $total.cost+=$cost
                $total.periods++
                $transition=$mixed
            }
        }
        if ($row.full){
            $start=$row
            $mixed=$false
            $litres=0d
            $cost=0d
        }
    }
    return @{periods=$periods;totals=$totals;gaps=$gaps;baseline=$start}
}
function Get-FillRates($period) {
    if ($period.km -le 0){throw 'Order'}
    return @{usage=100d*$period.litres/$period.km;perMil=10d*$period.cost/$period.km}
}
