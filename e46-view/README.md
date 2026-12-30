# E46modern för Windows

Den här fristående WPF-vyn ligger bredvid e46modern. Starta **E46modern** på
skrivbordet eller kör `e46-dashboard` i PowerShell. F5 läser om lokala loggar.
Avläsningar visar senaste försöket för varje läge sedan senaste identifiering.
Tider är UTC. Kontrollerna kan komma från olika besök. Motorvärdena på
översikten kommer bara från samma motorkontroll. Verktyg kontrollerar
filernas närvaro. Inget diagnosprogram startas.

Fliken **Tester** kan öppna den separata läsaren för manuell bekräftelse.
Appen använder befintlig Windows-Python
och WSL-läsarens rapportkod efter kontroll mot den lokala SHA-256-listan.
En ändrad läsare kräver en ny granskning av kontrollsummorna.

**Spara CSV** skapar en ny privat fil i rapportmappen först när det aktuella
rapportinnehållet stämmer med det som visades. Dela inte rapporter eller
sessioner. Inga loggar eller privata sökvägar ingår i denna källmapp.

## Version 1.11 – Analys

**Motorrapport** sammanfattar de senaste försöken per läsläge sedan identifieringen.
Klicka på en kod för den svenska beskrivningen och förslag på vad som kan kontrolleras.
Samband på samma cylinder, mellan banker eller på samma kamaxel bygger på samma
avläsning av lagrade fel. Fel kan ha inträffat vid olika tidpunkter. Skuggminnet
visas separat. Ett ofullständigt försök ger okänd status. Endast en tom startpost
med läsarens förväntade fält får visas utan sluttid. Då visas inga värden från
försöket och efterföljande jämförelser av felminnet spärras vid osäker tidsordning.

**Motorvärden** jämför bank 2 med bank 1 och faktisk kamvinkel med börvärde
inom samma ögonblicksbild. Lambdaintegratorer och kamvinklar kräver varvtal.
Spänningsprovet hämtas från senaste försöket och kräver stillastående motor.
Temperaturerna kommer från senaste motorkontrollen. Kontrollera tidsstämplarna.
Värdena är preliminära och kan inte ensamma fastställa orsak eller reparationsbehov.

