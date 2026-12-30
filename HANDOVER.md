# Till agenten som tar över på macOS · BMW 320i

**Första leverans:** bygg en lokal svensk vy som fungerar utan kabel och visar
ett tydligt märkt syntetiskt exempel, en tom historik och en sökbar felkodsbok.
Börja med testerna nedan. Gör portningen på en lokal gren, bevara Windows-stödet
och rapportera vad du faktiskt har verifierat på Macen.

Läs [projektreglerna](AGENTS.md) och [läsarens regler](e46modern/AGENTS.md).
Den här kopian innehåller en Windows-app för en E46 330i och ett experimentellt
MS43-verktyg. **macOS och den aktuella 320i:n är oprövade.** En fungerande
demo räcker för den första leveransen. All fordonskommunikation förblir spärrad.

## 1. Börja offline

Håll kabeln frånkopplad. Kontrollera macOS-version, processorarkitektur, Git
och uv med `sw_vers -productVersion`, `uname -m`, `git --version` och
`uv --version`. Följ [Astrals installationsguide](https://docs.astral.sh/uv/getting-started/installation/)
om uv saknas. Kontrollera `git status --short --branch` och bevara lokalt arbete.
Kör följande från repots rot i en ny terminal. TMPDIR får en fysisk sökväg för
att testerna ska kunna kontrollera sökvägar även när tempmappen har ett alias.

~~~sh
cd e46modern
export TMPDIR="$(cd "${TMPDIR:-/tmp}" && pwd -P)"
uv sync --locked --python 3.14
uv run --locked python -V
uv run --locked pytest -q
uv run --locked ruff check . ../e46-view
uv run --locked ruff format --check . ../e46-view
uv run --locked pyright
PYTHONPATH="$PWD:$PWD/windows/tools:$PWD/src" uv run --locked pytest -q ../e46-view
~~~

Referens från en ren klon i Ubuntu WSL med Python 3.14.4 är 118 tester och
331 deltester för läsaren samt 24 tester och 25 deltester för dashboarden.
Ruff och Pyright för läsaren gick igenom. Dokumentera avvikelser på macOS.
Vid fel i `test_terminal.py`, isolera det från rapporttesterna. Filen testar en
Bash-startare med attrapper. Ett godkänt resultat säger inget om WSL på Mac.

Hoppa över Windows-installationen i README, inklusive `install.sh`,
`Setup-Reader.cmd`, `Shortcut.ps1` och `Verify.ps1`. De hör till Windows.
Installera inga drivrutiner för att få offlinevyn att fungera.

## 2. Ta reda på vilken 320i det gäller

Be ägaren bekräfta generation, kaross, tillverkningsmånad och år, marknad,
motorkod, växellåda och eventuellt motor- eller styrdonsbyte. Använd redan
tillgängliga fordonsuppgifter. Be vid behov om enbart DME-familj och
BMW-grundnummer från en befintlig verkstadsrapport. Begär aldrig VIN,
serienummer, hela rapporter eller bilder med personuppgifter.

BMW beskriver både M52TÜ och M54 för [E46 320i sedan](https://www.bmwgroup-classic.com/en/models/bmw-classics/product-description-page.ad-94-1.bmw-320i-e46.html)
och [E46 320i Touring](https://www.bmwgroup-classic.com/en/models/bmw-classics/product-description-page.ad-1018-1.bmw-320i-touring-e46.html).
Modellnamnet räcker därför inte för att välja protokoll eller styrdon.
Använd byggdatum och motor som ledtrådar. Bekräfta styrdonet separat.

| Tillgängligt underlag | Vad agenten kan göra |
|---|---|
| Endast 320i, eller okänd generation eller DME | Visa en neutral 320i-profil med okända fält. Begränsa arbetet till demo, garage och offlinefunktioner. |
| Annan DME, exempelvis MS42 | Håll MS43-avkodaren och dess kodtabell åtskilda från bilens data. En egen avkodare kräver separat dokumentation och syntetiska tester. |
| MS43 men okänt eller annat grundnummer | Behåll avvisningen i [identification()](e46modern/windows/tools/ms43_reads.py). Samla oberoende dokumentation om variantens fält och längder. |
| MS43 med grundnummer `7511570` | Den befintliga kontrollen kan passa. Övriga IDENT-fält, datalayout, kabel och plattform behöver fortfarande verifieras. |

`7511570` är ett grundnummer. ZUSB, programversion och kalibrering är
egna fält. Ändra aldrig ett sparat svar eller hårdkodat nummer för att få
en avläsning att accepteras. För aldrig över 330i:ns antaganden om kontakt,
bryggning, kabel eller växellåda till en 320i. Windows-checklistan gäller
en specifik konfiguration och är ingen godkänd procedur för den här bilen.

## 3. Porta i små steg

1. **Bygg ett syntetiskt exempel.** Följ [test_snapshot.py](e46-view/test_snapshot.py)
   och [test_baseline.py](e46modern/tests/test_baseline.py). Använd tillfälliga
   kataloger och testdubblar. Börja med [snapshot()](e46-view/snapshot.py),
   [historiken](e46-view/history_view.py) och [motorrapporten](e46-view/motor_report.py).
   Behåll valideringen i [baseline](e46modern/windows/tools/e46_baseline.py)
   och [workshop_rows()](e46modern/windows/tools/e46_workshop.py).
   Skicka bara redan validerade visningsfält till gränssnittet.
2. **Skilj plattformsberoenden från datamodellen.** Ersätt beroendet av
   `LOCALAPPDATA` och `tools.txt` i Mac-adaptern med en uttrycklig lokal
   datakatalog och importer från projektet. Använd exempelvis
   [Application Support](https://developer.apple.com/documentation/foundation/url/applicationsupportdirectory)
   under användarens konto. Håll demo, garage och riktiga sessioner separata.
   Bevara sökvägskontroller, UTC-tider, filskydd och kontrollsummor för Windows.
3. **Bygg Mac-vyn.** [WPF kräver Windows](https://learn.microsoft.com/en-us/dotnet/desktop/wpf/overview/).
   Använd [Window.xaml](e46-view/Window.xaml) och [Analysis.ps1](e46-view/Analysis.ps1)
   som designreferens. Ett förslag är SwiftUI med lokal JSON från Python via
   standardutmatning, fasta argument och utan nätverkstjänst. Visa först
   felkoder, tidsstämplar och okända värden. Läs [Faults.tsv](e46-view/Faults.tsv)
   och [Guide.tsv](e46-view/Guide.tsv) tillsammans. Märk tabellen **MS43**.
   Hämta bilrubrik och specifikation från profilen i stället för 330i-texterna
   i XAML och [Topics.tsv](e46-view/Topics.tsv). Vänta med terminaler och
   egen processhantering. Windows-konsolerna och WSL-koden är plattformsspecifika.
4. **Testa gränserna.** En avbruten senaste läsning får aldrig döljas av ett
   äldre lyckat resultat. Okänt skuggminne får aldrig visas som noll fel.
   Håll lagrat minne och skuggminne separata. Visa spänning i volt utan
   uppskattad laddningsprocent. Visa aldrig demovärden i den riktiga historiken.

## 4. Gräns för vidare arbete

Agenten får aldrig öppna en serieport, skicka kommandon till bilen eller
starta ett liveprov. Behåll spärrarna i [reader_actions.py](e46-view/reader_actions.py),
[förkontrollen](e46modern/windows/tools/e46_preflight.py) och
[läsaren](e46modern/windows/tools/e46_ms43.py). Byt inte bara ut COM-namnet
mot en enhetssökväg och kringgå inte plattformskontroller. För en framtida
separat granskning kan du beskriva hur [pySerial hanterar USB-metadata](https://pyserial.readthedocs.io/en/latest/tools.html)
och modellera saknade fält, fel adapter, upptagen port, frånkoppling och timeout
med attrapper. Inga automatiska omförsök, fria förfrågningar, skrivningar,
felraderingar, kodning eller flashning. Endast ägaren får utföra framtida
godkända fordonsmoment efter en separat kompatibilitets- och säkerhetsgranskning.

**Klart för överlämning** när Mac-vyn startar utan bil, sökning efter
`18` och `0x12` ger samma MS43-post, en okänd DME förblir spärrad och testerna
visar att ingen hårdvara används. Rapportera versioner, körda tester, eventuella
fel och vad som återstår. Håll alla privata uppgifter utanför Git och externa tjänster.
