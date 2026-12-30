using namespace System.Windows
using namespace System.Windows.Media
using namespace System.Windows.Media.Imaging

function Convert-PasteText([string]$text,$tab){
    if($text.Length -lt 1 -or $text.Length -gt 7000){throw 'Length'}
    $text=$text.Replace([string][char]13+[char]10,[string][char]10).Replace([char]13,[char]10)
    if($tab -eq 'Bash'){
        $text=$text.TrimEnd([char]10)
        if(!$text -or $text.Contains([char]10)){throw 'Multiple'}
    }
    if($text -match '[\x00-\x08\x0b-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]'){throw 'Controls'}
    [void][Text.UTF8Encoding]::new($false,$true).GetByteCount($text)
    $text=$text.Replace([string][char]9,'    ')
    if($text.Length -gt 7000){throw 'Length'}
    return $text
}
function Convert-PasteImage([BitmapSource]$image){
    if(!$image -or $image.PixelWidth -gt 8192 -or $image.PixelHeight -gt 8192 -or
       ([long]$image.PixelWidth*$image.PixelHeight) -gt 16000000){throw 'ImageSize'}
    # Copy pixels into a new frame without carrying embedded metadata.
    $source=[FormatConvertedBitmap]::new($image,[PixelFormats]::Bgra32,$null,0)
    $stride=$source.PixelWidth*4
    $pixels=[byte[]]::new($stride*$source.PixelHeight)
    $source.CopyPixels($pixels,$stride,0)
    $clean=[BitmapSource]::Create($source.PixelWidth,$source.PixelHeight,96,96,[PixelFormats]::Bgra32,$null,$pixels,$stride)
    $encoder=[PngBitmapEncoder]::new()
    $encoder.Frames.Add([BitmapFrame]::Create($clean))
    $stream=[IO.MemoryStream]::new()
    try{
        $encoder.Save($stream)
        if($stream.Length -gt 16MB){throw 'ImageSize'}
        return ,$stream.ToArray()
    }finally{$stream.Dispose()}
}
function Get-PasteItem($data,$tab){
    if(!$data -or $tab -notin 'Codex','Claude','Bash'){throw 'Format'}
    if($data.GetDataPresent([DataFormats]::FileDrop)){
        $files=$data.GetData([DataFormats]::FileDrop)
        if($tab -notin 'Codex','Claude' -or $files.Count -ne 1 -or $files[0] -notmatch '^[A-Za-z]:\\.+\.(png|jpe?g|bmp)$'){throw 'Format'}
        $file=Get-Item -LiteralPath $files[0] -Force
        if($file.Length -gt 20MB -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint)){throw 'ImageSize'}
        $inputStream=[IO.File]::OpenRead($file.FullName)
        try{
            $frame=[BitmapFrame]::Create($inputStream,[BitmapCreateOptions]::IgnoreColorProfile,[BitmapCacheOption]::OnDemand)
            return @{image=(Convert-PasteImage $frame)}
        }finally{$inputStream.Dispose()}
    }
    if($data.GetDataPresent([DataFormats]::UnicodeText)){
        $value=$data.GetData([DataFormats]::UnicodeText)
        if($value -is [string] -and $value.Length){return @{text=(Convert-PasteText $value $tab)}}
    }
    if($tab -in 'Codex','Claude' -and $data.GetDataPresent('PNG',$false)){
        $stream=$data.GetData('PNG',$false)
        if($stream -is [IO.MemoryStream] -and $stream.Length -le 20MB){
            $stream.Position=0
            $frame=[BitmapFrame]::Create($stream,[BitmapCreateOptions]::IgnoreColorProfile,[BitmapCacheOption]::OnDemand)
            return @{image=(Convert-PasteImage $frame)}
        }
    }
    if($tab -in 'Codex','Claude' -and $data.GetDataPresent([DataFormats]::Bitmap)){
        $source=$data.GetData([DataFormats]::Bitmap)
        if($source -isnot [BitmapSource]){throw 'Format'}
        return @{image=(Convert-PasteImage $source)}
    }
    throw 'Format'
}
function Save-PasteImage($token,[byte[]]$bytes){
    if($token -cnotmatch '\A[a-f0-9]{32}\z'){throw 'Invalid'}
    $start=[Diagnostics.ProcessStartInfo]::new("$env:WINDIR\System32\wsl.exe")
    $start.UseShellExecute=$false
    $start.CreateNoWindow=$true
    $start.RedirectStandardInput=$start.RedirectStandardOutput=$start.RedirectStandardError=$true
    foreach($part in '-d','Ubuntu','--cd',$PSScriptRoot,'--exec','/usr/bin/python3','-I','-B','-S','paste_image.py',$token){
        $start.ArgumentList.Add($part)
    }
    $p=[Diagnostics.Process]::Start($start)
    try{
        $out=$p.StandardOutput.ReadToEndAsync()
        $err=$p.StandardError.ReadToEndAsync()
        $inputPipe=$p.StandardInput.BaseStream
        if(!$inputPipe.WriteAsync($bytes,0,$bytes.Length).Wait(6000)){throw 'ImageWrite'}
        $inputPipe.Close()
        if(!$p.WaitForExit(3000) -or $p.ExitCode -ne 0 -or !$out.Wait(1000)){throw 'ImageWrite'}
        $path=$out.Result.Trim()
        if($path -cnotmatch ("\A/tmp/e46-clip-"+$token+"/paste-[a-z0-9_]+\.png\z")){throw 'ImageWrite'}
        return $path
    }finally{
        if(!$p.HasExited){$p.Kill()}
        $p.Dispose()
    }
}
function Send-PasteItem($session,$item){
    $root=[Interop.WindowInteropHelper]::new($window).Handle
    $target=$session.panel.Handle
    $text=$item.text
    if($item.image){
        if($session.name -notin 'Codex','Claude'){throw 'Format'}
        $text=Save-PasteImage $session.token $item.image
    }
    if(!$chat.open -or $term.running[$chat.tab] -ne $session -or $session.client.HasExited -or
       $session.launcher.HasExited -or ![E46Console]::Paste($session.h,$session.client.Id,$target,$root,$text)){throw 'Focus'}
    Focus-Console
    $ui.ChatStatus.Text=if($item.image){'Kontrollera att bilden bifogats. Skicka aldrig privata fordonsuppgifter.'}else{'Kontrollera texten i terminalen innan du trycker Enter.'}
}
function Invoke-TerminalPaste {
    $s=$term.running[$chat.tab]
    if(!$s.h -or !$chat.open -or !$window.IsActive){return}
    try{
        $root=[Interop.WindowInteropHelper]::new($window).Handle
        if($s.client.HasExited -or ![E46Console]::Active($s.h,$s.client.Id,$s.panel.Handle,$root)){throw 'Focus'}
        $item=Get-PasteItem ([Clipboard]::GetDataObject()) $chat.tab
        Send-PasteItem $s $item
    }catch{
        $ui.ChatStatus.Text=switch($_.Exception.Message){
            'Length' {'Klistra in högst 7 000 tecken åt gången.'}
            'Multiple' {'Bash tar en rad åt gången.'}
            'Controls' {'Texten innehåller styrtecken. Kopiera vanlig text.'}
            'ImageSize' {'Välj en mindre bild. Högst 16 megapixel och 16 MB som PNG.'}
            'ImageWrite' {'Bilden kunde inte sparas i Ubuntu.'}
            'Focus' {'Klicka i terminalen och kontrollera utkastet innan du försöker igen.'}
            'Format' {'Kopiera text eller en bild. Bilder fungerar i Codex och Claude.'}
            default {'Kunde inte klistra in. Kontrollera urklippet och terminalen.'}
        }
    }
}
$ui.Paste.Add_Click({Invoke-TerminalPaste})
$ui.ChatPane.Add_PreviewKeyDown({
    if(!$ui.TypeHere.IsKeyboardFocusWithin -and $chat.tab -ne 'Notes' -and $_.Key -eq 'V' -and [Input.Keyboard]::Modifiers -eq 'Control'){
        $_.Handled=$true
        if(!$_.IsRepeat){Invoke-TerminalPaste}
    }
})

$ui.TypeHere.Add_TextChanged({
    $value=$ui.TypeHere.Text
    if($value.Length){$term.drafts[$chat.tab]=$value}else{$term.drafts.Remove($chat.tab)}
    $ui.InsertText.IsEnabled=$value.Length -gt 0
    $ui.TypeHint.Visibility=if($value.Length){'Collapsed'}else{'Visible'}
})
$ui.InsertText.Add_Click({
    $session=$term.running[$chat.tab]
    if(!$session.h -or !$ui.TypeHere.Text.Length){return}
    try{
        $text=Convert-PasteText $ui.TypeHere.Text $chat.tab
        Send-PasteItem $session @{text=$text}
        $ui.TypeHere.Clear()
    }catch{
        $ui.ChatStatus.Text=switch($_.Exception.Message){
            'Multiple' {'Bash tar en rad åt gången.'}
            'Length' {'Infoga högst 7 000 tecken åt gången.'}
            'Controls' {'Utkastet innehåller styrtecken.'}
            default {'Utkastet är kvar. Kontrollera terminalen innan du försöker igen.'}
        }
    }
})
