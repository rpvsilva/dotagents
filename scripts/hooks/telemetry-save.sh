#!/usr/bin/env bash
# Saves a Claude Code, Codex, Cursor, Pi or OpenCode session's whole run as ~/.agents/telemetry/<session id>.json when the
# session ends (Claude's and Codex's SessionEnd hook, Cursor's sessionEnd; Pi's session_shutdown, through adapters/pi/hooks/telemetry-save.ts;
# each end of an OpenCode run, through adapters/opencode/hooks/telemetry-save.ts), unless the telemetry Setting
# auto_save is false. A session that ends again overwrites its file.
# Input: the hook's JSON on stdin, with .transcript_path (the session's .jsonl; for OpenCode, its database), .session_id
# and .cwd, and .tool (else the first argument, as Codex's hook passes `codex`, its payload having no .tool): "pi"
# picks adapters/pi/telemetry/extract.py, "codex" adapters/codex/telemetry/extract.py (on the session's rollout file),
# "opencode" adapters/opencode/telemetry/extract.py (given the database as --db and the session as --session),
# "cursor" adapters/cursor/telemetry/extract.py (Cursor's payload has no .cwd: its .workspace_roots[0] stands in, and
# its .model, .duration_ms and .cursor_version go to the extractor, Cursor's transcript holding none of them),
# anything else (Claude Code sends none) the Claude extractor.
# The file is named after .session_id when it is a safe name (only A-Z a-z 0-9 . _ -, no ".."), else after the
# transcript's name: a native Windows path (C:\...\<id>.jsonl) may not split on "/". Neither safe, or an OpenCode
# session id that is not safe: nothing is saved.
# The save runs detached in the background, so the hook returns at once: session-end hooks get little time.
# Each save writes its own temp file beside the target (two ends of one session never share one) and moves it into
# place only when the extractor exits 0 with output; otherwise it removes it.
# Always exits 0 and prints nothing: any failure (no jq or python3, no extractor, as in a remote sandbox where this
# script is copied without the repo, nothing to measure, an unwritable folder) saves nothing, silently.
# TELEMETRY_EXTRACT overrides the extractor's path (for tests).

input="$(cat)"
transcript="$(jq -r '.transcript_path // empty' <<<"$input" 2>/dev/null)" || exit 0
session_id="$(jq -r '.session_id | strings' <<<"$input" 2>/dev/null)" || exit 0
cwd="$(jq -r '.cwd // .workspace_roots[0]? // empty | strings' <<<"$input" 2>/dev/null)" || exit 0
tool="$(jq -r '.tool | strings' <<<"$input" 2>/dev/null)" || exit 0
tool="${tool:-${1:-}}"
[ -f "$transcript" ] || exit 0
cwd="${cwd:-$PWD}"

# On unless the Setting says false; a missing settings command or a bad settings file keeps the default.
[ "$("$HOME/.agents/bin/settings" --dir "$cwd" get telemetry auto_save 2>/dev/null)" != false ] || exit 0

command -v python3 >/dev/null 2>&1 || exit 0
# install.sh links this file into ~/.agents/hooks (older installs linked the whole folder); the extractor sits in the
# repo beside scripts/hooks. One readlink finds the repo file (readlink -f is missing on older macOS); pwd -P then
# resolves a folder link.
self="$0"
if [ -L "$self" ]; then
  link="$(readlink "$self")" || exit 0
  case "$link" in /*) self="$link" ;; *) self="$(dirname "$self")/$link" ;; esac
fi
here="$(CDPATH='' cd "$(dirname "$self")" 2>/dev/null && pwd -P)" || exit 0
case "$tool" in pi | codex | cursor | opencode) ;; *) tool=claude ;; esac
extract="${TELEMETRY_EXTRACT:-$here/../../adapters/$tool/telemetry/extract.py}"
[ -f "$extract" ] || exit 0

dir="$HOME/.agents/telemetry"
# A name that stays inside $dir: only A-Z a-z 0-9 . _ -, not empty, no "..".
safe() { case "$1" in '' | *..* | *[!A-Za-z0-9._-]*) return 1 ;; esac; }
id="$session_id"
# OpenCode's transcript is its database, shared by every session: only the session id names one.
if [ "$tool" = opencode ]; then
  safe "$id" || exit 0
  set -- --db "$transcript" --session "$id"
else
  safe "$id" || id="$(basename "$transcript" .jsonl)"
  safe "$id" || exit 0
  set -- --session "$transcript"
fi
if [ "$tool" = cursor ]; then
  model="$(jq -r '.model | strings' <<<"$input" 2>/dev/null)" || exit 0
  duration="$(jq -r '.duration_ms | numbers | floor' <<<"$input" 2>/dev/null)" || exit 0
  version="$(jq -r '.cursor_version | strings' <<<"$input" 2>/dev/null)" || exit 0
  [ -z "$model" ] || set -- "$@" --model "$model"
  [ -z "$duration" ] || set -- "$@" --duration-ms "$duration"
  [ -z "$version" ] || set -- "$@" --cursor-version "$version"
fi
# shellcheck disable=SC2016 # the script is run by the inner bash, with its values as arguments
nohup bash -c '
  dir="$1" id="$2" extract="$3" cwd="$4"
  shift 4
  mkdir -p "$dir"
  tmp="$(mktemp "$dir/.$id.XXXXXX")" || exit 0
  if python3 "$extract" --whole "$@" --cwd "$cwd" >"$tmp" && [ -s "$tmp" ]; then
    mv -f "$tmp" "$dir/$id.json"
  else
    rm -f "$tmp"
  fi
' telemetry-save "$dir" "$id" "$extract" "$cwd" "$@" </dev/null >/dev/null 2>&1 &
exit 0
