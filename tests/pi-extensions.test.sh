#!/usr/bin/env bash
# Loads Pi's dotagents extensions (adapters/pi/hooks/*.ts, adapters/pi/global/agent-identity.ts) under node with a
# stub `pi`, in a throwaway $HOME whose ~/.agents/hooks links the real hook scripts, and fires tool_call events at
# them: which calls they block, with what reason, and that a hook that cannot run blocks nothing. Without node 22.6+
# (which runs .ts) it is skipped.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# node strips TypeScript types from 23.6 on, and from 22.6 behind --experimental-strip-types.
node_args=()
if ! command -v node >/dev/null; then
  echo "pi-extensions.test.sh: skipped (node not installed; install node 22.6+)"
  exit 0
fi
v="$(node -p process.versions.node | tr -d '\r')"
major="${v%%.*}" minor="${v#*.}"
minor="${minor%%.*}"
if [ "$major" -gt 23 ] || { [ "$major" -eq 23 ] && [ "$minor" -ge 6 ]; }; then
  :
elif [ "$major" -eq 23 ] || { [ "$major" -eq 22 ] && [ "$minor" -ge 6 ]; }; then
  node_args=(--experimental-strip-types)
else
  echo "pi-extensions.test.sh: skipped (node $v cannot run .ts; install node 22.6+)"
  exit 0
fi

home="$SANDBOX/home"
mkdir -p "$home/.agents/hooks"
for f in "$REPO"/scripts/hooks/*.sh "$REPO/scripts/hooks/secret-patterns.txt"; do ln -s "$f" "$home/.agents/hooks/${f##*/}"; done
git init -q "$SANDBOX/gated" && touch "$SANDBOX/gated/.review-gate.yml"
mkdir -p "$SANDBOX/plain"

# Fires each case at extension $1: lines of `<cwd> TAB <toolName> TAB <input JSON>`, one result line each:
# `allow` or `block: <reason>`.
fire() {
  HOME="$home" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/fire.mjs" "$1"
}
cat >"$SANDBOX/fire.mjs" <<'EOF'
import { readFileSync } from "node:fs";
const ext = (await import(process.argv[2])).default;
const handlers = {};
ext({ on: (event, fn) => { handlers[event] = fn; } });
for (const line of readFileSync(0, "utf8").split("\n")) {
  if (!line) continue;
  const [cwd, toolName, input] = line.split("\t");
  const r = await handlers.tool_call({ type: "tool_call", toolCallId: "t", toolName, input: JSON.parse(input) }, { cwd });
  console.log(r?.block ? `block: ${r.reason}` : "allow");
}
EOF

# $1 the extension, then pairs of a case line and the wanted result's start.
check() {
  local ext="$1" cases="" wants=() got i=0
  shift
  while [ $# -gt 0 ]; do cases+="$1"$'\n'; wants+=("$2"); shift 2; done
  got="$(fire "$REPO/$ext" <<<"$cases" 2>&1)" || { fail "$ext: node failed: $got"; return; }
  while IFS= read -r line; do
    case "$line" in "${wants[$i]}"*) ;; *) fail "$ext case $((i + 1)): wanted '${wants[$i]}', got '$line'" ;; esac
    i=$((i + 1))
  done <<<"$got"
  [ "$i" -eq "${#wants[@]}" ] || fail "$ext: $i results for ${#wants[@]} cases: $got"
}

P="$SANDBOX/plain" G="$SANDBOX/gated"
check adapters/pi/hooks/guard-secrets.ts \
  "$P	bash	{\"command\": \"cat secrets/token.txt\"}" "block: guard-secrets: the command names secrets/token.txt" \
  "$P	read	{\"path\": \"secrets/token.txt\"}" "block: guard-secrets:" \
  "$P	edit	{\"path\": \"config/id_rsa\", \"edits\": []}" "block: guard-secrets:" \
  "$P	grep	{\"pattern\": \"x\", \"path\": \"secrets/a\"}" "block: guard-secrets:" \
  "$P	read	{\"path\": \"README.md\"}" "allow" \
  "$P	bash	{\"command\": \"ls src\"}" "allow" \
  "$P	grep	{\"pattern\": \"x\"}" "allow" \
  "$P	mcp__x__y	{\"path\": \"secrets/a\"}" "allow"
check adapters/pi/hooks/guard-merge.ts \
  "$G	bash	{\"command\": \"gh pr merge 1 --squash\"}" "block: guard-merge:" \
  "$G	bash	{\"command\": \"git push origin main\"}" "block: guard-merge:" \
  "$G	bash	{\"command\": \"git status\"}" "allow" \
  "$P	bash	{\"command\": \"gh pr merge 1\"}" "allow" \
  "$G	read	{\"path\": \"x\"}" "allow"
check adapters/pi/global/agent-identity.ts \
  "$P	bash	{\"command\": \"gh pr review 7 --approve\"}" "block: gh pr review:" \
  "$P	bash	{\"command\": \"GH_TOKEN=x gh pr review 7\"}" "block: gh pr review:" \
  "$P	bash	{\"command\": \"echo hi && gh auth token\"}" "block: gh auth token:" \
  "$P	bash	{\"command\": \"(gh auth token)\"}" "block: gh auth token:" \
  "$P	bash	{\"command\": \"gh pr view 7\"}" "allow" \
  "$P	bash	{\"command\": \"echo gh pr review\"}" "allow" \
  "$P	read	{\"path\": \"x\"}" "allow"

