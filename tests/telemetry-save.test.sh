#!/usr/bin/env bash
# shellcheck disable=SC2016 # wait_for conditions are single-quoted on purpose: eval expands them when checked
# Runs scripts/hooks/telemetry-save.sh (the Claude Code SessionEnd hook) on hand-written payloads in throwaway homes,
# against the real extractor and stub ones, and checks what it saves and that it stays quiet and returns at once.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOOK="$REPO/scripts/hooks/telemetry-save.sh"
FIXTURES="$REPO/adapters/claude/telemetry/fixtures"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
SANDBOX="$(cd "$SANDBOX" && pwd -P)"
unset XDG_CONFIG_HOME TELEMETRY_EXTRACT
# Git Bash on Windows copies on `ln -s` unless told otherwise, as install.sh says.
export MSYS="${MSYS:+$MSYS }winsymlinks:nativestrict"
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# A throwaway home named $1, linked as install.sh links it: one link per file in ~/.agents/hooks, and
# ~/.agents/bin/settings. With $2 = folder, ~/.agents/hooks is one link to the repo folder, as older installs made it.
home() {
  local h="$SANDBOX/$1" f
  mkdir -p "$h/.agents/bin"
  if [ "${2:-}" = folder ]; then
    ln -s "$REPO/scripts/hooks" "$h/.agents/hooks"
  else
    mkdir -p "$h/.agents/hooks"
    for f in "$REPO"/scripts/hooks/*; do ln -s "$f" "$h/.agents/hooks/${f##*/}"; done
  fi
  ln -s "$REPO/scripts/settings.sh" "$h/.agents/bin/settings"
  echo "$h"
}

# A session transcript (a copy of the spans fixture, its subagents beside it) named $1, in a git repo at $SANDBOX/proj.
mkdir -p "$SANDBOX/proj" "$SANDBOX/sessions"
git -C "$SANDBOX/proj" init -q
transcript() {
  cp "$FIXTURES/spans.jsonl" "$SANDBOX/sessions/$1.jsonl"
  cp -R "$FIXTURES/spans" "$SANDBOX/sessions/$1"
  echo "$SANDBOX/sessions/$1.jsonl"
}
# A SessionEnd payload for transcript $1 (its session_id the transcript's name), cwd $2.
payload() {
  jq -n --arg t "$1" --arg s "$(basename "$1" .jsonl)" --arg c "${2:-$SANDBOX/proj}" \
    '{session_id: $s, transcript_path: $t, cwd: $c, hook_event_name: "SessionEnd", reason: "other"}'
}

# Runs the hook through the home's ~/.agents/hooks link as $HOME=$1 on payload $2, $3 naming the case (extra env as
# KEY=value in $4...); checks it exits 0 and prints nothing.
# Command substitution also proves the background save holds neither stdout nor stderr open.
quiet() {
  local h="$1" json="$2" name="$3" out rc=0
  shift 3
  out="$(env HOME="$h" "$@" "$h/.agents/hooks/telemetry-save.sh" <<<"$json" 2>&1)" || rc=$?
  [ "$rc" -eq 0 ] || fail "$name: exit $rc"
  [ -z "$out" ] || fail "$name: printed: $out"
}

# A stub extractor: writes $SANDBOX/marks/$1 when it starts, then runs the Python in $2.
# It finds marks/ from its own path (argv[0]), never from $SANDBOX written into its source: on Windows, Git Bash turns
# a /c/... argument into C:/... for a native python3, but a path inside the source stays /c/..., which Python cannot open.
stub() {
  mkdir -p "$SANDBOX/marks"
  printf 'import json, os, sys, time\nopen(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "marks", "%s"), "w").close()\n%s\n' \
    "$1" "$2" >"$SANDBOX/$1.py"
  echo "$SANDBOX/$1.py"
}

# Waits up to 10 s for the test $1 to hold.
wait_for() {
  local i=0
  while ! eval "$1"; do
    i=$((i + 1))
    [ "$i" -lt 500 ] || return 1
    sleep 0.02
  done
}

