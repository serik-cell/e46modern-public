# E46modern

**macOS och BMW 320i** · Börja med [HANDOVER.md för din agent](HANDOVER.md).
Där finns ett första test utan bil och en plan för Mac-portningen.
Windows-installationen nedan gäller en annan konfiguration.

Svensk Windows-dashboard för E46 330i med Siemens MS43. Projektet innehåller
[dashboarden 1.11](e46-view/README.md) och den [experimentella läsaren 0.4.2](e46modern/docs/vehicle/ms43-reader.md).
Den här fristående kopian har inga medföljande bilsessioner.

**Prova utan bil först.** Sök på exempelvis `0x12` i **Analys → Felkodsbok**.
Där finns 168 svenska kodbeskrivningar. I **Garage** kan du registrera service,
föra tankjournal och jämföra kostnaden för 95 och 98. Motorrapporten, graferna
och CSV-exporten använder dina egna lokala avläsningar.

## Installation på en ny dator

Du behöver Windows 11 x64, PowerShell 7.5 eller senare, [uv för Windows](https://docs.astral.sh/uv/getting-started/installation/)
och [WSL 2 med Ubuntu](https://learn.microsoft.com/windows/wsl/install) med Git.
Behåll båda mapparna bredvid varandra. Ubuntu-distributionen ska heta
`Ubuntu` för de valfria terminalflikarna. Codex och Claude kräver separata
installationer och egna konton om du vill använda dem.

Installationen använder `%LOCALAPPDATA%\e46modern` samt en genväg på skrivbordet.
Använd en ny profil om du redan har en annan E46modern-installation.
Installationsskriptet ersätter dashboardfiler. Om en befintlig kontrollsummefil
skiljer sig avbryts installationen. Utred skillnaden innan du går vidare.

**1. I Ubuntu WSL** kör du följande för att hämta koden och installera gränssnittet.

~~~sh
git clone https://github.com/serik-cell/e46modern-public.git
cd e46modern-public
bash e46-view/install.sh
~~~

**2. I PowerShell 7 på Windows** kör du följande med kabeln urkopplad.
Låt Ubuntu-mappen ligga kvar. Windows läser verktygen direkt därifrån.

~~~powershell
$ErrorActionPreference = 'Stop'
$d = "$env:LOCALAPPDATA\e46modern\dashboard"
$t = (Get-Content -Raw "$d\tools.txt").Trim()
$setup = Join-Path (Split-Path -Parent $t) 'Setup-Reader.cmd'
& $setup
if ($LASTEXITCODE -ne 0) { throw 'Kontrollera läsarinstallationen.' }
& "$d\Verify.ps1"
& "$d\Shortcut.ps1"
~~~

Setup använder uv för att installera Python 3.14.10 och pyserial 3.5 lokalt.
Verifieringen kontrollerar läsarfilerna mot [SHA-256-listan](e46modern/windows/verification.csv).
Utan tidigare avläsningar körs ett självtest utan bil. Det kräver ingen COM-port.
Starta **E46modern** via skrivbordsgenvägen. En tom motorrapport är väntad vid första start.

## Begränsningar och privat information

- Läsaren accepterar grundnummer **7511570**. Numret är inte ZUSB.
  Kontrollera kompatibiliteten separat. Visade mätvärden och tolkningar är preliminära.
- Enbart mänsklig operatör vid bilen. Läs först [checklistan](e46modern/docs/vehicle/first-contact-checklist.md)
  och [läsarguiden med stoppvillkor](e46modern/docs/vehicle/ms43-reader.md).
  Inga funktioner för kodning, radering, programmering eller aktuatortest ingår.
- Loggar, råsvar, rapporter och journaler ska stanna lokalt. Publicera aldrig
  VIN, serienummer, licensuppgifter eller privata skärmbilder i ärenden eller AI-chattar.
  WSL-terminalerna kör riktiga lokala kommandon och har dina vanliga behörigheter.
- Inga BMW-program, fordonsfiler, drivrutiner eller externa diagnospaket medföljer.
  Projektet är fristående från BMW. Ingen licens för vidare distribution har angetts.

## Offlineutveckling i Ubuntu

Från repots rot med uv installerat i Ubuntu kan du köra tester med syntetiska data.

~~~sh
cd e46modern
uv sync --locked
uv run --locked pytest -q
uv run --locked ruff check . ../e46-view
uv run --locked ruff format --check . ../e46-view
uv run --locked pyright
PYTHONPATH="$PWD:$PWD/windows/tools:$PWD/src" uv run --locked pytest -q ../e46-view
~~~
