#!/usr/bin/env bash
# Loads OpenCode's dotagents plugins (adapters/opencode/hooks/*.ts and the TUI plugins */tui.ts) under node with a stub plugin context, in a
# throwaway $HOME whose ~/.agents/hooks links the real hook scripts, and fires `execute.before` events at them: which
# calls they reject, with what reason, the folder the hook judges (the call's workdir, else the session's), and that a
# hook that cannot run rejects nothing; that telemetry-save hands the hook each top-level session whose run ends; and that update-check's TUI plugin
# shows the hook's line as a toast.
# Without node 22.6+ (which runs .ts) it is skipped.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# node strips TypeScript types from 23.6 on, and from 22.6 behind --experimental-strip-types.
node_args=()
if ! command -v node >/dev/null; then
  echo "opencode-plugins.test.sh: skipped (node not installed; install node 22.6+)"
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
  echo "opencode-plugins.test.sh: skipped (node $v cannot run .ts; install node 22.6+)"
  exit 0
fi

home="$SANDBOX/home"
mkdir -p "$home/.agents/hooks"
for f in "$REPO"/scripts/hooks/*.sh "$REPO/scripts/hooks/secret-patterns.txt"; do ln -s "$f" "$home/.agents/hooks/${f##*/}"; done
git init -q "$SANDBOX/gated" && touch "$SANDBOX/gated/.review-gate.yml"
mkdir -p "$SANDBOX/plain"

# Fires each case at plugin $1: lines of `<session folder> TAB <tool> TAB <input JSON>`, one result line each: `allow`
# or `block: <reason>`. Each case sets the plugin up afresh in its session folder, as OpenCode does per directory.
fire() {
  HOME="$home" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/fire.mjs" "$1"
}
cat >"$SANDBOX/fire.mjs" <<'EOF'
import { readFileSync } from "node:fs";
const plugin = (await import(process.argv[2])).default;
if (typeof plugin?.id !== "string" || typeof plugin?.setup !== "function") throw new Error("not a V2 plugin: no id or setup");
for (const line of readFileSync(0, "utf8").split("\n")) {
  if (!line) continue;
  const [directory, tool, input] = line.split("\t");
  const hooks = {};
  await plugin.setup({ location: { directory }, tool: { hook: async (name, fn) => { hooks[name] = fn; } } });
  try {
    await hooks["execute.before"]({ tool, input: JSON.parse(input), codemode: false, sessionID: "s", agent: "build" });
    console.log("allow");
  } catch (e) {
    console.log(`block: ${e.message}`);
  }
}
EOF

# $1 the plugin, then pairs of a case line and the wanted result's start.
check() {
  local plugin="$1" cases="" wants=() got i=0
  shift
  while [ $# -gt 0 ]; do cases+="$1"$'\n'; wants+=("$2"); shift 2; done
  got="$(fire "$REPO/$plugin" <<<"$cases" 2>&1)" || { fail "$plugin: node failed: $got"; return; }
  while IFS= read -r line; do
    case "$line" in "${wants[$i]}"*) ;; *) fail "$plugin case $((i + 1)): wanted '${wants[$i]}', got '$line'" ;; esac
    i=$((i + 1))
  done <<<"$got"
  [ "$i" -eq "${#wants[@]}" ] || fail "$plugin: $i results for ${#wants[@]} cases: $got"
}

P="$SANDBOX/plain" G="$SANDBOX/gated"
check adapters/opencode/hooks/guard-secrets.ts \
  "$P	shell	{\"command\": \"cat secrets/token.txt\"}" "block: guard-secrets: the command names secrets/token.txt" \
  "$P	read	{\"path\": \"secrets/token.txt\"}" "block: guard-secrets:" \
  "$P	edit	{\"path\": \"config/id_rsa\", \"oldString\": \"a\", \"newString\": \"b\"}" "block: guard-secrets:" \
  "$P	write	{\"path\": \".env\", \"content\": \"x\"}" "block: guard-secrets:" \
  "$P	grep	{\"pattern\": \"x\", \"path\": \"secrets/a\"}" "block: guard-secrets:" \
  "$P	glob	{\"pattern\": \"*\", \"path\": \"secrets/keys\"}" "block: guard-secrets:" \
  "$P	read	{\"path\": \"README.md\"}" "allow" \
  "$P	shell	{\"command\": \"ls src\"}" "allow" \
  "$P	grep	{\"pattern\": \"x\"}" "allow" \
  "$P	context7_query	{\"path\": \"secrets/a\"}" "allow"
check adapters/opencode/hooks/guard-merge.ts \
  "$G	shell	{\"command\": \"gh pr merge 1 --squash\"}" "block: guard-merge:" \
  "$G	shell	{\"command\": \"git push origin main\"}" "block: guard-merge:" \
  "$G	shell	{\"command\": \"git status\"}" "allow" \
  "$P	shell	{\"command\": \"gh pr merge 1\"}" "allow" \
  "$P	shell	{\"command\": \"gh pr merge 1\", \"workdir\": \"$G\"}" "block: guard-merge:" \
  "$G	shell	{\"command\": \"gh pr merge 1\", \"workdir\": \"$P\"}" "allow" \
  "$G	read	{\"path\": \"x\"}" "allow"