# A whole-session save lands as ~/.agents/telemetry/<id>.json, made by the real extractor through the linked hook.
h="$(home real)"
t="$(transcript sess-real)"
quiet "$h" "$(payload "$t")" "real save"
saved="$h/.agents/telemetry/sess-real.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.whole == true' "$saved" >/dev/null || fail "real save: whole is not true"
  # Only the tail: on Windows, repo and the paths Python sees are native (C:\...).
  jq -e '.repo | test("[/\\\\]proj$")' "$saved" >/dev/null || fail "real save: repo is not $SANDBOX/proj: $(jq -c .repo "$saved")"
  jq -e '.sessionId == "sess-real"' "$saved" >/dev/null || fail "real save: wrong sessionId"
else
  fail "real save: $saved never appeared"
fi

# A session with a budgeted run is saved with its `budgets`, read through the pointer in the repo's git dir; one
# whose pointer is damaged is saved without, quietly.
mkdir -p "$SANDBOX/budget-run" "$SANDBOX/proj/.git/skill-runs"
jq -n '{skill: "build-epic", repo: "/secret", budget_usd: 25, warn_at: 0.9, enforced: true, phase: "spent",
  spent_usd: 25.2, estimated: false, warnings: [{at: "t", spent_usd: 22.6, budget_usd: 25}], stops: []}' \
  >"$SANDBOX/budget-run/budget.json"
h="$(home budget)"
t="$(transcript sess-budget)"
jq -n --arg r "$SANDBOX/budget-run" '{runs: [$r]}' >"$SANDBOX/proj/.git/skill-runs/sess-budget.json"
quiet "$h" "$(payload "$t")" "budget save"
saved="$h/.agents/telemetry/sess-budget.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.schemaVersion == 6 and (.budgets | length) == 1 and .budgets[0].phase == "spent"
    and .budgets[0].budget_usd == 25 and (tostring | contains("/secret") | not)' "$saved" >/dev/null \
    || fail "budget save: wrong budgets: $(jq -c .budgets "$saved")"
else
  fail "budget save: $saved never appeared"
fi
t="$(transcript sess-badptr)"
echo '{not json' >"$SANDBOX/proj/.git/skill-runs/sess-badptr.json"
quiet "$h" "$(payload "$t")" "damaged pointer save"
saved="$h/.agents/telemetry/sess-badptr.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e 'has("budgets") | not' "$saved" >/dev/null || fail "damaged pointer save: has budgets"
else
  fail "damaged pointer save: $saved never appeared"
fi
jq -e 'has("budgets") | not' "$SANDBOX/real/.agents/telemetry/sess-real.json" >/dev/null || fail "real save: has budgets"

# A payload with .tool "pi" is measured by Pi's extractor (adapters/pi/telemetry/extract.py) on a Pi session file.
h="$(home pi)"
t="$SANDBOX/sessions/2026-12-11T20-40-00-000Z_sess-pi.jsonl"
cat >"$t" <<'EOF'
{"type":"session","version":3,"id":"sess-pi","timestamp":"2026-12-11T20:40:00.000Z","cwd":"/w"}
{"type":"message","timestamp":"2026-12-11T20:40:01.000Z","message":{"role":"user","content":"hi"}}
{"type":"message","timestamp":"2026-12-11T20:40:02.000Z","message":{"role":"assistant","model":"m","usage":{"input":1,"output":1},"content":[{"type":"toolCall","id":"c1","name":"bash","arguments":{"command":"ls"}}]}}
{"type":"message","timestamp":"2026-12-11T20:40:03.000Z","message":{"role":"toolResult","toolCallId":"c1","toolName":"bash","isError":false}}
EOF
quiet "$h" "$(payload "$t" | jq '.session_id = "sess-pi" | .tool = "pi"')" "pi save"
saved="$h/.agents/telemetry/sess-pi.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.tool == "pi" and .sessionId == "sess-pi" and .spans[0].tools == {"Bash": 1}' "$saved" >/dev/null \
    || fail "pi save: not Pi's run: $(jq -c '{tool, sessionId}' "$saved")"
else
  fail "pi save: $saved never appeared"
fi

