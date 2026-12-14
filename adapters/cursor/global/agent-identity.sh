#!/usr/bin/env bash
# Cursor's twin of Claude Code's settings/agent-identity.json and Codex's rules/agent-identity.rules: blocks a shell
# command starting `gh pr review` (an agent never approves or reviews as its human) or `gh auth token` (it never
# borrows its human's GitHub login). Cursor's own deny list matches only a command's first word, so this is a
# beforeShellExecution hook instead. Each command of the line (split on ; & | ( ) and newlines, past leading
# VAR=value words) is checked, as Claude Code checks each command of a compound one.
# Input: Cursor's hook JSON on stdin, with .command. Prints {"permission":"allow"} and exits 0 when allowed (Cursor
# blocks on missing JSON); exits 2 with the reason on stderr when denied. install.sh links this file to
# ~/.cursor/hooks/agent-identity.sh with the global part.
set -euo pipefail

cmd="$(jq -r '.command // empty | strings')"
while IFS= read -r part; do
  read -ra words <<<"$part" || true
  i=0
  while [ "$i" -lt "${#words[@]}" ] && [[ "${words[$i]}" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; do i=$((i + 1)); done
  [ "${words[$i]:-}" = gh ] || continue
  case "${words[$((i + 1))]:-} ${words[$((i + 2))]:-}" in
    "pr review") echo "gh pr review: an agent never reviews or approves a PR as its human" >&2; exit 2 ;;
    "auth token") echo "gh auth token: an agent never borrows its human's GitHub login; use the GitHub App token" >&2; exit 2 ;;
  esac
done < <(printf '%s\n' "$cmd" | tr ';&|()' '\n\n\n\n\n')
echo '{"permission":"allow"}'
