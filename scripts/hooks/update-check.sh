#!/usr/bin/env bash
# Tells you at session start when dotagents has an update: Claude Code's and Codex's SessionStart hook, Pi's through
# adapters/pi/hooks/update-check.ts and OpenCode's through the TUI plugin adapters/opencode/hooks/update-check/tui.ts. It prints {"systemMessage": "<line>"}, which each shows to you and none gives the
# model, naming the new release (or, on a branch, the new commits) and `install.sh --update`; when there is none, it
# prints nothing.
# It never waits on the network: the line comes from the last check, kept in
# ${XDG_CACHE_HOME:-~/.cache}/dotagents/update-check (the time, the checkout's HEAD and the line). When that is over a
# day old, or HEAD has moved since (an update ran), it starts `scripts/update.sh --check` detached in the background
# for the next session, and prints nothing from a check made for another HEAD.
# The checkout is the one this script's link (~/.agents/hooks/update-check.sh) points into. Always exits 0: no checkout,
# no git, no jq or no network gives no line. Uninstall it (./uninstall.sh update-check) to stop the checks.

cat >/dev/null 2>&1 || true

src="${BASH_SOURCE[0]}"
while [ -L "$src" ]; do
  dir="$(cd "$(dirname "$src")" && pwd)" || exit 0
  src="$(readlink "$src")"
  [[ "$src" == /* ]] || src="$dir/$src"
done
REPO="$(cd "$(dirname "$src")/../.." 2>/dev/null && pwd)" || exit 0
[ -x "$REPO/scripts/update.sh" ] || exit 0
head="$(git -C "$REPO" rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)" || exit 0

CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/dotagents/update-check"
checked="" seen="" line=""
if [ -f "$CACHE" ]; then
  { IFS= read -r checked; IFS= read -r seen; IFS= read -r line; } <"$CACHE" || true
fi
case "$checked" in '' | *[!0-9]*) checked=0 ;; esac

if [ "$seen" = "$head" ] && [ -n "$line" ] && command -v jq >/dev/null; then
  jq -cn --arg m "$line" '{systemMessage: $m}'
fi

if [ "$seen" != "$head" ] || [ $(($(date +%s) - checked)) -ge 86400 ]; then
  mkdir -p "${CACHE%/*}" 2>/dev/null || exit 0
  # The time and HEAD go in first, so sessions starting while this runs do not start another; a line found for another
  # HEAD is dropped.
  [ "$seen" = "$head" ] || line=""
  printf '%s\n%s\n%s\n' "$(date +%s)" "$head" "$line" >"$CACHE.tmp.$$" && mv "$CACHE.tmp.$$" "$CACHE"
  nohup bash -c '
    line="$("$1/scripts/update.sh" --check 2>/dev/null)" || line=""
    printf "%s\n%s\n%s\n" "$(date +%s)" "$2" "$line" >"$3.tmp.$$" && mv "$3.tmp.$$" "$3"
  ' update-check "$REPO" "$head" "$CACHE" </dev/null >/dev/null 2>&1 &
fi
exit 0
