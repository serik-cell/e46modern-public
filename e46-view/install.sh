set -eu
cd "$(dirname "$0")"
base=$(wslpath -u "$(powershell.exe -NoProfile -NonInteractive -Command '$env:LOCALAPPDATA' | tr -d '\r')")/e46modern/dashboard
project=$(realpath ../e46modern)
test -f "$project/AGENTS.md"
inventory="$project/windows/verification.csv"
test -f "$inventory"
target="$(dirname "$base")/verification.csv"
if [ -e "$target" ] && ! cmp -s "$inventory" "$target"; then
  echo 'Existing verification.csv differs. Review the installation before continuing.' >&2
  exit 1
fi
mkdir -p "$base"
if [ ! -e "$target" ]; then (set -C; cat "$inventory" > "$target"); fi
cmp "$inventory" "$target"
cli=$(command -v codex || true)
claude_cli=$(command -v claude || true)
if [ -x "$claude_cli" ]; then printf '%s\n' "$claude_cli" > "$base/claude-path.txt"; fi
if [ -x "$cli" ]; then printf '%s\n' "$cli" > "$base/codex-path.txt"; fi
printf '%s\n' "$project" > "$base/project-path.txt"
for f in Analysis.ps1 Faults.tsv Guide.tsv motor_report.py Tests.ps1 reader_actions.py Chat.ps1 Terminal.ps1 ConsoleFont.ps1 TerminalFont.ps1 Paste.ps1 paste_image.py ConsoleWindow.cs terminal.sh Topics.tsv Car.xaml Finish.ps1 Dashboard.ps1 Tools.ps1 History.ps1 Engine.ps1 Garage.ps1 Fuel.ps1 FuelView.ps1 Workshop.ps1 Shortcut.ps1 Verify.ps1 Window.xaml history_view.py snapshot.py; do
  cp "$f" "$base/$f"
  cmp "$f" "$base/$f"
done
wslpath -w "$(realpath ../e46modern/windows/tools)" > "$base/tools.txt"
