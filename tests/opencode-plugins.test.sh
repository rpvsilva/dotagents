#!/usr/bin/env bash
# Loads OpenCode's dotagents plugins (adapters/opencode/hooks/*.ts) under node with a stub plugin context, in a
# throwaway $HOME whose ~/.agents/hooks links the real hook scripts, and fires `execute.before` events at them: which
# calls they reject, with what reason, the folder the hook judges (the call's workdir, else the session's), and that a
# hook that cannot run rejects nothing; and that telemetry-save hands the hook each top-level session whose run ends.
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

# A hook script that is missing rejects nothing, as in Claude Code.
rm "$home/.agents/hooks/guard-secrets.sh"
check adapters/opencode/hooks/guard-secrets.ts "$P	shell	{\"command\": \"cat secrets/token.txt\"}" "allow"

[ "$fails" -eq 0 ] || { echo "opencode-plugins.test.sh: $fails failure(s)"; exit 1; }
echo "opencode-plugins.test.sh: ok"
