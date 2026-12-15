#!/usr/bin/env bash
# Installs the plugins listed in a plugins file into Codex, adding their marketplaces first. Codex reads Claude Code's
# plugin and marketplace format (.claude-plugin/), so it takes Claude's list, adapters/claude/plugins.txt, as it is.
# Only installs what is missing. A plugin already installed but disabled stays off: Codex has no enable command, and
# the user's config.toml turned it off.
# Usage: scripts/codex-plugins.sh <plugins.txt>
set -euo pipefail

list="${1:?usage: codex-plugins.sh <plugins.txt>}"
marketplaces="$(codex plugin marketplace list --json | jq -r '.marketplaces[].name' | tr -d '\r')"
plugins="$(codex plugin list --json)"
installed="$(jq -r '.installed[] | select(.enabled != false) | .pluginId' <<<"$plugins" | tr -d '\r')"
disabled="$(jq -r '.installed[] | select(.enabled == false) | .pluginId' <<<"$plugins" | tr -d '\r')"
failed=0

while read -r id source; do
  case "$id" in '' | '#'*) continue ;; esac
  market="${id#*@}"
  if ! grep -qxF "$market" <<<"$marketplaces"; then
    codex plugin marketplace add "$source" >/dev/null || { echo "  codex plugin marketplace $source: add failed"; failed=1; continue; }
    marketplaces+=$'\n'"$market"
    echo "  codex plugin marketplace $market: added"
  fi
  if grep -qxF "$id" <<<"$disabled"; then
    echo "  codex plugin $id: turned off in Codex's config.toml, left off"
  elif grep -qxF "$id" <<<"$installed"; then
    echo "  codex plugin $id: already installed"
  elif codex plugin add "$id" >/dev/null; then
    echo "  codex plugin $id: installed"
  else
    echo "  codex plugin $id: install failed"
    failed=1
  fi
done < <(tr -d '\r' <"$list") # a CRLF checkout (Windows) must not leave \r on a source

exit "$failed"