# Codex's SessionEnd payload has no .tool: its snippet passes `codex`, so the hook measures the rollout with Codex's
# extractor (adapters/codex/telemetry/extract.py). Run as Codex runs the merged snippet: a shell, the payload on stdin.
h="$(home codex)"
t="$SANDBOX/sessions/rollout-2026-12-14T10-00-00-019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f.jsonl"
cat >"$t" <<'EOF'
{"timestamp":"2026-12-14T10:00:00.000Z","type":"session_meta","payload":{"id":"019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f","cwd":"/w","cli_version":"0.130.0","source":"cli"}}
{"timestamp":"2026-12-14T10:00:01.000Z","type":"turn_context","payload":{"cwd":"/w","model":"gpt-5.5-codex"}}
{"timestamp":"2026-12-14T10:00:01.000Z","type":"event_msg","payload":{"type":"user_message","message":"hi"}}
{"timestamp":"2026-12-14T10:00:02.000Z","type":"response_item","payload":{"type":"function_call","name":"exec_command","arguments":"{\"cmd\":\"ls\"}","call_id":"c1"}}
{"timestamp":"2026-12-14T10:00:03.000Z","type":"response_item","payload":{"type":"function_call_output","call_id":"c1","output":"a"}}
{"timestamp":"2026-12-14T10:00:03.000Z","type":"token_usage_record","payload":{"model":"gpt-5.5-codex","usage":{"input_tokens":10,"cached_input_tokens":0,"output_tokens":1}}}
EOF
snippet="$(jq -r '.hooks.SessionEnd[0].hooks[0].command' "$REPO/adapters/codex/hooks/telemetry-save.json")"
out="$(payload "$t" | jq '.session_id = "019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f"' | HOME="$h" sh -c "$snippet" 2>&1)" ||
  fail "codex save: snippet exited non-zero"
[ -z "$out" ] || fail "codex save: printed: $out"
saved="$h/.agents/telemetry/019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.tool == "codex" and .sessionId == "019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f" and .spans[0].tools == {"Bash": 1}
    and .claudeVersions == ["0.130.0"]' "$saved" >/dev/null || fail "codex save: not Codex's run: $(jq -c '{tool, sessionId}' "$saved")"
else
  fail "codex save: $saved never appeared"
fi

# Cursor's sessionEnd payload has no .tool and no .cwd: its snippet passes `cursor`, its .workspace_roots[0] stands in
# for .cwd, and its .model, .duration_ms and .cursor_version reach Cursor's extractor (adapters/cursor/telemetry/
# extract.py), its transcript holding none of them. Run as Cursor runs the merged snippet: a shell, the payload on stdin.
h="$(home cursor)"
mkdir -p "$SANDBOX/cursor/c1d2e3f4"
t="$SANDBOX/cursor/c1d2e3f4/c1d2e3f4.jsonl"
cat >"$t" <<'EOF'
{"role":"user","message":{"content":[{"type":"text","text":"<user_query>\nlist the files\n</user_query>"}]}}
{"role":"assistant","message":{"content":[{"type":"text","text":"Listing."},{"type":"tool_use","name":"Shell","input":{"command":"ls"}}]}}
{"role":"assistant","message":{"content":[{"type":"text","text":"Done."}]}}
{"type":"turn_ended","status":"success"}
EOF
snippet="$(jq -r '.hooks.sessionEnd[0].command' "$REPO/adapters/cursor/hooks/telemetry-save.json")"
out="$(jq -n --arg t "$t" --arg c "$SANDBOX/proj" '{conversation_id: "c1d2e3f4", session_id: "c1d2e3f4",
  transcript_path: $t, workspace_roots: [$c], hook_event_name: "sessionEnd", model: "claude-4.6-sonnet",
  duration_ms: 90000, cursor_version: "2026.03.30", reason: "completed", final_status: "completed"}' |
  HOME="$h" sh -c "$snippet" 2>&1)" || fail "cursor save: snippet exited non-zero"
[ -z "$out" ] || fail "cursor save: printed: $out"
saved="$h/.agents/telemetry/c1d2e3f4.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.tool == "cursor" and .sessionId == "c1d2e3f4" and .spans[0].tools == {"Bash": 1} and .spans[0].turns == 2
    and .wallClockSeconds == 90 and .claudeVersions == ["2026.03.30"]
    and (.spans[0].tokensByModel | keys) == ["cursor:claude-4.6-sonnet"]' "$saved" >/dev/null ||
    fail "cursor save: not Cursor's run: $(jq -c '{tool, sessionId, wallClockSeconds, claudeVersions}' "$saved")"
else
  fail "cursor save: $saved never appeared"
fi