# telemetry-save: on each end of a top-level session's run it hands the hook the database and the session as SessionEnd
# JSON with .tool "opencode"; a subagent's session, another event, and a session that cannot be read run nothing. A
# stub hook appends what it got, one line per call.
cat >"$SANDBOX/events.mjs" <<'EOF'
const plugin = (await import(process.argv[2])).default;
const sessions = {
  ses_root: { id: "ses_root", location: { directory: "/w/root" } },
  ses_kid: { id: "ses_kid", parentID: "ses_root", location: { directory: "/w/root" } },
};
const events = [
  { type: "session.execution.started", data: { sessionID: "ses_root" } },
  { type: "session.execution.succeeded", data: { sessionID: "ses_kid" } },
  { type: "session.execution.succeeded", data: { sessionID: "ses_root" } },
  { type: "session.execution.succeeded", data: { sessionID: "ses_gone" } },
  { type: "session.execution.interrupted", data: { sessionID: "ses_root" } },
];
let ended;
const finished = new Promise((resolve) => (ended = resolve));
const dispose = await plugin.setup({
  location: { directory: "/w" },
  session: { get: async ({ sessionID }) => { if (!sessions[sessionID]) throw new Error("no session"); return sessions[sessionID]; } },
  event: { subscribe: async function* () { for (const e of events) yield e; ended(); } },
});
await finished;
await new Promise((resolve) => setTimeout(resolve, 200));
await dispose?.();
EOF
rm "$home/.agents/hooks/telemetry-save.sh"
printf '#!/usr/bin/env bash\ncat >>"%s"; echo >>"%s"\n' "$SANDBOX/telemetry.got" "$SANDBOX/telemetry.got" >"$home/.agents/hooks/telemetry-save.sh"
chmod +x "$home/.agents/hooks/telemetry-save.sh"
HOME="$home" XDG_DATA_HOME="$SANDBOX/data" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/events.mjs" \
  "$REPO/adapters/opencode/hooks/telemetry-save.ts" || fail "telemetry-save: node failed"
want='{"transcript_path":"'"$SANDBOX"'/data/opencode/opencode.db","session_id":"ses_root","cwd":"/w/root","tool":"opencode"}'
[ "$(jq -c . "$SANDBOX/telemetry.got" 2>/dev/null)" = "$want"$'\n'"$want" ] ||
  fail "telemetry-save: the hook got $(cat "$SANDBOX/telemetry.got" 2>/dev/null), want two of $want"
rm "$home/.agents/hooks/telemetry-save.sh"

# update-check, a TUI plugin: its setup runs the hook and shows its .systemMessage as an info toast; no line, a failing
# hook, no hook script or no toast API shows nothing. A stub hook prints what $SANDBOX/update.out holds.
cat >"$SANDBOX/tui.mjs" <<'EOF2'
const plugin = (await import(process.argv[2])).default;
const ui = process.argv[3] === "noui" ? {} : { toast: { show: (t) => console.log(`toast ${t.variant}: ${t.message}`) } };
plugin.setup({ location: { directory: "/w" }, ui });
await new Promise((resolve) => setTimeout(resolve, 500));
EOF2
rm "$home/.agents/hooks/update-check.sh"
# shellcheck disable=SC2016 # the stub's $(...) runs in the stub, not here
printf '#!/usr/bin/env bash\ncat >"%s"\ncat "%s"\nexit "$(cat "%s" 2>/dev/null || echo 0)"\n' \
  "$SANDBOX/update.got" "$SANDBOX/update.out" "$SANDBOX/update.rc" >"$home/.agents/hooks/update-check.sh"
chmod +x "$home/.agents/hooks/update-check.sh"
tui() { HOME="$home" node ${node_args[@]+"${node_args[@]}"} --no-warnings "$SANDBOX/tui.mjs" "$REPO/adapters/opencode/hooks/update-check/tui.ts" "$@"; }
echo '{"systemMessage":"dotagents 2.1.0 is out (you have 2.0.0): run /r/install.sh --update"}' >"$SANDBOX/update.out"
out="$(tui)" || fail "update-check: node failed"
[ "$out" = "toast info: dotagents 2.1.0 is out (you have 2.0.0): run /r/install.sh --update" ] || fail "update-check showed: $out"
jq -e '.hook_event_name == "SessionStart" and .source == "startup" and .cwd == "/w"' "$SANDBOX/update.got" >/dev/null 2>&1 ||
  fail "update-check: the hook got $(cat "$SANDBOX/update.got" 2>/dev/null)"
rm -f "$SANDBOX/update.got"
out="$(tui noui)" || fail "update-check: node failed with no toast API"
[ -z "$out" ] && [ ! -e "$SANDBOX/update.got" ] || fail "update-check with no toast API ran the hook or showed: $out"
: >"$SANDBOX/update.out"
out="$(tui)" || fail "update-check: node failed with no line"
[ -z "$out" ] || fail "update-check with no line showed: $out"
echo '{"systemMessage":"x"}' >"$SANDBOX/update.out"
echo 1 >"$SANDBOX/update.rc"
out="$(tui)" || fail "update-check: node failed with a failing hook"
[ -z "$out" ] || fail "update-check with a failing hook showed: $out"
rm "$home/.agents/hooks/update-check.sh"
out="$(tui)" || fail "update-check: node failed with no hook script"
[ -z "$out" ] || fail "update-check with no hook script showed: $out"

# A hook script that is missing rejects nothing, as in Claude Code.
rm "$home/.agents/hooks/guard-secrets.sh"
check adapters/opencode/hooks/guard-secrets.ts "$P	shell	{\"command\": \"cat secrets/token.txt\"}" "allow"

[ "$fails" -eq 0 ] || { echo "opencode-plugins.test.sh: $fails failure(s)"; exit 1; }
echo "opencode-plugins.test.sh: ok"
