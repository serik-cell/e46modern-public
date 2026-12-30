using namespace System.Windows.Controls
using namespace System.Windows.Media

$ui.FontChoice=$window.FindName('FontChoice')
$fontOptions=[ordered]@{
    'IosevkaTerm NFM'='Iosevka Term · symboler'
    'DejaVuSansM Nerd Font Mono'='DejaVu Sans Mono · symboler'
    'Cascadia Mono'='Cascadia Mono'
    'Consolas'='Consolas'
}
$installed=[Fonts]::SystemFontFamilies.Source
$available=@($fontOptions.Keys | Where-Object {$_ -in $installed})
$fontSizes=14,16,18,20,22,24
$fontPref=@{path="$base\terminal-font.txt";face=$available[0];size=18}
try{
    $saved=[IO.File]::ReadAllLines($fontPref.path)
    if($saved.Count -eq 2 -and $saved[0] -cin $available -and $saved[1] -in $fontSizes){
        $fontPref.face=$saved[0]
        $fontPref.size=[int]$saved[1]
    }
}catch{} # Missing or unreadable preferences use the first available face.

function Update-FontMenu {
    foreach($item in $ui.FontChoice.ContextMenu.Items){
        if($item -is [MenuItem]){$item.IsChecked=$item.Tag -in $fontPref.face,$fontPref.size}
    }
    $ui.FontChoice.ToolTip="Terminaler · $($fontPref.face) · $($fontPref.size) px"
    $ui.TypeHere.FontFamily="$($fontPref.face), Segoe UI Symbol, Segoe UI Emoji, Consolas"
}
function Select-TerminalFont($choice){
    if($choice -cin $available){$fontPref.face=$choice}
    elseif($choice -in $fontSizes){$fontPref.size=[int]$choice}
    else{return}
    Update-FontMenu
    try{[IO.File]::WriteAllLines($fontPref.path,[string[]]@($fontPref.face,$fontPref.size))}
    catch{$ui.ChatStatus.Text='Kunde inte spara typsnittet. Valet gäller tills du stänger appen.'}
    foreach($session in $term.running.Values){$session.fontApplied=$null}
    Focus-Console
}
$fontMenu=[ContextMenu]::new()
foreach($choice in ($available+@('divider')+$fontSizes)){
    if($choice -eq 'divider'){[void]$fontMenu.Items.Add([Separator]::new());continue}
    $item=[MenuItem]::new()
    $item.Tag=$choice
    $item.Header=if($choice -is [int]){"$choice px"}else{$fontOptions[$choice]}
    $item.Add_Click({Select-TerminalFont $this.Tag})
    [void]$fontMenu.Items.Add($item)
}
$ui.FontChoice.ContextMenu=$fontMenu
$ui.FontChoice.Add_Click({
    $this.ContextMenu.PlacementTarget=$this
    $this.ContextMenu.Placement='Top'
    $this.ContextMenu.IsOpen=$true
})
Update-FontMenu

# Keep WPF responsive while a short-lived font helper talks to each conhost.
function Update-TerminalFonts {
    $desired="$($fontPref.face)|$($fontPref.size)"
    foreach($s in $term.running.Values){
        if(!$s.h -or $s.client.HasExited){continue}
        try{
            if($s.fontJob){
                if(!$s.fontJob.HasExited){
                    if($s.fontClock.Elapsed.TotalSeconds -lt 10){continue}
                    $s.fontJob.Kill()
                    throw 'Timeout'
                }
                $code=$s.fontJob.ExitCode
                $s.fontJob.Dispose()
                $s.fontJob=$null
                if($code -ne 0){throw 'Font'}
                Resize-Console $s
            }
            if($s.fontApplied -eq $desired){continue}
            if(![E46Console]::Matches($s.h,$s.client.Id,$s.panel.Handle)){continue}
            $start=[Diagnostics.ProcessStartInfo]::new("$PSHOME\pwsh.exe")
            $start.UseShellExecute=$false
            $start.CreateNoWindow=$true
            $start.RedirectStandardInput=$true
            foreach($part in '-NoProfile','-NonInteractive','-File',"$PSScriptRoot\ConsoleFont.ps1",$s.client.Id,$s.h.ToInt64(),$fontPref.face,$fontPref.size){
                $start.ArgumentList.Add([string]$part)
            }
            $s.fontApplied=$desired
            $s.fontClock=[Diagnostics.Stopwatch]::StartNew()
            $s.fontJob=[Diagnostics.Process]::Start($start)
            $s.fontJob.StandardInput.Close()
        }catch{
            if($s.fontJob){$s.fontJob.Dispose();$s.fontJob=$null}
            $s.fontApplied=$desired
            $ui.ChatStatus.Text="Kunde inte ändra teckensnitt i $($s.name). Välj ett annat via Aa."
        }
    }
}
