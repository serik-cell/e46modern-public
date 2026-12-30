using namespace System.Windows
using namespace System.Windows.Controls
using namespace System.Windows.Threading

foreach($name in 'ChatToggle ChatPane HideChat ClearChat Point Topic ChatScroll Thread Welcome ChatStatus InputBar FocusKey TypeHere TypeHint InsertText Draft Note Paste CliTab ClaudeTab ShellTab NotesTab NotesPanel TerminalSlot ConsoleMessage ConsoleText FreshCodex StartTerminal MaximizePane CopyTopic PointBar Pins MenuWidth DetailBox'.Split(' ')){
    $ui[$name]=$window.FindName($name)
}
$topics=@{}
foreach($topic in Import-Csv -LiteralPath "$PSScriptRoot\Topics.tsv" -Delimiter ([char]9) -Header Key,Label,Page,Index){
    $topics.Add($topic.Key,$topic)
}
$chat=@{open=$false;pointing=$false;topic='general';marks=@{};tab='Codex';wide=$false}
. "$PSScriptRoot\Terminal.ps1"
$metricKeys='supply','coolant','oil','intake'

function Get-PageTopic {
    if($script:page -eq 'Overview'){return 'general'}
    foreach($t in $topics.Values){
        if($t.Page -eq $script:page -and [int]$t.Index -eq $script:selection){return $t.Key}
    }
    return 'general'
}
function Get-Anchor($key) {
    if($script:page -eq 'Overview'){
        $i=[array]::IndexOf($metricKeys,$key)
        if($i -ge 0){return $ui.Metrics.Children[$i]}
        switch($key){
            'general' {return $ui.Car}
            'faults' {return $ui.FaultBox}
            'shadow' {return $ui.Shadow}
            'software' {return $ui.SoftwareBox}
            'assembly' {return $ui.Software.Children[4]}
            'identity' {return $ui.Software.Children[1]}
        }
    }elseif($key -eq (Get-PageTopic)){return $ui.DetailBox}
}
function Get-PointTopic($point) {
    $hit=$ui.WorkArea.InputHitTest($point)
    while($hit -is [ContentElement]){$hit=$hit.Parent}
    if($script:page -eq 'Overview'){
        foreach($key in ($metricKeys+@('shadow','faults','assembly','identity','software'))){
            $target=Get-Anchor $key
            if($target -and $target.ActualWidth){
                $box=$target.TransformToAncestor($ui.WorkArea).TransformBounds([Rect]::new($target.RenderSize))
                if($box.Contains($point)){return $key}
            }
        }
        if($hit -eq $ui.Contact){return 'identity'}
    }elseif($hit){
        foreach($button in $ui.Choices.Children){
            if($button -eq $hit -or $button.IsAncestorOf($hit)){
                foreach($t in $topics.Values){
                    if($t.Page -eq $script:page -and [int]$t.Index -eq $button.Tag){return $t.Key}
                }
            }
        }
    }
    return Get-PageTopic
}
function Paint-Pins {
    $ui.Pins.Children.Clear()
    if(!$chat.open){return}
    $focusKey=if($chat.pointing){$chat.hover}else{$chat.topic}
    $keys=@($chat.marks.Keys)
    if($focusKey -and !$chat.marks.ContainsKey($focusKey)){$keys+=$focusKey}
    foreach($key in $keys){
        $target=Get-Anchor $key
        if(!$target -or !$target.ActualWidth){continue}
        $box=$target.TransformToAncestor($ui.WorkArea).TransformBounds([Rect]::new($target.RenderSize))
        if($key -eq $focusKey){
            $outline=[Shapes.Rectangle]::new()
            $outline.IsHitTestVisible=$false
            $outline.Stroke=$amber
            $outline.StrokeThickness=2
            $outline.RadiusX=$outline.RadiusY=9
            $outline.Width=$box.Width
            $outline.Height=$box.Height
            [Canvas]::SetTop($outline,$box.Y)
            [Canvas]::SetLeft($outline,$box.X)
            [void]$ui.Pins.Children.Add($outline)
        }
        if(!$chat.marks[$key]){continue}
        $pin=[Button]::new()
        $pin.Tag=$key
        $pin.Content=[string]$chat.marks[$key].number
        $pin.ToolTip=$topics[$key].Label
        $pin.Padding='0'
        $pin.Width=$pin.Height=24
        $pin.Background=$amber
        $pin.Foreground='#111519'
        $pin.Add_Click({
            Select-Topic $this.Tag
            Set-PanelTab Notes
            $chat.marks[$this.Tag].last.BringIntoView()
        })
        [Canvas]::SetLeft($pin,[Math]::Max(0,$box.Right-27))
        [Canvas]::SetTop($pin,[Math]::Max(0,$box.Top-10))
        [void]$ui.Pins.Children.Add($pin)
    }
}
function Set-PointMode([bool]$active){
    $chat.pointing=$active
    $ui.Pins.IsHitTestVisible=!$active
    $chat.hover=$null
    $ui.Point.Content=if($active){'Avbryt'}else{'Peka'}
    $ui.WorkArea.ForceCursor=$active
    $ui.WorkArea.Cursor=if($active){'Cross'}else{$null}
    $ui.ChatStatus.Text=if($active){'Klicka i vyn till vänster. Esc avbryter.'}else{''}
    Paint-Pins
}
function Select-Topic($key) {
    if(!$topics.ContainsKey($key)){return}
    $chat.topic=$key
    $ui.Topic.Text=$topics[$key].Label
    Set-PointMode $false
}
function Sync-ChatPage {
    Select-Topic (Get-PageTopic)
}
function Open-Topic($key){
    $t=$topics[$key]
    if(!$t){return}
    if(!(Get-Anchor $key)){
        if(($script:page -eq 'Garage' -and $script:selection -in 1,2,4) -or $script:zbBox.Text){
            if([MessageBox]::Show($window,'Lämna formuläret? Osparade uppgifter försvinner.','Byt vy','YesNo','Question','No') -ne 'Yes'){
                Set-PointMode $false
                return
            }
        }
        if(($t.Page -in 'Readings','History') -and $script:model.state -ne 'ok'){
            $ui.ChatStatus.Text='Avläsningen saknas.'
            return
        }
        Show-Page $t.Page ([int]$t.Index)
        $ui.WorkArea.UpdateLayout()
    }
    Select-Topic $key
}
function Update-PanelLayout {
    $wide=$chat.open -and $chat.wide
    $ui.MaximizePane.Content=if($wide){'Dela'}else{'Bredda'}
    $ui.WorkArea.Visibility=if($wide){'Collapsed'}else{'Visible'}
    $ui.PointBar.Visibility=if($wide){'Collapsed'}else{'Visible'}
    $ui.MenuWidth.Width=if($chat.open){'174'}else{'265'}
    $width=[Math]::Max(402,[Math]::Floor($window.ActualWidth*0.47))
    $ui.ChatPane.Width=if($wide){[double]::NaN}else{$width}
    $ui.ChatPane.HorizontalAlignment=if($wide){'Stretch'}else{'Right'}
    $ui.ChatPane.Margin=if($wide){'12,10,12,8'}else{'0,10,12,8'}
    $ui.WorkArea.Margin=if($chat.open){[Thickness]::new(14,14,$width+24,8)}else{'24,12,24,12'}
    Paint-Pins
}
function Set-PanelTab($name){
    $term.want=$term.running[$name]
    $chat.tab=$name
    $ui.TypeHere.Text=[string]$term.drafts[$name]
    $ui.TypeHere.CaretIndex=$ui.TypeHere.Text.Length
    foreach($button in $ui.CliTab,$ui.ClaudeTab,$ui.ShellTab,$ui.NotesTab){
        $selected=$button.Tag -eq $name
        $button.Foreground=if($selected){$amber}else{$muted}
        $button.Background=if($selected){$window.Resources['LitSwitch']}else{$window.Resources['Switch']}
    }
    $ui.NotesPanel.Visibility=if($name -eq 'Notes'){'Visible'}else{'Collapsed'}
    Set-PointMode $false
    Show-ConsoleState
    if($name -eq 'Notes'){[void]$ui.Draft.Focus()}
    elseif(!$term.state[$name]){Start-ConsoleSession}
}
function Set-ChatOpen([bool]$open){
    $chat.open=$open
    if(!$open){$term.want=$null}
    $ui.ChatPane.Visibility=if($open){'Visible'}else{'Collapsed'}
    $ui.ChatToggle.Content=if($open){'Dölj WSL'}else{'>_   WSL'}
    Set-PointMode $false
    Update-PanelLayout
    $ui.WorkArea.UpdateLayout()
    if($open){Set-PanelTab $chat.tab}
}
function Add-LocalNote {
    $message=$ui.Draft.Text.Trim()
    if(!$message -or $chat.pointing){return}
    $key=$chat.topic
    if(!$chat.marks.ContainsKey($key)){$chat.marks[$key]=@{number=$chat.marks.Count+1}}
    $mark=$chat.marks[$key]
    $ui.Welcome.Visibility='Collapsed'
    $line=[StackPanel]::new()
    $line.Margin='0,6,0,9'
    $button=[Button]::new()
    $button.Tag=$key
    $button.HorizontalAlignment='Left'
    $button.Padding='7,4'
    $button.Foreground='#87D8C6'
    $button.Content="$($mark.number)   $($topics[$key].Label)"
    $button.Add_Click({
        if($chat.wide){$chat.wide=$false;Update-PanelLayout}
        Open-Topic $this.Tag
    })
    [void]$line.Children.Add($button)
    [void]$line.Children.Add((New-Label $message 14 $white 'Normal' '4,5,4,4'))
    [void]$ui.Thread.Children.Add($line)
    $mark.last=$line
    Paint-Pins
    $ui.ChatScroll.ScrollToEnd()
    $ui.Draft.Clear()
}
function Reset-Thread {
    $chat.marks=@{}
    $ui.Thread.Children.RemoveRange(1,$ui.Thread.Children.Count-1)
    $ui.Welcome.Visibility='Visible'
    $ui.Draft.Clear()
    Sync-ChatPage
}
$ui.ChatToggle.Add_Click({Set-ChatOpen (!$chat.open)})
$ui.HideChat.Add_Click({Set-ChatOpen $false})
$ui.ClearChat.Add_Click({
    if([MessageBox]::Show($window,'Ta bort utkastet och alla lokala anteckningar?','Rensa anteckningar','YesNo','Question','No') -eq 'Yes'){Reset-Thread}
})
$ui.Note.Add_Click({Add-LocalNote})
$ui.CliTab.Tag='Codex'
$ui.ClaudeTab.Tag='Claude'
$ui.ShellTab.Tag='Bash'
$ui.NotesTab.Tag='Notes'
foreach($button in $ui.CliTab,$ui.ClaudeTab,$ui.ShellTab,$ui.NotesTab){
    $button.Add_Click({Set-PanelTab $this.Tag})
}
$ui.MaximizePane.Add_Click({
    Set-PointMode $false
    $chat.wide=!$chat.wide
    Update-PanelLayout
    Focus-Console
})
$window.Add_SizeChanged({if($chat.open){Update-PanelLayout}})
$ui.CopyTopic.Add_Click({
    try{
        [Clipboard]::SetText($topics[$chat.topic].Label)
        $ui.ChatStatus.Text='Rubriken kopierad. Klistra in den själv i terminalen.'
        Focus-Console
    }catch{$ui.ChatStatus.Text='Urklipp är upptaget.'}
})
$ui.Point.Add_Click({Set-PointMode (!$chat.pointing)})
$window.Add_PreviewKeyDown({if($_.Key -eq 'Escape' -and $chat.pointing){$_.Handled=$true;Set-PointMode $false}})
$ui.WorkArea.Add_PreviewMouseMove({
    if($chat.pointing){
        $key=Get-PointTopic ($_.GetPosition($ui.WorkArea))
        if($key -ne $chat.hover){$chat.hover=$key;Paint-Pins}
    }
})
$ui.WorkArea.Add_PreviewMouseLeftButtonDown({
    if($chat.pointing){
        $_.Handled=$true
        Open-Topic (Get-PointTopic ($_.GetPosition($ui.WorkArea)))
        if($chat.tab -eq 'Notes'){[void]$ui.Draft.Focus()}
    }
})
$ui.WorkArea.Add_SizeChanged({if($chat.open){Paint-Pins}})