# A payload with .tool "opencode" is measured by OpenCode's extractor (adapters/opencode/telemetry/extract.py): its
# .transcript_path is OpenCode's database, and the saved file is named after .session_id. A session id that is not a
# safe name saves nothing, even with a database named safely.
h="$(home opencode)"
db="$SANDBOX/opencode.db"
python3 -I - "$db" <<'EOF'
import json, sqlite3, sys
c = sqlite3.connect(sys.argv[1])
c.executescript("""
create table session_v2 (id text primary key, parent_id text, directory text, version text, agent text,
  time_created integer, time_updated integer);
create table session_message (id text primary key, session_id text, type text, seq integer, data text);
create table session_part (message_id text, session_id text, ordinal integer, type text, data text);
""")
t = 1797079880000
c.execute("insert into session_v2 values ('ses_oc', null, '/w', '2.5.1', null, ?, ?)", (t, t))
c.execute("insert into session_message values ('m1', 'ses_oc', 'user', 1, ?)", (json.dumps({"time": {"created": t}, "text": "hi"}),))
c.execute("insert into session_message values ('m2', 'ses_oc', 'assistant', 2, ?)", (json.dumps(
    {"time": {"created": t + 1000}, "model": {"id": "m"}, "tokens": {"input": 1, "output": 1}}),))
c.execute("insert into session_part values ('m2', 'ses_oc', 0, 'tool', ?)", (json.dumps(
    {"type": "tool", "id": "call_0", "name": "shell", "state": {"status": "completed", "input": {"command": "ls"}},
     "time": {"completed": t + 2000}}),))
c.commit()
EOF
quiet "$h" "$(payload "$db" | jq '.session_id = "ses_oc" | .tool = "opencode"')" "opencode save"
saved="$h/.agents/telemetry/ses_oc.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.tool == "opencode" and .sessionId == "ses_oc" and .spans[0].tools == {"Bash": 1}' "$saved" >/dev/null \
    || fail "opencode save: not OpenCode's run: $(jq -c '{tool, sessionId}' "$saved")"
else
  fail "opencode save: $saved never appeared"
fi
quiet "$h" "$(payload "$db" | jq '.session_id = "../x" | .tool = "opencode"')" "opencode unsafe id"
sleep 1
[ ! -e "$h/.agents/telemetry/opencode.json" ] && [ "$(find "$h/.agents/telemetry" -name '*.json' | wc -l | tr -d ' ')" = 1 ] ||
  fail "opencode unsafe id: saved $(ls "$h/.agents/telemetry")"

# The real extractor is found from the hook's own place in the repo whether the hook is run through a per-file link
# (above), through an old folder link, or from the repo itself.
h="$(home folder folder)"
t="$(transcript sess-folder)"
quiet "$h" "$(payload "$t")" "folder link"
wait_for '[ -s "$h/.agents/telemetry/sess-folder.json" ]' || fail "folder link: the hook found no extractor"
h="$(home direct)"
t="$(transcript sess-direct)"
out="$(HOME="$h" "$HOOK" <<<"$(payload "$t")" 2>&1)" || fail "from the repo: exit $?"
[ -z "$out" ] || fail "from the repo: printed: $out"
wait_for '[ -s "$h/.agents/telemetry/sess-direct.json" ]' || fail "from the repo: the hook found no extractor"

# The hook returns while a slow extractor still runs, and its output appears afterwards. The extractor gets the
# transcript, the session's folder and --whole. It blocks until the test writes its .go file (up to 10 s), which the
# test does only once the hook has returned: a hook that waited for it would return late, with .done already there.
h="$(home slow)"
t="$(transcript sess-slow)"
x="$(stub slow 'import os
for _ in range(200):
    if os.path.exists(sys.argv[0] + ".go"): break
    time.sleep(0.05)
open(sys.argv[0] + ".done", "w").close(); print(json.dumps({"argv": sys.argv[1:]}))')"
quiet "$h" "$(payload "$t")" "slow extractor" TELEMETRY_EXTRACT="$x"
[ ! -e "$x.done" ] || fail "slow extractor: the hook waited for the extractor to finish"
touch "$x.go"
saved="$h/.agents/telemetry/sess-slow.json"
if wait_for '[ -s "$saved" ]'; then
  jq -e '.argv | length == 5 and .[0] == "--whole" and .[1] == "--session" and (.[2] | endswith("sess-slow.jsonl"))
    and .[3] == "--cwd" and (.[4] | endswith("proj"))' "$saved" >/dev/null \
    || fail "slow extractor: wrong arguments: $(cat "$saved")"
else
  fail "slow extractor: $saved never appeared"
