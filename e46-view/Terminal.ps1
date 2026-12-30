using namespace System.Windows
using namespace System.Windows.Threading

$term=@{running=@{};state=@{};drafts=@{};want=$null;timer=[DispatcherTimer]::new()}
$term.timer.Interval=[TimeSpan]::FromMilliseconds(250)

function Resize-Console($session){
    if(!$session.h -or $session.client.HasExited -or !$session.panel.Visible){return}
    $size=$session.panel.ClientSize
    [E46Console]::Resize($session.h,$session.client.Id,$session.panel.Handle,$size.Width,$size.Height)
}
. "$PSScriptRoot\TerminalFont.ps1"
function Update-FocusLabel {
    $s=$term.running[$chat.tab]
    if(!$chat.open -or !$s.h -or $s.client.HasExited){return}
    $root=[Interop.WindowInteropHelper]::new($window).Handle
    $active=[E46Console]::HasFocus($s.h,$s.client.Id,$s.panel.Handle,$root)
    if($ui.FocusKey.Tag -eq $active){return}
    $ui.FocusKey.Tag=$active
    $ui.FocusKey.Content=if($active){'●  Aktiv'}else{'Fokusera'}
    $ui.FocusKey.Foreground=if($active){'#87D8C6'}else{$amber}
}
function Restore-ConsoleFocus {
    $s=$term.running[$chat.tab]
    if(!$chat.open -or !$s.h -or $term.want -ne $s -or $s.client.HasExited -or
       $chat.pointing -or !$s.box.IsVisible -or $window.WindowState -eq 'Minimized'){return}
    $root=[Interop.WindowInteropHelper]::new($window).Handle
    Resize-Console $s
    [E46Console]::Focus($s.h,$s.client.Id,$s.panel.Handle,$root)
    Update-FocusLabel
}
function Request-ConsoleFocus {
    # Let WPF finish activation and layout before restoring the native child.
    if(!$term.want){return}
    [void]$window.Dispatcher.BeginInvoke([DispatcherPriority]::ContextIdle,[Action]{Restore-ConsoleFocus})
}
function Focus-Console {
    if(!$chat.open -or $chat.tab -eq 'Notes'){return}
    $term.want=$term.running[$chat.tab]
    Request-ConsoleFocus
}
$window.Add_Activated({Request-ConsoleFocus})
$window.Add_StateChanged({Request-ConsoleFocus})
$window.Add_PreviewMouseDown({$term.want=$null})
$window.Add_PreviewGotKeyboardFocus({
    if($_.NewFocus -is [Controls.Primitives.TextBoxBase] -or $_.NewFocus -is [Controls.ComboBox]){
        $term.want=$null
    }
})
$ui.FocusKey.Add_Click({Focus-Console})
$window.Add_PreviewKeyDown({
    if($_.Key -eq 'F6' -and !$chat.pointing -and $chat.open -and $term.running[$chat.tab].h){
        $_.Handled=$true
        Focus-Console
    }
})
function Show-ConsoleState {
    $s=$term.running[$chat.tab]
    foreach($item in $term.running.Values){
        $item.box.Visibility=if($item.name -eq $chat.tab -and $item.h){'Visible'}else{'Collapsed'}
    }
    $ui.Paste.Visibility=if($chat.tab -eq 'Notes'){'Collapsed'}else{'Visible'}
    $ui.Paste.IsEnabled=[bool]$s.h
    $ui.InputBar.Visibility=if($s.h){'Visible'}else{'Collapsed'}
    $ui.TerminalSlot.Visibility=if($chat.tab -eq 'Notes'){'Collapsed'}else{'Visible'}
    $ui.ConsoleMessage.Visibility=if($s.h -or $chat.tab -eq 'Notes'){'Collapsed'}else{'Visible'}
    $ui.ConsoleText.Text=if($s){"Startar $($s.name) i Ubuntu …"}else{$term.state[$chat.tab]}
    $ui.FreshCodex.Visibility=if(!$s -and $chat.tab -eq 'Codex' -and $term.state.Codex){'Visible'}else{'Collapsed'}
    $ui.StartTerminal.Content=if($chat.tab -eq 'Codex'){'Starta Codex som vanligt'}else{'Starta igen'}
    $ui.StartTerminal.Visibility=if($s){'Collapsed'}else{'Visible'}
    if($chat.open -and $s.h){
        $ui.TerminalSlot.UpdateLayout()
        Update-FocusLabel
        Request-ConsoleFocus
    }
}
function Remove-ConsoleSession($s,$message){
    # A failed attachment leaves any standalone console with the user.
    if($s.h -and !$s.client.HasExited){
        [void][E46Console]::Release($s.h,$s.client.Id,$s.panel.Handle,$s.style)
    }
    if($s.fontJob){$s.fontJob.Dispose()}
    if($s.box){$ui.TerminalSlot.Children.Remove($s.box);$s.box.Dispose()}
    if($s.client){$s.client.Dispose()}
    if($s.launcher){$s.launcher.Dispose()}
    if($term.want -eq $s){$term.want=$null}
    $term.running.Remove($s.name)
    $term.state[$s.name]=$message
    if(!$term.running.Count){$term.timer.Stop()}
    if($s.name -eq $chat.tab){Show-ConsoleState}
}
function Get-TerminalExitNotice($name,$code,$fresh,$early){
    if($code -eq 69){return "Kontrollera att $name är installerat i Ubuntu och kör om appens installation."}
    if($name -eq 'Codex' -and !$fresh){
        if($code -eq 65){return 'Den sparade Codex-länken är ogiltig. Starta en ny session eller reparera länken.'}
        if($code -ne 0 -or $early){return 'Codex avslutades tidigt eller med ett fel. Kontrollera inloggningen och den sparade tråden, eller starta en ny session.'}
    }
    if($code -ne 0){return "$name avslutades med ett fel. Kontrollera installationen i Ubuntu."}
    return "$name har avslutats."
}
function Update-ConsoleSessions {
    foreach($s in @($term.running.Values)){
        try {
            if($s.launcher.HasExited -or ($s.client -and $s.client.HasExited)){
                $code=if($s.client -and $s.client.HasExited){$s.client.ExitCode}else{$s.launcher.ExitCode}
                $notice=Get-TerminalExitNotice $s.name $code $s.fresh ($s.clock.Elapsed.TotalSeconds -lt 6)
                Remove-ConsoleSession $s $notice
                continue
            }
            if($s.h){continue}
            if($s.clock.Elapsed.TotalSeconds -gt 12){throw 'Timeout'}
            if(!$s.client){
                $filter="ParentProcessId = $($s.launcher.Id) AND Name = 'wsl.exe'"
                $children=@(Get-CimInstance Win32_Process -Filter $filter -Property ProcessId -OperationTimeoutSec 2)
                if(!$children.Count){continue}
                if($children.Count -ne 1){throw 'Identity'}
                $child=[Diagnostics.Process]::GetProcessById($children[0].ProcessId)
                $s.client=$child
                [void]$child.Handle
                if($child.StartTime -lt $s.launcher.StartTime -or $child.Path -ne "$env:WINDIR\System32\wsl.exe" -or $s.launcher.HasExited){throw 'Child'}
            }
            $s.client.Refresh()
            $h=$s.client.MainWindowHandle
            if($h -eq [IntPtr]::Zero){continue}
            $s.style=[E46Console]::Attach($h,$s.client.Id,$s.panel.Handle)
            $s.h=$h
            if($chat.tab -eq $s.name){Show-ConsoleState}
        }catch{
            Remove-ConsoleSession $s 'Kunde inte docka terminalen. Kontrollera om den öppnades i ett eget fönster.'
        }
    }
}
function Start-ConsoleSession([switch]$Fresh){
    if($Fresh -and $chat.tab -ne 'Codex'){return}
    if(!$window.IsVisible -or !$chat.open -or $chat.tab -notin 'Codex','Claude','Bash' -or $term.running[$chat.tab]){return}
    $s=@{name=$chat.tab;fresh=[bool]$Fresh;token=[guid]::NewGuid().ToString('N');clock=[Diagnostics.Stopwatch]::StartNew()}
    try {
        Add-Type -AssemblyName WindowsFormsIntegration,System.Windows.Forms
        if(!('E46Console' -as [type])){
            $refs=@([Windows.Forms.Panel].Assembly.Location,"$PSHOME\System.Windows.Forms.Primitives.dll","$PSHOME\System.Drawing.Primitives.dll","$PSHOME\System.ComponentModel.Primitives.dll")
            Add-Type -ReferencedAssemblies $refs -Path "$PSScriptRoot\ConsoleWindow.cs"
        }
        $s.box=[Windows.Forms.Integration.WindowsFormsHost]::new()
        $s.box.Visibility='Collapsed'
        $s.panel=[E46Panel]::new()
        $s.panel.BackColor=[Drawing.Color]::Black
        $s.panel.Tag=$s.name
        $s.panel.Add_SizeChanged({Resize-Console $term.running[$this.Tag]})
        $s.panel.Add_Click({if($this.Tag -eq $chat.tab){Focus-Console}})
        $s.panel.Add_ConsoleClicked({if($this.Tag -eq $chat.tab){Focus-Console}})
        $s.box.Child=$s.panel
        [void]$ui.TerminalSlot.Children.Add($s.box)
        [void]$s.panel.Handle
        $start=[Diagnostics.ProcessStartInfo]::new("$env:WINDIR\System32\conhost.exe")
        $start.UseShellExecute=$true
        $start.WorkingDirectory="$env:WINDIR\System32"
        foreach($part in "$env:WINDIR\System32\wsl.exe",'-d','Ubuntu','--cd',$PSScriptRoot,'--exec','/bin/bash','./terminal.sh',$s.name,$s.token){
            $start.ArgumentList.Add($part)
        }
        if($Fresh){$start.ArgumentList.Add('fresh')}
        $s.launcher=[Diagnostics.Process]::Start($start)
        [void]$s.launcher.Handle
        $term.running[$s.name]=$s
        $term.want=$s
        $term.timer.Start()
        Show-ConsoleState
    }catch{Remove-ConsoleSession $s 'Kunde inte starta terminalen. Kontrollera Ubuntu och appens installation.'}
}
$term.timer.Add_Tick({Update-ConsoleSessions;Update-TerminalFonts;Update-FocusLabel})
$ui.StartTerminal.Add_Click({Start-ConsoleSession})
$ui.FreshCodex.Add_Click({Start-ConsoleSession -Fresh})
function Get-StartingTerminals {
    foreach($s in $term.running.Values){
        if(!$s.h -and !$s.launcher.HasExited){$s.name}
    }
}
function Test-LocalNotes {
    return ($chat.marks.Count -gt 0 -or $ui.Draft.Text.Length -gt 0 -or $term.drafts.Count -gt 0)
}
$window.Add_Closing({
    $closing=$_
    $starting=@(Get-StartingTerminals)
    if($starting.Count){
        $closing.Cancel=$true
        $names=$starting -join ', '
        [void][MessageBox]::Show($window,"$names startar fortfarande. Stäng igen när terminalen har öppnats eller ett fel visas.",'Vänta på terminalen','OK','Information')
        return
    }
    if((Test-LocalNotes) -and [MessageBox]::Show($window,'Anteckningar och textutkast försvinner om du stänger. Vill du fortsätta?','Anteckningar','YesNo','Question','No') -ne 'Yes'){
        $closing.Cancel=$true
        return
    }
    $sessions=@($term.running.Values|Where-Object {$_.h -and !$_.client.HasExited})
    if(!$sessions.Count){return}
    $answer=[MessageBox]::Show($window,'Avsluta terminalerna? Pågående arbete kan avbrytas. Välj Nej för att behålla dem i egna fönster.','WSL i E46modern','YesNoCancel','Question','Cancel')
    if($answer -eq 'Cancel'){$closing.Cancel=$true;return}
    foreach($s in $sessions){
        if($s.client.HasExited){continue}
        if($answer -eq 'No'){
            if(![E46Console]::Release($s.h,$s.client.Id,$s.panel.Handle,$s.style)){$closing.Cancel=$true;return}
            $s.h=$null
            Remove-ConsoleSession $s 'Terminalen fortsätter i eget fönster.'
        }elseif(![E46Console]::Close($s.h,$s.client.Id,$s.panel.Handle)){
            $closing.Cancel=$true;return
        }
    }
})
$window.Add_Closed({$term.timer.Stop()})

. "$PSScriptRoot\Paste.ps1"
