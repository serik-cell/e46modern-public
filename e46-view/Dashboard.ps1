using namespace System.Windows
using namespace System.Windows.Controls
using namespace System.Windows.Media
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
$base = Join-Path $env:LOCALAPPDATA 'e46modern'
$reportDir = Join-Path $base 'workshop\reports'
$tools = [IO.File]::ReadAllText("$PSScriptRoot\tools.txt").Trim()
$python = "$base\runtime\cpython-3.14.10-windows-x86_64-none\python.exe"
$amber = '#FFAB5B'
$muted = '#BDC4CB'
$white = '#F3F6F9'
$window = [Markup.XamlReader]::Parse([IO.File]::ReadAllText("$PSScriptRoot\Window.xaml"))
if(Test-Path "$PSScriptRoot\E46modern.ico"){$window.Icon="$PSScriptRoot\E46modern.ico"}
$ui = @{}
foreach ($n in ('Overview NavBar Tests Analysis Readings History Workshop Garage Tools Reload Brand Grain StudioGrain PaintChoice PaintSwatch DashTrim OverviewGrid Identity WorkArea FaultBox SoftwareBox Summary Details Car Contact When Metrics SeeFaults Stored FaultNote Shadow Software Choices ContentPanel DetailScroll Export Reports Status'.Split(' '))) {
    $ui[$n]=$window.FindName($n)
}
$car = [Markup.XamlReader]::Parse([IO.File]::ReadAllText("$PSScriptRoot\Car.xaml"))
$ui.Car.Child=$car
. "$PSScriptRoot\Finish.ps1"
function Add-Circle($panel,$radius,$color,$line,$thick=1) {
    $circle=[Shapes.Ellipse]::new()
    $circle.Width=$circle.Height=2*$radius
    $circle.Fill=$color
    $circle.Stroke=$line
    $circle.StrokeThickness=$thick
    [Canvas]::SetTop($circle,42-$radius)
    [Canvas]::SetLeft($circle,42-$radius)
    [void]$panel.Children.Add($circle)
}
foreach($x in 115,458) {
    $wheel=[Canvas]::new()
    [Canvas]::SetTop($wheel,91)
    [Canvas]::SetLeft($wheel,$x-42)
    Add-Circle $wheel 42 $car.Resources['tyre'] '#303640'
    Add-Circle $wheel 38 '#13161A' '#2E3236'
    Add-Circle $wheel 31 $car.Resources['rim'] '#CFD6DF' 1.4
    Add-Circle $wheel 28 '#13181C' '#7F8A97'
    Add-Circle $wheel 22 '#3B424B' '#555F6C'
    foreach ($i in 0..9) {
        $p=[Shapes.Path]::new()
        $p.Data='M39,36 L37,14 47,14 45,36Z M42,33 L40,14 44,14Z'
        $p.Fill=$car.Resources['spoke']
        $p.RenderTransform=[RotateTransform]::new($i*36,42,42)
        [void]$wheel.Children.Add($p)
    }
    Add-Circle $wheel 9 $car.Resources['rim'] '#545F6C'
    foreach($i in 0..4){
        Add-Circle $wheel 1 '#222832' '#69737D' .4
        $bolt=$wheel.Children[$wheel.Children.Count-1]
        [Canvas]::SetTop($bolt,35)
        $bolt.RenderTransform=[RotateTransform]::new($i*72,1,7)
    }
    Add-Circle $wheel 4 '#273847' '#D1DCE7'
    [void]$car.Children.Add($wheel)
}
function Assert-ReaderFiles {
    $inventory=Import-Csv "$base\verification.csv"
    foreach ($name in 'python.exe','e46_preflight.py','e46_first_contact.py','ms43_reads.py','e46_ms43.py','e46_baseline.py','e46_workshop.py') {
        $item=@($inventory | Where-Object File -eq $name)
        $file=if($name -eq 'python.exe'){$python}else{Join-Path $tools $name}
        if ($item.Count -ne 1 -or (Get-FileHash -LiteralPath $file).Hash -ne $item[0].SHA256) {throw 'Integrity'}
    }
}
function Get-Snapshot([string]$token='') {
    Assert-ReaderFiles
    $start=[Diagnostics.ProcessStartInfo]::new($python)
    $start.CreateNoWindow=$true
    $start.UseShellExecute=$false
    $start.RedirectStandardOutput=$true
    $start.RedirectStandardError=$true
    $start.RedirectStandardInput=$true
    foreach($part in '-I','-B','-S',"$PSScriptRoot\snapshot.py") {$start.ArgumentList.Add($part)}
    if($token) {
        if ($token -cnotmatch '^[a-f0-9]{64}$'){throw 'Token'}
        $start.ArgumentList.Add($token)
    }
    $child=[Diagnostics.Process]::Start($start)
    try {
        $child.StandardInput.Close()
        $stream=$child.StandardOutput.ReadToEndAsync()
        $err=$child.StandardError.ReadToEndAsync()
        if(!$child.WaitForExit(9000)) {$child.Kill(); throw 'Timeout'}
        if ($child.ExitCode -ne 0 -or $err.Result.Length -or $stream.Result.Length -gt 300000) {throw 'Read'}
        $result=ConvertFrom-Json -InputObject $stream.Result -AsHashtable -DateKind String
        if($token) {
            if($result.state -eq 'changed'){throw 'Changed'}
            if($result.state -ne 'saved' -or $result.file -cnotmatch '^MS43-[0-9]{8}T[0-9]{6}\.[0-9]{6}Z\.csv$'){throw 'Save'}
        } elseif ($result.state -ne 'empty') {
            if($result.state -ne 'ok' -or $result.token -cnotmatch '^[a-f0-9]{64}$' -or ($result.groups.mode -join ',') -cne 'ident,check,software,assembly,faults,shadow,snapshot,idle,oxygen,ron'){throw 'Data'}
            Assert-Analysis $result
            foreach ($g in $result.groups) {
                if ($g.state -notin 'missing','complete','incomplete' -or $g.label -isnot [string] -or $g.fields.Count -lt 1) {throw 'Record'}
                if ($g.state -ne 'missing' -and $g.stamp -notmatch '^\d{4}-\d\d-\d\d   \d\d:\d\d:\d\d$'){throw 'Date'}
                foreach ($row in $g.fields) {
                    if ($row.Count -ne 3) {throw 'Fields'}
                    foreach ($cell in $row) {
                        if ($cell -isnot [string] -or $cell.Length -gt 160 -or $cell -match '[\x00-\x1f]') {throw 'Text'}
                    }
                }
            }
        }
        return $result
    } finally { $child.Dispose() }
}
function New-Label([string]$text,[double]$size=14,$color=$white,$weight='Normal',$margin='0') {
    $block=[TextBlock]::new()
    $block.Text=$text
    $block.TextWrapping='Wrap'
    $block.FontSize=$size
    $block.Foreground=$color
    $block.FontWeight=$weight
    $block.Margin=$margin
    return $block
}
function Add-Row($panel,$name,$value,$color=$white) {
    $line=[Grid]::new()
    $line.Margin='0,8,0,0'
    $col=[ColumnDefinition]::new()
    $col.Width='1.3*'
    $line.ColumnDefinitions.Add($col)
    $line.ColumnDefinitions.Add([ColumnDefinition]::new())
    $a=New-Label $name 14 $muted
    $b=New-Label $value 14 $color 'SemiBold'
    $b.TextAlignment='Right'
    [Grid]::SetColumn($b,1)
    [void]$line.Children.Add($a)
    [void]$line.Children.Add($b)
    [void]$panel.Children.Add($line)
}
function Get-Value($key,$label) {
    $g=$script:groups[$key]
    if ($g.state -eq 'complete') {
        foreach ($row in $g.fields) {if($row[0] -eq $label){return $row[1]}}
    }
    return '—'
}
function Show-Summary {
    $g=$script:groups
    $ui.Contact.Text=if ($g.ident) {"Identifierad   $($g.ident.stamp) UTC"} else {'Ingen verifierad identifiering'}
    $ui.When.Text=if($g.check.state -eq 'complete') {"Sparad    /    Motor av    ·    $($g.check.stamp) UTC"} elseif($g.check.state -eq 'incomplete'){'Ofullständig motorkontroll'}else{'Ingen sparad motorkontroll'}
    $ui.Metrics.Children.Clear()
    $points=@(
        @('DME-spänning','V','M1,6 H21 V20 H1Z M22,10 H24 V16 H22 M5,13 H10 M14,13 H19 M16.5,10.5 V15.5'),
        @('Kylvätska','°C','M8,3 H16 M12,3 V14 M12,7 H17 M12,11 H17 M1,16 Q4,13 7,16 T13,16 T19,16 T25,16 M1,21 Q4,18 7,21 T13,21 T19,21 T25,21'),
        @('Olja','°C','M12,1 C9,6 4,11 4,15 A8,8 0 0 0 20,15 C20,11 15,6 12,1 Z M8,15 Q8,19 12,19'),
        @('Insugsluft','°C','M1,8 H14 A3,3 0 1 0 11,5 M1,13 H21 A3,3 0 1 0 18,10 M1,18 H13 A3,3 0 1 1 10,21')
    )
    foreach ($metric in $points) {
        $box=[Border]::new()
        $box.Style=$window.Resources['meter']
        $box.Margin='6,3'
        $box.Padding='18,12'
        $stack=[StackPanel]::new()
        $head=[DockPanel]::new()
        $icon=[Shapes.Path]::new()
        $icon.Data=$metric[2]
        $icon.Stroke='#FF9A56'
        $icon.StrokeThickness=1.75
        $icon.Width=27
        $icon.Height=25
        [DockPanel]::SetDock($icon,'Right')
        [void]$head.Children.Add($icon)
        [void]$head.Children.Add((New-Label ($metric[0].ToUpperInvariant()) 13 '#CBD0D5' 'SemiBold' '0,2,0,0'))
        [void]$stack.Children.Add($head)
        $number=New-Label (Get-Value 'check' $metric[0]) 36 $white 'SemiBold' '0,4,0,0'
        $number.FontFamily='Bahnschrift, Segoe UI'
        $unit=[Documents.Run]::new('  '+$metric[1])
        $unit.Foreground=$muted
        $unit.FontSize=16
        $number.Inlines.Add($unit)
        [void]$stack.Children.Add($number)
        $box.Child=$stack
        [void]$ui.Metrics.Children.Add($box)
    }
    $count=Get-Value 'faults' 'Antal poster'
    $code=Get-Value 'faults' 'BMW-kod, aktiv status okänd'
    $ui.Stored.Foreground=if($count -notin '0','—'){'#FFC36A'}else{$white}
    $ui.Stored.Text=if($count -eq '—'){'Lagrade fel saknar giltig avläsning'}elseif($count -eq '0'){'Inga lagrade fel vid avläsningen'}elseif($count -eq '1' -and $code -eq '18 (0x12)'){'18 (0x12)    •    Kamaxelgivare, avgassida'}else{"Lagrade felposter    $count"}
    $review=Get-FaultReview $script:model.history
    $ui.FaultNote.Text=if ($review.state -in 'original','present','absent'){
        Get-FaultText $review
    }elseif($g.faults.stamp){"$($g.faults.stamp) UTC   ·   Aktiv status okänd"}else{'Väntar på en sparad avläsning.'}
    $ui.Shadow.Text=switch ($g.shadow.state) {'complete' {"Skuggminne    ·    Poster   $(Get-Value 'shadow' 'Antal poster')"} 'incomplete' {'Skuggminne    ·    Ofullständigt svar, antal okänt'} default {'Skuggminne    ·    Ej avläst'}}
    $sw=$ui.Software
    $sw.Children.Clear()
    $title=New-Label 'Motorstyrning' 19 $white 'SemiBold' '0,0,0,7'
    $title.FontFamily='Bahnschrift, Segoe UI'
    $headBox=[Border]::new()
    $headBox.BorderBrush='#33FFFFFF'
    $headBox.BorderThickness='0,0,0,1'
    $headBox.Child=$title
    [void]$sw.Children.Add($headBox)
    Add-Row $sw 'BMW-grundnummer' (Get-Value 'ident' 'BMW-grundnummer')
    Add-Row $sw 'Program' (Get-Value 'software' 'Programversion')
    Add-Row $sw 'Kalibrering' (Get-Value 'software' 'Kalibreringsversion')
    Add-Row $sw 'ZUSB-kandidat, obekräftad' (Get-Value 'assembly' 'ZUSB-kandidat, obekräftad') $amber
}
. "$PSScriptRoot\Tools.ps1"
. "$PSScriptRoot\Garage.ps1"
. "$PSScriptRoot\Fuel.ps1"
. "$PSScriptRoot\FuelView.ps1"
. "$PSScriptRoot\Workshop.ps1"
. "$PSScriptRoot\Engine.ps1"
. "$PSScriptRoot\History.ps1"
. "$PSScriptRoot\Tests.ps1"
. "$PSScriptRoot\Analysis.ps1"
function Show-Item([int]$index) {
    $script:selection=$index
    Sync-ChatPage
    if($script:zbBox){$script:zbBox.Clear(); $script:zbBox=$null; $script:zbResult=$null}
    $panel=$ui.ContentPanel
    $panel.Children.Clear()
    $ui.DetailScroll.ScrollToTop()
    foreach ($b in $ui.Choices.Children) {
        $b.Background=if ($b.Tag -eq $index){$window.Resources['LitSwitch']}else{$window.Resources['Switch']}
        $b.BorderThickness='3,1,1,1'
        $b.BorderBrush=if ($b.Tag -eq $index){'#DB7939'}else{'#16181B'}
        $b.Foreground=if ($b.Tag -eq $index){$amber}else{$white}
    }
    $item=$script:items[$index]
    if($null -eq $item) {
        [void]$panel.Children.Add((New-Label 'Inga validerade loggar' 22 $white 'SemiBold'))
        return
    }
    if ($script:page -eq 'Analysis') {
        Show-Analysis $panel $item
    } elseif ($script:page -eq 'Tests') {
        Show-Tests $panel $item
    } elseif ($script:page -eq 'Workshop') {
        Show-Workshop $panel $item
    } elseif ($script:page -eq 'Garage') {
        Show-Garage $panel $item
    } elseif ($script:page -eq 'History') {
        Show-History $panel $item
    } elseif ($script:page -eq 'Tools') {
        [void]$panel.Children.Add((New-Label $item.policy 15 $amber 'SemiBold'))
        [void]$panel.Children.Add((New-Label $item.label 32 $white 'SemiBold' '0,5,0,6'))
        [void]$panel.Children.Add((New-Label $item.presence 15 $muted))
        [void]$panel.Children.Add((New-Label $item.role 18 $white 'Normal' '0,26,0,24'))
        [void]$panel.Children.Add((New-Label 'Användning på den här datorn' 16 $amber 'SemiBold'))
        [void]$panel.Children.Add((New-Label $item.action 17 $white 'Normal' '0,7,0,30'))
        [void]$panel.Children.Add((New-Label 'Listan kontrollerar bara om filen finns. Den startar inga program och verifierar varken licens eller säkerhet.' 14 $muted))
    } else {
        $state=switch ($item.state) {'complete' {'Avläst'} 'incomplete' {'Ofullständig avläsning'} default {'Ej avläst'}}
        $date=if ($item.stamp) {"    ·    $($item.stamp) UTC"} else {''}
        [void]$panel.Children.Add((New-Label "$state$date" 15 $amber 'SemiBold'))
        [void]$panel.Children.Add((New-Label $item.label 28 $white 'SemiBold' '0,4,0,13'))
        foreach ($row in $item.fields) {Add-Row $panel $row[0] (($row[1]+' '+$row[2]).Trim())}
        if($item.mode -in 'faults','shadow' -and $item.state -eq 'complete'){
            Add-CodeLinks $panel $script:model.analysis[$item.mode]
        }
        $note=switch ($item.mode) {
            'ident' {'BMW-grundnumret identifierar inte den installerade mjukvarans ZUSB.'}
            'check' {'Spänningen är ett enstaka värde vid motorstyrningen. Den visar varken laddningsgrad eller startreserv.'}
            'assembly' {'ZUSB behöver bekräftas oberoende. Det finns inget fastställt uppdateringsmål.'}
            'faults' {'En lagrad kod visar inte om felet är aktivt. Kontrollera status och frysdata separat.'}
            'shadow' {'Ett ofullständigt svar lämnar antalet okänt. Om svaret sparades privat kan det undersökas lokalt.'}
            'ron' {'RON-faktorn är ett preliminärt anpassningsvärde. Den kan inte avgöra om du tankat 95 eller 98.'}
            default {'Värdena gäller det angivna tillfället. Enstaka mätvärden kan inte fastställa komponenternas skick.'}
        }
        [void]$panel.Children.Add((New-Label $note 15 $muted 'Normal' '0,25,0,12'))
    }
}
function Show-Page($page,[int]$index=0) {
    if($diag.process){return}
    if($script:zbBox){$script:zbBox.Clear(); $script:zbBox=$null; $script:zbResult=$null}
    $script:page=$page
    $ui.Reload.IsEnabled=$page -ne 'Garage'
    $ui.Export.Visibility=if($page -in 'Tests','Analysis','History','Workshop','Garage','Tools'){'Collapsed'}else{'Visible'}
    foreach($n in 'Overview','Tests','Analysis','Readings','History','Workshop','Garage','Tools') {
        $ui[$n].Background=if ($n -eq $page){'#44000000'}else{'Transparent'}
        $ui[$n].BorderBrush=if ($n -eq $page){'#FF762C'}else{'Transparent'}
        $ui[$n].Foreground=if ($n -eq $page){$amber}else{$muted}
    }
    $ui.Summary.Visibility=if ($page -eq 'Overview'){'Visible'}else{'Collapsed'}
    $ui.Details.Visibility=if ($page -eq 'Overview'){'Collapsed'}else{'Visible'}
    $ui.Choices.Children.Clear()
    $ui.ContentPanel.Children.Clear()
    if ($page -eq 'Overview') {Sync-ChatPage; return}
    $script:items=@(if($page -eq 'Tests'){$testPages}elseif($page -eq 'Analysis'){$analysisPages}elseif($page -eq 'Workshop'){$workshopPages}elseif($page -eq 'Garage'){$garagePages}elseif($page -eq 'Tools'){Get-Inventory}elseif($script:model.state -eq 'ok'){if($page -eq 'History'){$categories}else{$script:model.groups}})
    for ($i=0;$i -lt $script:items.Count;$i++){
        $button=[Button]::new()
        $button.Content=$script:items[$i].label
        $button.Tag=$i
        $button.Margin='0,0,0,5'
        $button.Padding='14,9'
        $button.HorizontalContentAlignment='Left'
        $button.Add_Click({Show-Item $this.Tag})
        [void]$ui.Choices.Children.Add($button)
    }
    Show-Item $index
}
function Update-View {
    $script:model=$null
    $script:groups=@{}
    $script:items=@()
    $ui.Export.IsEnabled=$false
    $ui.SeeFaults.IsEnabled=$false
    $ui.Status.Foreground=$muted
    try {
        $next=Get-Snapshot
        if ($next.state -eq 'ok') {
            try { Assert-History $next.history }
            catch { $next.history=@{limited=$true;periods=@()} }
            $script:model=$next
            foreach($item in $next.groups){$script:groups[$item.mode]=$item}
            $ui.Export.IsEnabled=$true
            $ui.SeeFaults.IsEnabled=$true
            $ui.Status.Text=if ($next.partial){'Sparade värden   /   Ofullständigt underlag   /   Laddningsgrad okänd'}else{'Sparade värden   /   Preliminära resultat   /   Laddningsgrad okänd'}
        } else {$ui.Status.Text='Ingen sparad identifiering. Inga mätvärden visas.'}
    } catch {
        $ui.Status.Foreground=$amber
        $ui.Status.Text='Loggarna kunde inte verifieras. Kontrollera WSL, läsaren och verification.csv.'
    }
    Show-Summary
    Show-Page $script:page $script:selection
}
$script:page='Overview'
$ui.Overview.Add_Click({Show-Page 'Overview'})
$ui.Readings.Add_Click({Show-Page 'Readings' 1})
$ui.History.Add_Click({Show-Page 'History'})
$ui.Analysis.Add_Click({Show-Page 'Analysis'})
$ui.Tests.Add_Click({Show-Page 'Tests'})
$ui.Workshop.Add_Click({Show-Page 'Workshop'})
$ui.Garage.Add_Click({Show-Page 'Garage'})
$ui.Tools.Add_Click({Show-Page 'Tools'})
$ui.SeeFaults.Add_Click({Show-Page 'Readings' 4})
$ui.Reload.Add_Click({Update-View})
$window.Add_KeyDown({if ($_.Key -eq 'F5' -and !$diag.process -and $script:page -ne 'Garage'){Update-View}})
$ui.Reports.Add_Click({
    try {
        if((Get-Item -LiteralPath $reportDir).Attributes -band [IO.FileAttributes]::ReparsePoint){throw 'Link'}
        Start-Process -FilePath "$env:WINDIR\explorer.exe" -ArgumentList ('"'+$reportDir+'"')
    } catch {$ui.Status.Text='Rapportmappen är inte tillgänglig.'}
})
$ui.Export.Add_Click({
    if(!$script:model.token){return}
    try {
        $saved=Get-Snapshot $script:model.token
        $ui.Status.Text=if ($saved.partial){"Sparad med luckor   /   $($saved.file)"}else{"Sparad   /   $($saved.file)"}
    } catch {
        Update-View
        $ui.Status.Text='Exporten kunde inte bekräftas. Kontrollera loggar och rapportmapp.'
    }
})
. "$PSScriptRoot\Chat.ps1"
Update-View
if ($MyInvocation.InvocationName -ne '.') {[void]$window.ShowDialog()}
