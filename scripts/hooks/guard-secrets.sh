#!/usr/bin/env bash
# Keeps secrets out of the agent's context and out of commits, in every repo:
# - blocks a file tool on a secret file, and a shell command naming one (.env, .env.*, *.env, *.pem,
#   *.key, *.p12, *.pfx, SSH private keys, .netrc, .aws/credentials, anything under secrets/);
#   examples (.env.example, .env.sample, .env.template) pass;
# - blocks `git commit` when the changes it commits add a secret file, or a line that looks like a
#   token or private key. The reason names the file, never the secret.
# Quoted text with spaces and heredoc bodies are prose, so they are not scanned for paths.
# The command is judged per segment (split on ; & | ( ) and newline): a segment that only tests or
# lists a path (test, [, [[, ls, stat) may name a secret file, unless it redirects to or from one;
# `test -f .env && cat .env` still blocks on the cat. Once the command redefines one of those as a
# function or alias, no segment gets this pass.
# Accepted holes, where a secret is read and nothing blocks:
# - data flowing from a path-only segment into a reader: `ls .env | xargs cat`;
# - commands in backticks: `cat \`echo .env\``. The hook never parsed backticks;
# - names built at run time: globs (`cat .en?`), variables set earlier (`cat "$F"`), `eval`;
# - a quoted path with a space in it, which reads as prose.
# The rules (secret paths, examples, tokens) live in secret-patterns.txt, read through lib.sh;
# without that file this hook blocks everything with exit 2.
# A guardrail against mistakes, not a security boundary: the human can still run anything themselves.
# Input: the command as $1, or a hook's JSON on stdin with .tool_input.command or a path
# (.tool_input.file_path / .path / .notebook_path, or Cursor's top-level .file_path), and optional .cwd.
# Codex's file edits come as .tool_name "apply_patch" with the patch in .tool_input.command: the files its
# `*** Add File:`, `*** Update File:`, `*** Delete File:` and `*** Move to:` lines name are judged as paths, and
# the patch is never read as a shell command.
# Exit 2 with the reason on stderr blocks; exit 0 lets it run.
set -euo pipefail

if [ $# -gt 0 ]; then
  cmd="$1"
  path=""
  cwd="$PWD"
else
  # One jq call for all four fields (this runs on every tool call): it prints shell assignments,
  # each value a single @sh-quoted word; a value that is not a string is quoted as its JSON text.
  fields="$(jq -r 'def str: if type == "string" then . else tojson end;
    @sh "tool=\((.tool_name // "") | str)",
    @sh "cmd=\((.tool_input.command // .command // "") | str)",
    @sh "path=\((.tool_input.file_path // .tool_input.notebook_path // .tool_input.path // .file_path // "") | str)",
    @sh "cwd=\((.cwd // "") | str)"')"
  tool="" cmd="" path="" cwd=""
  eval "$fields"
  cwd="${cwd:-$PWD}"
fi

# shellcheck source=SCRIPTDIR/lib.sh disable=SC1091
. "$(dirname "$0")/lib.sh"

block() {
  echo "guard-secrets: $1 Ask the human to run it themselves, or to give you the value another way." >&2
  exit 2
}

if [ -n "$path" ] && is_secret "$path"; then
  block "$path looks like a secret file; agents do not read or edit it."
fi
if [ "${tool:-}" = apply_patch ]; then
  while IFS= read -r line; do
    line="${line%$'\r'}"
    case "$line" in
      '*** Add File: '* | '*** Update File: '* | '*** Delete File: '*) f="${line#*' File: '}" ;;
      '*** Move to: '*) f="${line#'*** Move to: '}" ;;
      *) continue ;;
    esac
    if is_secret "$f"; then block "$f looks like a secret file; agents do not read or edit it."; fi
  done <<<"$cmd"
  exit 0
fi
[ -n "$cmd" ] || exit 0

# Heredoc bodies are data (a file being written), never a command to judge.
cmd="$(strip_heredocs "$cmd")"

s='[[:space:]]'
start="(^|[;&|(]|$s)"

# A command that redefines a path-only command (`ls(){ cat "$1"; }`, `function test {`,
# `alias ls=cat`) turns it into a reader, so then no segment is path-only.
names='(test|\[|\[\[|ls|stat)'
func_re="(^|[;&|({}!]|$s)$names$s*\(\)"
function_re="${start}function$s+$names($s|[({]|$)"
alias_re="${start}alias$s([^;&|]*[$s\"'])?$names="
redefined=""
if [[ "$cmd" =~ $func_re || "$cmd" =~ $function_re || "$cmd" =~ $alias_re ]]; then redefined=1; fi

# True when segment $1 only tests or lists paths: its first word, after `!`, `{`, `if`, `elif`,
# `while`, `until`, `then`, `do`, `else`, `time` and `VAR=val`, is test, [, [[, ls or stat.
path_only() {
  local w words
  [ -z "$redefined" ] || return 1
  IFS=$' \t\r' read -ra words <<<"$1"
  for w in ${words[@]+"${words[@]}"}; do
    case "$w" in
      '!' | '{' | if | elif | while | until | then | do | else | time) ;;
      test | '[' | '[[' | ls | stat) return 0 ;;
      *)
        if ! [[ "$w" =~ ^[A-Za-z_][A-Za-z0-9_]*= ]]; then return 1; fi
        ;;
    esac
  done
  return 1
}

# Paths named in the command, outside quoted prose, judged one segment at a time. A path-only
# segment is judged by its redirection targets alone, so `ls .env 2>/dev/null` passes and
# `ls > .env` blocks.
scan="$(sed -E "s/\"[^\"]*${s}[^\"]*\"//g; s/'[^']*${s}[^']*'//g" <<<"$cmd")"
set -f
while IFS= read -r seg; do
  if path_only "$seg"; then
    seg="$(grep -oE "[<>]+$s*[^[:space:]<>]+" <<<"$seg" || true)"
  fi
  for word in $(tr '"'"'"'<>,=\r' ' ' <<<"$seg"); do
    if is_secret "$word"; then
      block "the command names $word, which looks like a secret file."
    fi
  done
done <<<"$(tr ';&|()' '\n' <<<"$scan")"

if [[ "$cmd" =~ ${start}git$s+([^;&|]*$s)?commit($s|$) ]]; then
  dir="$(target_dir "$cmd" "$cwd")"
  git -C "$dir" rev-parse --git-dir >/dev/null 2>&1 || exit 0
  # `commit -a` also commits every tracked change; otherwise only what is staged.
  base=(--cached)
  if [[ "$cmd" =~ ${start}commit$s([^;&|]*$s)?(-a[a-zA-Z]*|--all)($s|$) ]]; then base=(HEAD); fi
  while read -r f; do
    if is_secret "$f"; then block "the commit adds $f, which looks like a secret file."; fi
  done < <(git -C "$dir" diff "${base[@]}" --name-only --diff-filter=AR 2>/dev/null)
  hit="$(grep -E -m1 -e "$token_re" < <(git -C "$dir" diff "${base[@]}" -U0 --no-color 2>/dev/null |
    awk '/^\+\+\+ / {f = substr($0, 7); next} /^\+/ {print f "\t" $0}') | cut -f1 || true)"
  if [ -n "$hit" ]; then block "the commit adds a line in $hit that looks like a token or private key."; fi
fi
exit 0
