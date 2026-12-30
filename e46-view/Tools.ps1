# Fixed inventory. File presence is neither licence nor integrity verification.
function Get-Inventory {
    $portable="$base\portable"
    $specs=@(
        @('MS43-läsaren','Sparade avläsningar','Visar identifiering, versioner, felminne och motordata från de egna loggarna.','Läs om loggar efter din manuella avläsning. Instrumentpanelen har ingen anslutning till bilen.',"$tools\e46_ms43.py"),
        @('Klemme15','Endast simulering','Övar felsökning av flera styrenheter på en virtuell E46. Simulerade fel hör inte till din bil.','Endast för separat simulering. Undvik verklig anslutning och experimentella funktioner.',"$portable\Klemme15-v0.99.59-win-x64\cli\klemme15.exe"),
        @('TunerPro RT','För senare analys','Visar kalibreringstabeller och kan tolka loggar med rätt definitioner.','Vi saknar verifierade definitioner för din bil. Ingen anslutning eller redigering behövs för att följa upp felkod 18.',(Join-Path ([Environment]::GetFolderPath('ProgramFilesX86')) 'TunerPro RT v6\TunerPro.exe')),
        @('MS4X Flasher','Håll stängt','Kan läsa och skriva DME-minne. Kräver separat licens.','Ingår inte i avläsningarna. Verktyget avgör inte vilken fabriksuppdatering som passar bilen.',"$env:ProgramFiles\MS4x Flasher\MS4x Flasher.exe"),
        @('INPA','Utanför projektet','BMW-diagnostik för felminne, mätvärden och tester av komponenter. Ingår i BMW Standard Tools.','Installationspaketets ursprung och rätten att använda tillhörande BMW-filer är inte verifierade. Låt det vara stängt.','C:\EC-APPS\INPA\BIN\INPALOAD.exe'),
        @('EDIABAS','Utanför projektet','Kommunikationslager för BMW-program. Vår läsare använder egen DS2-kommunikation.','Ingen ändring av drivrutiner, port eller konfiguration behövs för dashboarden.','C:\EDIABAS\Bin\ediabas.ini'),
        @('Tool32','Håll stängt','Kör enskilda jobb mot BMW-styrenheter. Ett jobb kan ändra bilens tillstånd.','Ingår inte i våra godkända läsningar.','C:\EDIABAS\Bin\Tool32.exe'),
        @('NCS Expert','Håll stängt','Används för att läsa och ändra kodning av styrenheter.','Kodning ingår inte i diagnostiken.','C:\NCSEXPER\BIN\NCSEXPER.exe'),
        @('WinKFP','Håll stängt','BMW-verktyg för programmering av styrenheter.','Bekräfta först ZUSB separat. Ingen programmering eller installation av BMW-data ingår.','C:\EC-APPS\NFS\BIN\winkfpt.exe'),
        @('RomRaider','Håll stängt','Separat redigerare och loggningsverktyg.','Kontrollera beroenden och definitioner separat.',"$portable\RomRaider\RomRaider.jar"),
        @('Dr Gini','Öppna inte','Ingår inte i projektet. Kontrollera ursprung och säkerhetsvarningar.','Återställ inte filen och öppna inte kopior från installationsarkiv.','C:\EDIABAS\Bin\Dr Gini.exe')
    )
    foreach($spec in $specs){
        $found=Test-Path -LiteralPath $spec[4] -PathType Leaf -ErrorAction SilentlyContinue
        $presence=if($spec[0] -eq 'Dr Gini'){if($found){'Filen hittades'}else{'Filen hittades inte'}}elseif($found){'Finns på datorn'}else{'Hittades inte i väntad mapp'}
        [pscustomobject]@{label=$spec[0];policy=$spec[1];role=$spec[2];action=$spec[3];presence=$presence}
    }
}