fi

# A resumed session that ends again overwrites its file and leaves no temp file.
h="$(home again)"
t="$(transcript sess-again)"
for n in 1 2; do
  x="$(stub "again$n" "print(json.dumps({'n': $n}))")"
  quiet "$h" "$(payload "$t")" "end $n" TELEMETRY_EXTRACT="$x"
  wait_for "jq -e '.n == $n' '$h/.agents/telemetry/sess-again.json' >/dev/null 2>&1" || fail "end $n: file does not hold run $n"
done
wait_for '[ -z "$(ls -A "$h/.agents/telemetry" | grep -v "^sess-again.json$")" ]' || fail "second end left: $(ls -A "$h/.agents/telemetry")"

# Two ends of one session at once each write their own temp file, so neither's output mixes into the other's.
# Both stubs block until the test writes $SANDBOX/both.go; while they wait, each must hold its own temp file.
h="$(home concurrent)"
t="$(transcript sess-concurrent)"
for n in 1 2; do
  x="$(stub "concurrent$n" "for _ in range(200):
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), 'both.go')): break
    time.sleep(0.05)
print(json.dumps({'n': $n}))")"
  quiet "$h" "$(payload "$t")" "concurrent end $n" TELEMETRY_EXTRACT="$x"
done
wait_for '[ -e "$SANDBOX/marks/concurrent1" ] && [ -e "$SANDBOX/marks/concurrent2" ]' || fail "concurrent ends: an extractor never started"
wait_for '[ "$(ls -A "$h/.agents/telemetry" | wc -l)" -eq 2 ]' \
  || fail "concurrent ends: the two ends share a temp file: $(ls -A "$h/.agents/telemetry")"
touch "$SANDBOX/both.go"
wait_for '[ "$(ls -A "$h/.agents/telemetry")" = sess-concurrent.json ]' \
  || fail "concurrent ends: left $(ls -A "$h/.agents/telemetry")"
jq -e '.n == 1 or .n == 2' "$h/.agents/telemetry/sess-concurrent.json" >/dev/null 2>&1 \
  || fail "concurrent ends: the file holds no single run: $(cat "$h/.agents/telemetry/sess-concurrent.json" 2>/dev/null)"

# The file is named after the payload's session_id, not the transcript's name: a native Windows transcript_path
# (C:\...\<id>.jsonl) does not split on / . On Windows that is the transcript's own native path; elsewhere a file
# whose name holds the backslashes.
h="$(home winpath)"
t="$(transcript sess-winpath)"
case "$(uname -s)" in
  MINGW* | MSYS* | CYGWIN*) w="$(cygpath -w "$t")" ;;
  *) w="$SANDBOX/sessions/C:\\Users\\me\\sess-winpath.jsonl"; cp "$t" "$w" ;;
esac
json="$(jq -n --arg t "$w" --arg c "$SANDBOX/proj" '{session_id: "sess-win.id_1", transcript_path: $t, cwd: $c}')"
quiet "$h" "$json" "Windows transcript path" TELEMETRY_EXTRACT="$(stub winpath 'print("{}")')"
wait_for '[ "$(ls -A "$h/.agents/telemetry" 2>/dev/null)" = sess-win.id_1.json ]' \
  || fail "Windows transcript path: saved $(ls -A "$h/.agents/telemetry" 2>/dev/null)"