**Felkodsbok** fungerar offline även utan sessionsloggar. Sök på exempelvis
`18`, `0x12` eller `kamaxel`. Koderna avser MS43. Generiska OBD-koder har en
annan numrering. Nummer och funktionsområden följer den fristående
[MS43-referensen](https://github.com/emdzej/ms43-wiki/blob/aaa1cb20855594ac24f6c693a78a776ee114900c/docs/communication/fault-codes.md).
Beskrivningarna och råden i `Faults.tsv` och `Guide.tsv` är svenska tolkningar.
`Verify.ps1` testar alla 168 koder i båda talbaserna och kontrollerar att
sessionsfilerna förblir oförändrade. `test_snapshot.py` använder syntetiska loggar.

## Version 1.10 – Tester

**Utan bil** läser sparade rapporter om motorn, batterispänningen och
skuggformatet. **Följ upp kod 18** och **Jämför ZUSB** öppnar de befintliga
verkstadsvyerna. **Självtest av läsaren** kontrollerar läsarfilerna, de
28 Python-filerna i det låsta pyserial-paketet och de fasta frågeramarna.
Ingen av dessa knappar använder kabeln.

**Vid bilen** är för den mänskliga operatören. Följ läsarguiden och
kabelchecklistan i e46modern. Sparad första identifiering krävs i appen.
Den första identifieringen görs separat enligt guiden.

1. Välj **Sök USB-kabel** och välj själv den verifierade porten. Sökningen
   listar FTDI-kandidater utan att öppna en port. Gör om valet vid nytt besök,
   omkoppling eller kabelbyte. Återanvänd aldrig en äldre motorkontroll.
2. Börja med **Motorkontroll** med tändningen av. Följ läsarens anvisningar
   i det separata Windows-fönstret. Bara operatören skriver bekräftelsen.
   Läsaren kontrollerar kabeln före och efter bekräftelsen. Låt samma kabel
   sitta kvar. Stäng av tändningen efter varje prov.
3. Läs resultatet och tryck Enter för att återgå till appen. Jämför
   spänningen med ett oberoende instrument och granska temperaturer, varvtal
   och hastighet före kryssrutan. Välj sedan **en** avläsning i taget.
   Testa först med motorn av. Avbryt vid fel eller orimliga värden och
   utred orsaken offline. Upprepa aldrig en avvisad skuggläsning.
4. Appen läser om loggarna när läsarfönstret avslutas. **Visa senaste
   resultatet** öppnar den aktuella avläsningen. En ZUSB-kandidat och en
   RON-faktor är preliminära och avgör varken uppdateringsmål eller oktantal.

Läsaren körs i en egen Windows-konsol med isolerad Python. Inget skickas via
AI-terminalerna. Appens läsarfönster delar ett lokalt fillås. Övriga
diagnosprogram måste stängas separat. Appen sparar inget portval på disk.
Kabeln matchas vid start med port, USB-id, serienummer och USB-plats om
tillgänglig. Identiska adaptrar kan inte alltid särskiljas. Det går inte att
verifiera att samma kabel sitter i samma fordon med en USB-kontroll.

## Lokal installation och verifiering

Följ [installationsguiden](../README.md) för båda projektmapparna.

## Historik i version 1.1

Historik visar DME-spänning, lagrade koder, temperaturer vid motorkontroll,
RON-faktor och en förteckning över försök. Tiderna är UTC. Grafen har ett
steg per försök och tabellen visar nyaste försöket först. Ringar markerar
ett validerat motorprov i en avläsning som inte slutfördes. Saknas ett
validerat prov visas ingen punkt. Spänningen säger inget säkert om
batteriets laddningsgrad eller startreserv.

Vyn visar högst tre identifieringsperioder och upp till 40 försök per
period. Vid gränsen för antal försök utelämnas även alla äldre perioder.
Olika perioder med matchande styrdonsindex kan avse olika bilar. Kontrollera
tidpunkterna för åtgärder separat. Historiken utelämnar en ogiltig period och
stannar där. Översikten och CSV-exporten använder fortfarande bara det
senaste försöket per läge efter senaste identifieringen.

## Version 1.2

Historik visar nu temperaturer även från inledande motorkontroller i
andra läslägen med motorn av. Tre validerade temperaturer krävs per prov.
Vid ett senare avbrott markeras ett giltigt prov med ringar. Uppgifter
saknas om en kontroll inte kunde verifieras. Värden med olika belastning
och temperatur är inte direkt jämförbara.

Bränsleadaptioner och VANOS hämtar enbart avslutade snapshot-avläsningar.
Varje jämförelse gäller ett tillfälle. För bankerna visas bank 2 minus
bank 1, i millisekunder eller procentenheter. För kamaxlarna visas
faktiskt värde minus börvärde, med tecken i vevaxelgrader.
Lambdaintegratorer och kamaxelvinklar utelämnas vid noll varv.
Fälten är preliminära och har bara testats med simulerade svar.

Garage har en lokal servicehistorik. Datum avser lokal kalenderdag, utan
antagande om när en diagnoslogg skapades. Mätarställning anges i km och är
valfri. Bekräfta först efter att ha kontrollerat uppgifterna. Varje åtgärd
får en egen fil per datum. Ett försök att spara en likadan post avvisas.
Uppgifterna finns under %LOCALAPPDATA%\e46modern\garage, separat från
loggarna.
Behåll mappen privat vid byte av dator. Appkoden innehåller inga loggfiler.

Kalkylen använder literpris för 98 gånger förbrukning på 98 delat med
literpris för 95. Resultatet visar förbrukningen på 95 vid lika kostnad.
Ange även förbrukning på 95 för att räkna på egna scenarier.
Pris och beräkning lagras inte. Ett eget referensvärde för 98 kan
läsas från reference98.txt i den lokala garagemappen. Det är redigerbart
i kalkylen. Beräkningen ger ingen rekommendation om bilens bränslekrav.

Verify.ps1 testar också felaktiga fält, enheter och differenser, en
tillfällig servicejournal samt 95/98-kalkylen.

## Version 1.3 – Verkstad

Inför besöket visar det senaste försöket per läge efter aktuell identifiering.
Tider är UTC. Vyn kan inte skicka kommandon. Behåll originalrapporter privat.

Följ upp kod 18 använder två separata jämförelser.

- Den ursprungliga läsningen identifieras med dess exakta UTC-tid i den privata
  filen %LOCALAPPDATA%\e46modern\fault-reference.txt, i samma tidsformat som
  loggarnas filnamn. Filen innehåller endast en tid och läses aldrig som en sökväg.
  Det måste finnas exakt en motsvarande verifierad läsning med en enda post,
  kod 18. Uppföljningen kan jämföra den med en senare läsning i den senaste
  perioden. Den kräver att referensen fortfarande finns i den validerade
  historiken. Kontrollera bil och tidsordning.
- Listorna över gemensamma och olika koder använder bara två slutförda
  felkodsförsök i följd i den senaste perioden. Ingen misslyckad läsning
  hoppas över. Dubletter räknas en gång i listorna. Skuggminnet hålls separat.

Saknas referensen vid datorbyte ska den ursprungliga filen bevaras lokalt
tillsammans med sessionerna. Programmet väljer aldrig en annan referens
automatiskt. Tidsmarkören intygar varken filintegritet eller fordonsidentitet.

Kontrollera ZUSB jämför sju siffror från en oberoende DME-rapport med den
preliminära kandidaten. Jämförelsen sparas inte. En träff säger inget om
möjliga programuppdateringar. Använd inte grundnumret eller UIF-programnumret
som ZUSB. Skuggminnets status anger om ett okänt svar sparades för lokal analys.

## Version 1.9 – Lack, instrument och terminaltypsnitt

På **Översikt** finns ett lackprov bredvid modellåret. Välj en av tio
nyanser för bilen och listen under huvudmenyn. Silvergrå är startvärdet.
Färgen är en illustration. Mätvärden och tider kommer från sparade loggar.
När du delar fönstret med WSL ordnas mätarna om efter tillgängligt utrymme.

Välj **WSL → Aa** vid utkastfältet för att ändra typsnitt eller storlek
(14–24 px) i Codex, Claude och Bash. Alla tre delar inställningen. För
symboler som ⏺, ⎿ och ⠋ rekommenderas Iosevka Term. Vissa emoji och
kombinationstecken kan saknas i den klassiska Windows-konsolen.

Appen visar de installerade alternativen bland IosevkaTerm NFM,
DejaVuSansM Nerd Font Mono, Cascadia Mono och Consolas. Vid flytt till en
ny dator kan de två första installeras för aktuell användare från
[Nerd Fonts 3.5.1](https://github.com/ryanoasis/nerd-fonts/releases/tag/v3.5.1).
Välj NerdFontMono-Regular i respektive arkiv. Kontrollerade SHA-256 för
tidigare kontrollerade arkiv följer nedan.

| Arkiv | SHA-256 |
| --- | --- |
| IosevkaTerm.tar.xz | `054a4a369cdcc5d57e9bc91ea56dfefd66c71c253dcb0c0d7b72c0810373da26` |
| DejaVuSansMono.zip | `45d26b54728e01a665de4a1899ec146c79ea0752f6a0b09e1335e49187d04652` |

Valen sparas i `dashboard-paint.txt` och `terminal-font.txt` under
`%LOCALAPPDATA%\e46modern`. En kortlivad hjälpprocess kontrollerar
konsolfönstrets identitet och ändrar typsnittet i respektive konsol.
Windows standardtypsnitt och ordinarie terminalprofil behålls.

## Version 1.8 – Skriva i terminalen

När **Aktiv** lyser grönt går tangenttryckningarna till terminalen. Klicka
i terminalen, välj **Fokusera** eller tryck F6 från appen för att återgå
till direkt inmatning. När du går tillbaka till fönstret får den valda
terminalen tillbaka fokus om du senast arbetade i den.

Du kan även skriva i utkastfältet under terminalen. **Infoga** lägger
texten vid terminalens markör. Kontrollera texten innan du själv trycker
Enter i terminalen. Varje flik håller sitt eget utkast i minnet. Utkasten
försvinner när appen stängs. Ange inga lösenord i utkastfältet.

Vid test av en ny version, kontrollera även med tillfälliga terminaler
att en bokstav når rätt flik efter fönsterbyte, minimering och klick i
terminalen. Kontrollera att text i ett valt formulärfält stannar där och
att Infoga inte lägger till Enter.

## Version 1.7 – Claude och länkad Codex-tråd

Öppna **WSL** och välj **Claude** för Claude Code eller **Codex** för Codex CLI.
Varje flik håller kvar en egen terminal medan du byter vy. Det går att ha båda
öppna samtidigt. De har tillgång till samma projektmapp och kan ändra samma
filer. Låt en av dem redigera åt gången. Ingen automatisk meddelandedelning
eller bakgrundskörning mellan assistenterna har aktiverats.

Codex kan återuppta en tidigare tråd om du själv lägger till en lokal länk.
Den privata filen ~/.local/state/e46-view/codex-thread i Ubuntu innehåller
bara trådens UUID. Innehållet följer inte med Git. Utan den filen startar
Codex som vanligt. Vid avbrott kan du välja **Starta ny Codex-session**
utan att ändra länken. En ny tråd behöver länkas separat för att vara den
som öppnas vid nästa start. Om du vill sluta återöppna tråden automatiskt
kan du byta namn på filen i Ubuntu. Redan öppna terminaler påverkas inte.

När en terminal håller på att öppnas ber appen dig vänta med att stänga
fönstret. Om anteckningar eller utkast finns får du en varning före stängning.

## Klistra in i terminalen

I **Codex** eller **Claude**, kopiera text eller en bild och tryck **Klistra in** i
panelen. Du kan lägga till både text och en bild i samma utkast. Kontrollera
att bildmarkeringen syns och att texten stämmer innan du själv trycker Enter.
Windows-konsolen kan fånga Ctrl + V när fokus är inne i terminalen. Knappen
fungerar även i brett läge. Den läser urklippet först när du använder den.

- Text kan innehålla svenska tecken och flera rader i båda chattarna. Gränsen är
  7 000 tecken per inklistring. Bash tar en rad text åt gången.
- I båda chattarna kan du klistra in en skärmbild eller en kopierad lokal PNG-, JPEG-
  eller BMP-fil. En bild åt gången, högst 16 megapixel och 16 MB som PNG.
  En kopia med enbart bildpunkter sparas i en privat temporär katalog i
  Ubuntu. Den rensas vid normalt avslut av respektive terminal. Ett abrupt avbrott kan
  lämna kvar filer. Varje verktyg har egen historik.
- Terminalen tar emot innehållet som inklistrad text eller en bildsökväg.
  Använd funktionen vid inmatningsprompten. Inget Enter skickas av appen.
  Dela aldrig privata loggar, bilens identifierare eller inloggningsuppgifter.

## Ubuntu i panelen

**WSL** nere till höger öppnar riktiga Codex CLI i Ubuntu, i projektmappen
e46modern. **Bash** öppnar ett separat interaktivt skal i samma projekt.
Flikarna använder datorns befintliga installationer. Starta en ny
terminal med **Starta igen** efter att en session avslutats.

- Klicka i terminalen och skriv precis som vanligt. Codex har egen historik,
  inloggning och behörighetsdialoger. Använd
  /resume för en tidigare sparad Codex-konversation om den är tillgänglig.
- **Bredda** ger terminalen hela arbetsytan. **Dela** visar bilen igen.
  **Dölj WSL** och flikbyten lämnar sessionerna igång. När du stänger appen
  kan du avsluta dem, låta dem fortsätta i egna fönster eller avbryta.
- **Peka** markerar ett område. **Kopiera rubrik** ersätter urklippets text
  med en fast rubrik. Du klistrar själv in den i terminalen.
  **Anteckna** behåller lokala kommentarer tills de rensas eller appen
  stängs. Numrerade markeringar länkar till den senaste anteckningen.
- Terminalerna ger vanliga verktygsbehörigheter. Codex kan använda filer och
  köra kommandon enligt din konfiguration och projektets instruktioner.
  Appen bifogar inga mätvärden eller loggar automatiskt.
  Dela aldrig privata loggar, identifierare eller inloggningsuppgifter.
  Behåll reglerna i AGENTS.md. All fordonskommunikation hanteras manuellt
  med godkända verktyg i Windows.

Installationsskriptet sparar de lokala sökvägarna till Codex, Claude och projektet
i codex-path.txt, claude-path.txt och project-path.txt. Kör om installationen när någon av dessa flyttas.
Windows inbyggda conhost och WindowsFormsHost används för varje flik.
När en terminal startar kan ett separat fönster synas en kort stund.
Om dockningen misslyckas, kontrollera först om terminalen redan finns
i ett eget fönster. Installationen ändrar inte Windows standardterminal.

Verify.ps1 testar gränssnittet utan att starta terminaler. Kontrollera
dessutom i en separat testinstans att alla tre terminaler tar fokus, att en
storleksändring märks i Ubuntu och att processerna är desamma efter ett
flikbyte. Bekräfta att Nej vid stängning ger fristående fönster. Använd
bara tillfälliga testsessioner för att testa avslut.

## Tankjournal i Garage

Ange mätarställning i km, oktantal, antal liter, literpris och om tanken
blev full. Den första hela tanken är startpunkten. Därefter räknas pris och
volym för alla påfyllningar fram till och med nästa hela tank. Förbrukning
och kostnad per svensk mil baseras på total körsträcka i respektive grupp.
Priset gäller återfyllningen. Körförhållanden och bränsle som fanns kvar i
tanken påverkar jämförelsen.

Markera en lucka på första kvittot efter en missad tankning. Då behövs
en ny full tank som startpunkt. En period med oktanbyte och den första
hela perioden efter bytet hålls utanför jämförelsen. Senaste tankningen kan
rättas med en ny journalpost. Behåll hela den privata mappen
%LOCALAPPDATA%\e46modern\garage\fuel vid datorbyte.