# telemetry-save: on session_shutdown it hands the hook the session as SessionEnd JSON with .tool "pi"; a session with
# no file runs nothing. A stub hook records what it got.
cat >"$SANDBOX/shutdown.mjs" <<'EOF'
const ext = (await import(process.argv[2])).default;
const handlers = {};
ext({ on: (event, fn) => { handlers[event] = fn; } });
const file = process.argv[3] || undefined;
await handlers.session_shutdown({ type: "session_shutdown" },
  { cwd: "/w", sessionManager: { getSessionFile: () => file, getSessionId: () => "sid" } });
EOF
rm "$home/.agents/hooks/telemetry-save.sh"
printf '#!/usr/bin/env bash\ncat >"%s"\n' "$SANDBOX/telemetry.got" >"$home/.agents/hooks/telemetry-save.sh"
chmod +x "$home/.agents/hooks/telemetry-save.sh"
HOME="$home" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/shutdown.mjs" \
  "$REPO/adapters/pi/hooks/telemetry-save.ts" "" || fail "telemetry-save: node failed with no session file"
[ ! -e "$SANDBOX/telemetry.got" ] || fail "telemetry-save: ran the hook for a session with no file"
HOME="$home" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/shutdown.mjs" \
  "$REPO/adapters/pi/hooks/telemetry-save.ts" "/s/x_sid.jsonl" || fail "telemetry-save: node failed"
jq -e '. == {transcript_path: "/s/x_sid.jsonl", session_id: "sid", cwd: "/w", tool: "pi"}' "$SANDBOX/telemetry.got" >/dev/null 2>&1 \
  || fail "telemetry-save: the hook got $(cat "$SANDBOX/telemetry.got" 2>/dev/null)"
rm "$home/.agents/hooks/telemetry-save.sh"

# update-check: on a fresh session_start (startup, new) it shows the hook's .systemMessage with ctx.ui.notify; a resume,
# fork or reload, no line, a failing hook or no UI shows nothing. A stub hook prints what $SANDBOX/update.out holds.
cat >"$SANDBOX/start.mjs" <<'EOF2'
const ext = (await import(process.argv[2])).default;
const handlers = {};
ext({ on: (event, fn) => { handlers[event] = fn; } });
const ui = process.argv[4] === "noui" ? undefined : { notify: (m, l) => console.log(`notify ${l}: ${m}`) };
await handlers.session_start({ type: "session_start", reason: process.argv[3] }, { cwd: "/w", ui });
EOF2
rm "$home/.agents/hooks/update-check.sh"
# shellcheck disable=SC2016 # the stub's $(...) runs in the stub, not here
printf '#!/usr/bin/env bash\ncat >"%s"\ncat "%s"\nexit "$(cat "%s" 2>/dev/null || echo 0)"\n' \
  "$SANDBOX/update.got" "$SANDBOX/update.out" "$SANDBOX/update.rc" >"$home/.agents/hooks/update-check.sh"
chmod +x "$home/.agents/hooks/update-check.sh"
start() { HOME="$home" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/start.mjs" "$REPO/adapters/pi/hooks/update-check.ts" "$@"; }
echo '{"systemMessage":"dotagents 2.1.0 is out (you have 2.0.0): run /r/install.sh --update"}' >"$SANDBOX/update.out"
for reason in startup new; do
  out="$(start "$reason")" || fail "update-check: node failed on $reason"
  [ "$out" = "notify info: dotagents 2.1.0 is out (you have 2.0.0): run /r/install.sh --update" ] ||
    fail "update-check on $reason showed: $out"
done
jq -e '.hook_event_name == "SessionStart" and .source == "new" and .cwd == "/w"' "$SANDBOX/update.got" >/dev/null 2>&1 ||
  fail "update-check: the hook got $(cat "$SANDBOX/update.got" 2>/dev/null)"
for reason in resume fork reload; do
  rm -f "$SANDBOX/update.got"
  out="$(start "$reason")" || fail "update-check: node failed on $reason"
  [ -z "$out" ] && [ ! -e "$SANDBOX/update.got" ] || fail "update-check on $reason ran the hook or showed: $out"
done
out="$(start startup noui)" || fail "update-check: node failed with no UI"
[ -z "$out" ] || fail "update-check with no UI showed: $out"
: >"$SANDBOX/update.out"
out="$(start startup)" || fail "update-check: node failed with no line"
[ -z "$out" ] || fail "update-check with no line showed: $out"
echo '{"systemMessage":"x"}' >"$SANDBOX/update.out"
echo 1 >"$SANDBOX/update.rc"
out="$(start startup)" || fail "update-check: node failed with a failing hook"
[ -z "$out" ] || fail "update-check with a failing hook showed: $out"
rm "$home/.agents/hooks/update-check.sh"
out="$(start startup)" || fail "update-check: node failed with no hook script"
[ -z "$out" ] || fail "update-check with no hook script showed: $out"

# A hook script that is missing blocks nothing, as in Claude Code.
rm "$home/.agents/hooks/guard-secrets.sh"
check adapters/pi/hooks/guard-secrets.ts "$P	bash	{\"command\": \"cat secrets/token.txt\"}" "allow"

[ "$fails" -eq 0 ] || { echo "pi-extensions.test.sh: $fails failure(s)"; exit 1; }
echo "pi-extensions.test.sh: ok"