# An unsafe session_id (a path, a dot-dot, a character outside [A-Za-z0-9._-]) is ignored: the transcript's name is
# used, and nothing is written outside ~/.agents/telemetry.
for c in 'up:../../escaped' 'slash:a/b' 'back:a\b' 'dots:..' 'dotdot:a..b' 'space:a b' 'empty:' 'number:7'; do
  name="${c%%:*}"
  h="$(home "unsafe-$name")"
  t="$(transcript "sess-unsafe-$name")"
  if [ "$name" = number ]; then
    json="$(jq -n --arg t "$t" --arg c "$SANDBOX/proj" '{session_id: 7, transcript_path: $t, cwd: $c}')"
  else
    json="$(jq -n --arg s "${c#*:}" --arg t "$t" --arg c "$SANDBOX/proj" '{session_id: $s, transcript_path: $t, cwd: $c}')"
  fi
  quiet "$h" "$json" "unsafe session_id $name" TELEMETRY_EXTRACT="$(stub "unsafe-$name" 'print("{}")')"
  wait_for '[ "$(ls -A "$h/.agents/telemetry" 2>/dev/null)" = "sess-unsafe-$name.json" ]' \
    || fail "unsafe session_id $name: saved $(ls -A "$h/.agents/telemetry" 2>/dev/null)"
  [ "$(ls -A "$h/.agents")" = "$(printf 'bin\nhooks\ntelemetry')" ] || fail "unsafe session_id $name: wrote $(ls -A "$h/.agents")"
  [ "$(ls -A "$h")" = .agents ] || fail "unsafe session_id $name: wrote $(ls -A "$h")"
done
[ ! -e "$SANDBOX/escaped.json" ] || fail "unsafe session_id: wrote $SANDBOX/escaped.json"

# An extractor failing (exit 1 or 2) or printing nothing saves nothing and leaves no temp file.
for c in 'exit1:print("partial"); sys.exit(1)' 'exit2:print("partial"); sys.exit(2)' 'empty:pass'; do
  name="${c%%:*}"
  h="$(home "$name")"
  t="$(transcript "sess-$name")"
  x="$(stub "$name" "${c#*:}")"
  quiet "$h" "$(payload "$t")" "extractor $name" TELEMETRY_EXTRACT="$x"
  wait_for '[ -e "$SANDBOX/marks/$name" ] && [ -z "$(ls -A "$h/.agents/telemetry" 2>/dev/null)" ]' \
    || fail "extractor $name: left $(ls -A "$h/.agents/telemetry" 2>/dev/null)"
done

# A bad settings file falls back to the default (on), quietly.
h="$(home badsettings)"
t="$(transcript sess-bad)"
mkdir -p "$h/.config/dotagents"
echo '{"telemetry": {"auto_save": "maybe"}}' >"$h/.config/dotagents/settings.json"
x="$(stub badsettings 'print("{}")')"
quiet "$h" "$(payload "$t")" "bad settings file" TELEMETRY_EXTRACT="$x"
wait_for '[ -s "$h/.agents/telemetry/sess-bad.json" ]' || fail "bad settings file: no save on the default"

# A payload without cwd: the session's directory is the hook's working directory, passed on as --cwd.
h="$(home nocwd)"
t="$(transcript sess-nocwd)"
x="$(stub nocwd 'print(json.dumps({"argv": sys.argv[1:]}))')"
cd "$SANDBOX/proj"
quiet "$h" "$(jq -n --arg t "$t" '{transcript_path: $t}')" "payload without cwd" TELEMETRY_EXTRACT="$x"
cd - >/dev/null
wait_for '[ -s "$h/.agents/telemetry/sess-nocwd.json" ]' || fail "payload without cwd: no save"
jq -e '.argv[3] == "--cwd" and (.argv[4] | endswith("proj"))' "$h/.agents/telemetry/sess-nocwd.json" >/dev/null 2>&1 \
  || fail "payload without cwd: wrong --cwd: $(cat "$h/.agents/telemetry/sess-nocwd.json" 2>/dev/null)"

# No settings command (~/.agents/bin/settings missing) keeps the default (on).
h="$(home nosettings)"
rm "$h/.agents/bin/settings"
t="$(transcript sess-nosettings)"
quiet "$h" "$(payload "$t")" "no settings command" TELEMETRY_EXTRACT="$(stub nosettings 'print("{}")')"
wait_for '[ -s "$h/.agents/telemetry/sess-nosettings.json" ]' || fail "no settings command: no save on the default"

# Cases that must save nothing, each with a stub extractor that would leave a mark if it ran.
h="$(home off)"
t="$(transcript sess-off)"
env HOME="$h" "$h/.agents/bin/settings" set telemetry auto_save false --machine >/dev/null
quiet "$h" "$(payload "$t")" "Setting off" TELEMETRY_EXTRACT="$(stub off 'print("{}")')"

# The Setting off in the repo the session ran in (the payload's cwd, not the hook's working directory).
h="$(home repooff)"
t="$(transcript sess-repooff)"
mkdir -p "$SANDBOX/offrepo/sub"
git -C "$SANDBOX/offrepo" init -q
env HOME="$h" "$h/.agents/bin/settings" --dir "$SANDBOX/offrepo" set telemetry auto_save false --repo >/dev/null
quiet "$h" "$(payload "$t" "$SANDBOX/offrepo/sub")" "repo Setting off" TELEMETRY_EXTRACT="$(stub repooff 'print("{}")')"

# Neither the session_id nor the transcript's name is a safe file name.
h="$(home neither)"
t="$(transcript "sess neither")"
json="$(jq -n --arg t "$t" --arg c "$SANDBOX/proj" '{session_id: "a/b", transcript_path: $t, cwd: $c}')"
quiet "$h" "$json" "no safe name" TELEMETRY_EXTRACT="$(stub neither 'print("{}")')"

h="$(home malformed)"
quiet "$h" 'not json {' "malformed payload" TELEMETRY_EXTRACT="$(stub malformed 'print("{}")')"
quiet "$h" '' "empty payload" TELEMETRY_EXTRACT="$(stub malformed 'print("{}")')"
quiet "$h" '{"cwd": 3}' "payload without transcript_path" TELEMETRY_EXTRACT="$(stub malformed 'print("{}")')"

h="$(home missing)"
quiet "$h" "$(payload "$SANDBOX/sessions/nowhere.jsonl")" "missing transcript" TELEMETRY_EXTRACT="$(stub missing 'print("{}")')"

# No python3 (or no jq) on PATH: a PATH holding only the other commands the hook and settings use.
# Each is a /bin/sh script running the real one, not a link: on Windows a link to /usr/bin/bash points at a file
# without its .exe, so env fails to run the hook's `#!/usr/bin/env bash` through it (exit 127).
mkdir -p "$SANDBOX/nopy" "$SANDBOX/nojq"
for c in bash env jq git cat dirname basename readlink mkdir mktemp mv rm nohup sed paste tr head grep sleep ls; do
  p="$(command -v "$c")" || continue
  printf '#!/bin/sh\nexec "%s" "$@"\n' "$p" >"$SANDBOX/nopy/$c"
  [ "$c" = jq ] || cp "$SANDBOX/nopy/$c" "$SANDBOX/nojq/$c"
done
chmod +x "$SANDBOX/nopy"/* "$SANDBOX/nojq"/*
h="$(home nopython)"
t="$(transcript sess-nopython)"
quiet "$h" "$(payload "$t")" "no python3" PATH="$SANDBOX/nopy"
h="$(home nojq)"
t="$(transcript sess-nojq)"
quiet "$h" "$(payload "$t")" "no jq" PATH="$SANDBOX/nojq"

# The hook copied without the repo (a remote sandbox): no extractor beside it.
mkdir -p "$SANDBOX/copied"
cp "$HOOK" "$SANDBOX/copied/"
h="$(home copied)"
t="$(transcript sess-copied)"
out="$(env HOME="$h" "$SANDBOX/copied/telemetry-save.sh" <<<"$(payload "$t")" 2>&1)" || fail "missing extractor: exit $?"
[ -z "$out" ] || fail "missing extractor: printed: $out"
quiet "$h" "$(payload "$t")" "TELEMETRY_EXTRACT missing" TELEMETRY_EXTRACT="$SANDBOX/no-such-extract.py"

# An unwritable ~/.agents/telemetry (a file in its place).
h="$(home unwritable)"
t="$(transcript sess-unwritable)"
echo keep >"$h/.agents/telemetry"
quiet "$h" "$(payload "$t")" "unwritable folder" TELEMETRY_EXTRACT="$(stub unwritable 'print("{}")')"

# A last save that does run, so the background work of the cases above has had its turn; then none of them saved.
h="$(home last)"
t="$(transcript sess-last)"
quiet "$h" "$(payload "$t")" "last save" TELEMETRY_EXTRACT="$(stub last 'print("{}")')"
wait_for '[ -s "$h/.agents/telemetry/sess-last.json" ]' || fail "last save: never appeared"
for m in off repooff neither malformed missing unwritable; do [ ! -e "$SANDBOX/marks/$m" ] || fail "$m: the extractor ran"; done
for d in off repooff neither malformed missing nopython nojq copied; do
  [ ! -e "$SANDBOX/$d/.agents/telemetry" ] || fail "$d: started a save"
done
[ "$(cat "$SANDBOX/unwritable/.agents/telemetry")" = keep ] || fail "unwritable folder: the file in its place changed"

[ "$fails" -eq 0 ] || { echo "telemetry-save.test.sh: $fails failure(s)"; exit 1; }
echo "telemetry-save.test.sh: ok"
