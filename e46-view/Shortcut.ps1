$ErrorActionPreference='Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
$d="$env:LOCALAPPDATA\e46modern\dashboard"
$exe=Join-Path $PSHOME 'pwsh.exe'
if(!(Test-Path -LiteralPath $exe) -or !(Test-Path -LiteralPath "$d\Dashboard.ps1")) {throw 'Install on Windows with PowerShell 7 first.'}
$desktop=[Environment]::GetFolderPath('DesktopDirectory')
$link=Join-Path $desktop 'E46modern.lnk'
$cmd="$env:USERPROFILE\.local\bin\e46-dashboard.cmd"
$command="@echo off"+[Environment]::NewLine+'start "" "' + $exe + '" -NoProfile -NonInteractive -STA -WindowStyle Hidden -File "%LOCALAPPDATA%\e46modern\dashboard\Dashboard.ps1"'+[Environment]::NewLine
if((Test-Path -LiteralPath $cmd) -and [IO.File]::ReadAllText($cmd) -ne $command){throw 'Command already exists'}
$shell=New-Object -ComObject WScript.Shell
$shortcut=$shell.CreateShortcut($link)
if ((Test-Path -LiteralPath $link) -and ($shortcut.TargetPath -ne $exe -or $shortcut.WorkingDirectory -ne $d)){throw 'Shortcut already exists'}
$icon=[Windows.Markup.XamlReader]::Parse('<Border xmlns="http://schemas.microsoft.com/winfx/2006/xaml/presentation" Background="#171B22" CornerRadius="21" Width="128" Height="128"><Path Fill="#FFA354" Data="M18,103 L50,25 H73 L41,103Z M55,103 L87,25 H110 L78,103Z"/></Border>')
$icon.Measure([Windows.Size]::new(128,128))
$icon.Arrange([Windows.Rect]::new(0,0,128,128))
$icon.UpdateLayout()
$bitmap=[Windows.Media.Imaging.RenderTargetBitmap]::new(128,128,96,96,[Windows.Media.PixelFormats]::Pbgra32)
$bitmap.Render($icon)
$png=[Windows.Media.Imaging.PngBitmapEncoder]::new()
$png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
$stream=[IO.MemoryStream]::new()
$png.Save($stream)
$bytes=[byte[]](0,0,1,0,1,0,128,128,0,0,1,0,32,0)+[BitConverter]::GetBytes([int]$stream.Length)+[byte[]](22,0,0,0)+$stream.ToArray()
[IO.File]::WriteAllBytes("$d\E46modern.ico",$bytes)
$shortcut.TargetPath=$exe
$shortcut.WorkingDirectory=$d
$shortcut.Arguments='-NoProfile -NonInteractive -STA -WindowStyle Hidden -File "' + $d + '\Dashboard.ps1"'
$shortcut.Description='E46modern  /  Sparad MS43-diagnostik'
$shortcut.IconLocation="$d\E46modern.ico,0"
$shortcut.Save()
[void][IO.Directory]::CreateDirectory((Split-Path -Parent $cmd))
[IO.File]::WriteAllText($cmd,$command,[Text.Encoding]::ASCII)
