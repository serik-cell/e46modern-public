#!/usr/bin/env bash
# Launch only the program selected by the user. No prompt or keystrokes.
set -eu
cd -- "$(dirname -- "$0")"
IFS= read -r project < project-path.txt
[[ "$project" == /*/e46modern && -f "$project/AGENTS.md" ]]
args=()
read_client() {
  local bin=""
  if [[ -f "$1-path.txt" && -r "$1-path.txt" ]]; then
    IFS= read -r bin < "$1-path.txt" || :
    if [[ "$bin" == /*/"$1" && -f "$bin" && -x "$bin" ]]; then
      printf '%s' "$bin"
    fi
  fi
}
codex_bin=$(read_client codex)
claude_bin=$(read_client claude)
if [[ -n "$codex_bin" ]]; then export PATH="$(dirname -- "$codex_bin"):$PATH"; fi
if [[ -n "$claude_bin" ]]; then export PATH="$(dirname -- "$claude_bin"):$PATH"; fi
case "$1" in
  Codex)
    cli=$codex_bin
    [[ "$cli" == /*/codex && -x "$cli" ]] || exit 69
    link="$HOME/.local/state/e46-view/codex-thread"
    case "${3:-linked}" in
      linked)
        if [[ -e "$link" || -L "$link" ]]; then
          [[ -f "$link" && ! -L "$link" && -O "$link" ]] || exit 65
          IFS= read -r thread < "$link" || exit 65
          [[ "$thread" =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]] || exit 65
          args=(resume "$thread")
        fi
        ;;
      fresh) ;;
      *) exit 2 ;;
    esac
    ;;
  Claude)
    cli=$claude_bin
    [[ "$cli" == /*/claude && -x "$cli" ]] || exit 69
    ;;
  Bash)
    cd -- "$project"
    exec /bin/bash -i
    ;;
  *) exit 2 ;;
esac
cd -- "$project"
if [[ $# == 1 ]]; then exec "$cli"; fi  # already-open 1.5 windows
[[ "$2" =~ ^[0-9a-f]{32}$ ]]
cache="/tmp/e46-clip-$2"
mkdir -m 700 -- "$cache"
cleanup_images() {
  find "$cache" -maxdepth 1 -type f -name 'paste-*.png' -delete
  rmdir -- "$cache"
}
trap cleanup_images EXIT
"$cli" "${args[@]}"
