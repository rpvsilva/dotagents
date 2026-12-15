#!/usr/bin/env bash
# Runs install.sh then uninstall.sh against a throwaway $HOME and checks only dotagents' own changes are undone.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0
# Git Bash on Windows copies on `ln -s` unless told otherwise, as install.sh knows; the foreign link must be a link.
export MSYS="${MSYS:+$MSYS }winsymlinks:nativestrict"

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

install() { HOME="$1" DOTAGENTS_SKIP_PLUGINS=1 XDG_CONFIG_HOME="" "$REPO/install.sh" "${@:2}" >/dev/null; }
uninstall() { HOME="$1" DOTAGENTS_SKIP_PLUGINS=1 XDG_CONFIG_HOME="" "$REPO/uninstall.sh" "${@:2}"; }

# Every group, personal included: what a full install names, since a bare one leaves personal out.
every=()
while IFS=$'\t' read -r g _; do every+=("$g"); done < <("$REPO/scripts/parts.sh" groups)

# Every symlink under $1 that points into the repo or at a dotagents path.
ours() { find "$1" -type l -exec sh -c 'for l; do case "$(readlink "$l")" in "$0"/*|*/.agents/*) echo "$l";; esac; done' "$REPO" {} +; }

# Prints every file under $1 with its content or link target, so two states can be compared.
state() {
  local f
  find "$1" \( -type f -o -type l \) -not -path "*/.dotagents-backup/*" | sort | while read -r f; do
    if [ -L "$f" ]; then echo "$f -> $(readlink "$f")"; else echo "$f:"; cat "$f"; fi
  done
}

# A home with things that are not dotagents', next to which install.sh puts its own.
home="$SANDBOX/all"
mkdir -p "$home/.claude" "$home/.codex" "$home/.cursor" "$home/.agents/skills" "$home/.config/dotagents" "$SANDBOX/other"
echo "old instructions" >"$home/.claude/CLAUDE.md"
echo '{"model": "opus", "permissions": {"deny": ["Bash(rm:*)"]}}' >"$home/.claude/settings.json"
echo '{"version": 1, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "orca"}]}]}}' >"$home/.cursor/hooks.json"
echo '{"mcpServers": {"mine": {"url": "https://example.com"}}}' >"$home/.cursor/mcp.json"
printf 'model = "o3"\n' >"$home/.codex/config.toml"
ln -s "$SANDBOX/other" "$home/.agents/skills/foreign"
echo "KEY=value" >"$home/.config/dotagents/mcp.env"
install "$home" all "${every[@]}"
# The line install.sh writes with codex on PATH (skipped here): uninstalling every part removes it and its emptied table.
printf '\n[features]\nomit_skill_descriptions = false\n' >>"$home/.codex/config.toml"

# Dry run: prints the plan, changes nothing.
before="$(state "$home")"
out="$(uninstall "$home" --dry-run)"
[ "$before" = "$(state "$home")" ] || fail "--dry-run changed files"
grep -q "would remove $home/.claude/CLAUDE.md" <<<"$out" || fail "--dry-run did not list CLAUDE.md"

uninstall "$home" all >"$SANDBOX/all.out" || fail "uninstall all exited non-zero: $(cat "$SANDBOX/all.out")"

left="$(ours "$home")"
[ -z "$left" ] || fail "links left behind: $left"
[ ! -e "$home/.agents/hooks" ] || fail "$home/.agents/hooks left behind"
[ "$(cat "$home/.claude/CLAUDE.md")" = "old instructions" ] || fail "original CLAUDE.md not restored"
[ -L "$home/.agents/skills/foreign" ] || fail "foreign skill link removed"
jq -e '. == {"model": "opus", "permissions": {"deny": ["Bash(rm:*)"]}}' "$home/.claude/settings.json" >/dev/null ||
  fail "Claude settings not back to the user's own: $(cat "$home/.claude/settings.json")"
jq -e '. == {"version": 1, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "orca"}]}]}}' "$home/.cursor/hooks.json" >/dev/null ||
  fail "Cursor hooks not back to the user's own: $(cat "$home/.cursor/hooks.json")"
jq -e '. == {"mcpServers": {"mine": {"url": "https://example.com"}}}' "$home/.cursor/mcp.json" >/dev/null ||
  fail "Cursor MCP servers not back to the user's own: $(cat "$home/.cursor/mcp.json")"
[ "$(cat "$home/.codex/config.toml")" = 'model = "o3"' ] || fail "Codex config not back to the user's own: $(cat "$home/.codex/config.toml")"
[ ! -e "$home/.codex/hooks.json" ] || ! jq -e '.. | strings | select(test("\\.agents/hooks/"))' "$home/.codex/hooks.json" >/dev/null ||
  fail "Codex hooks still call dotagents"
[ -e "$home/.config/dotagents/mcp.env" ] || fail "data deleted without --purge"
[ -d "$home/.dotagents-backup" ] || fail "backups deleted"

# Second run: nothing to do.
out="$(uninstall "$home" all)"
if grep -qE "removed|restored|deleted" <<<"$out"; then fail "second run changed something: $out"; fi

# --purge deletes dotagents' data but keeps the backups.
mkdir -p "$home/.agents/telemetry"
uninstall "$home" --purge >/dev/null
[ ! -e "$home/.config/dotagents" ] || fail "--purge kept ~/.config/dotagents"
[ ! -e "$home/.agents/telemetry" ] || fail "--purge kept ~/.agents/telemetry"
[ -d "$home/.dotagents-backup" ] || fail "--purge deleted backups"

# One tool: its links go, the shared ones stay for the others.
home="$SANDBOX/claude"
mkdir -p "$home/.claude"
install "$home" claude
uninstall "$home" claude >/dev/null
[ -z "$(ours "$home/.claude")" ] || fail "uninstall claude left Claude links"
[ -L "$home/.agents/hooks/lib.sh" ] || fail "uninstall claude removed the shared links"

# A home from before per-file hook links: its ~/.agents/hooks folder link is removed too, and nothing in the repo.
home="$SANDBOX/old"
mkdir -p "$home/.agents"
ln -s "$REPO/scripts/hooks" "$home/.agents/hooks"
uninstall "$home" all >/dev/null
[ ! -e "$home/.agents/hooks" ] && [ ! -L "$home/.agents/hooks" ] || fail "old ~/.agents/hooks folder link left behind"
[ -f "$REPO/scripts/hooks/lib.sh" ] || fail "uninstall removed a file in the repo through the old folder link"

# Unknown target exits non-zero.
if uninstall "$home" nope >/dev/null 2>&1; then fail "unknown target exited 0"; fi
out="$(uninstall "$home" nope 2>&1)" && rc=0 || rc=$?
{ [ "$rc" -eq 1 ] && grep -q "^usage:" <<<"$out"; } || fail "unknown word: want usage and exit 1, got $rc: $out"
out="$(uninstall "$home" --nope 2>&1)" && rc=0 || rc=$?
{ [ "$rc" -eq 1 ] && grep -q "^usage:" <<<"$out"; } || fail "unknown option: want usage and exit 1, got $rc: $out"

# A second tool word: usage, exit 1, nothing removed.
home="$SANDBOX/twotools"
mkdir -p "$home/.claude" "$home/.codex"
install "$home" claude
install "$home" codex
before="$(state "$home")"
out="$(uninstall "$home" claude codex 2>&1)" && rc=0 || rc=$?
{ [ "$rc" -eq 1 ] && grep -q "^usage:" <<<"$out"; } || fail "two tool words: want usage and exit 1, got $rc: $out"
[ "$before" = "$(state "$home")" ] || fail "uninstall claude codex changed files"

# A home from before per-file hook links, with telemetry: the hooks reachable through the folder link count as
# installed, so telemetry, which telemetry-save requires, stays.
home="$SANDBOX/oldsel"
mkdir -p "$home/.claude"
install "$home" claude small-tools
rm -rf "$home/.agents/hooks"
ln -s "$REPO/scripts/hooks" "$home/.agents/hooks"
out="$(uninstall "$home" telemetry)"
[ -L "$home/.agents/skills/telemetry" ] || fail "uninstall telemetry under the old folder link removed it while telemetry-save requires it"
grep -q "^kept telemetry:" <<<"$out" || fail "uninstall telemetry under the old folder link did not say why it kept it: $out"

# Every link under $1 whose target is gone.
dangling() { find "$1" -type l ! -exec test -e {} \; -print; }

# Removing a group keeps the parts another installed group still requires.
home="$SANDBOX/pr-loop"
mkdir -p "$home/.claude" "$home/.codex" "$home/.cursor"
install "$home" pr-loop epics
uninstall "$home" pr-loop >"$SANDBOX/pr-loop.out" || fail "uninstall pr-loop exited non-zero: $(cat "$SANDBOX/pr-loop.out")"
for s in review-pr ship-pr fix-pr build-epic; do
  [ -L "$home/.agents/skills/$s" ] && [ -L "$home/.claude/skills/$s" ] || fail "uninstall pr-loop removed $s, which epics requires"
done
for a in pr-fixer pr-reviewer; do
  [ -L "$home/.claude/agents/$a.md" ] && [ -L "$home/.codex/agents/$a.toml" ] && [ -L "$home/.cursor/agents/$a.md" ] ||
    fail "uninstall pr-loop removed agent $a, which epics requires"
done
for s in address-review renovate-prs; do
  [ ! -e "$home/.agents/skills/$s" ] && [ ! -L "$home/.claude/skills/$s" ] || fail "uninstall pr-loop kept $s"
done
[ -L "$home/.agents/skills/_shared" ] && [ -L "$home/.agents/hooks/lib.sh" ] || fail "uninstall pr-loop removed core"
[ -z "$(dangling "$home")" ] || fail "uninstall pr-loop left dangling links: $(dangling "$home")"
# A tool word with a selection: that tool's links of the selected parts go; the other tools' and the shared ones stay.
uninstall "$home" cursor to-epic >/dev/null
[ ! -L "$home/.cursor/agents/source-reader.md" ] || fail "uninstall cursor to-epic kept Cursor's source-reader"
[ -L "$home/.claude/agents/source-reader.md" ] && [ -L "$home/.codex/agents/source-reader.toml" ] && [ -L "$home/.agents/skills/to-epic" ] ||
  fail "uninstall cursor to-epic removed another tool's or the shared links"
# A skill named alone takes its subagents with it.
uninstall "$home" to-epic >/dev/null
[ ! -L "$home/.agents/skills/to-epic" ] && [ ! -L "$home/.claude/agents/source-reader.md" ] && [ ! -L "$home/.codex/agents/source-reader.toml" ] ||
  fail "uninstall to-epic kept the skill or its source-reader agent"
# build-epic's launcher stays while build-epic does (tune-tests requires it), and goes with the epics group.
[ -L "$home/.agents/bin/build-epic" ] || fail "uninstall pr-loop or to-epic removed the build-epic launcher"
uninstall "$home" epics >/dev/null
[ ! -L "$home/.agents/bin/build-epic" ] || fail "uninstall epics kept the build-epic launcher"
[ -z "$(dangling "$home")" ] || fail "uninstall epics left dangling links: $(dangling "$home")"

# Removing the hooks group drops its links and config entries, and keeps remote, the other hooks and a foreign hook.
home="$SANDBOX/hooks"
mkdir -p "$home/.claude" "$home/.codex" "$home/.cursor"
echo '{"version": 1, "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "orca"}]}]}}' >"$home/.cursor/hooks.json"
echo '{"model": "opus"}' >"$home/.claude/settings.json"
install "$home" remote safety-hooks small-tools
before="$(state "$home")"
out="$(uninstall "$home" --dry-run safety-hooks)"
[ "$before" = "$(state "$home")" ] || fail "--dry-run safety-hooks changed files"
grep -q "would remove $home/.agents/hooks/guard-merge.sh" <<<"$out" || fail "--dry-run safety-hooks did not list guard-merge.sh: $out"
grep -q "would edit $home/.claude/settings.json" <<<"$out" || fail "--dry-run safety-hooks did not list settings.json: $out"
# One hook alone: the hooks beside it in the same arrays stay.
uninstall "$home" guard-merge >/dev/null
for f in "$home/.claude/settings.json" "$home/.codex/hooks.json" "$home/.cursor/hooks.json"; do
  { ! grep -q "guard-merge.sh" "$f" && grep -q "guard-secrets.sh" "$f"; } || fail "uninstall guard-merge: want guard-secrets kept and guard-merge gone in $f"
done
grep -q "allow-task-cleanup.sh" "$home/.claude/settings.json" || fail "uninstall guard-merge dropped allow-task-cleanup"
uninstall "$home" safety-hooks >"$SANDBOX/hooks.out" || fail "uninstall safety-hooks exited non-zero: $(cat "$SANDBOX/hooks.out")"
for h in guard-merge guard-secrets allow-task-cleanup; do
  [ ! -L "$home/.agents/hooks/$h.sh" ] || fail "uninstall safety-hooks kept the $h.sh link"
  for f in "$home/.claude/settings.json" "$home/.codex/hooks.json" "$home/.cursor/hooks.json"; do
    [ ! -e "$f" ] || ! grep -q "$h.sh" "$f" || fail "uninstall safety-hooks kept $h in $f"
  done
done
for l in .agents/bin/remote-agent .agents/skills/remote-subagents .claude/skills/remote-subagents \
  .agents/hooks/telemetry-save.sh .agents/hooks/lib.sh; do
  [ -L "$home/$l" ] || fail "uninstall safety-hooks removed $l"
done
jq -e '.model == "opus" and any(.hooks.SessionEnd[].hooks[]; .command | test("telemetry-save"))' "$home/.claude/settings.json" >/dev/null ||
  fail "uninstall safety-hooks dropped another hook or a setting: $(cat "$home/.claude/settings.json")"
jq -e '.version == 1 and .hooks.Stop == [{"hooks": [{"type": "command", "command": "orca"}]}]
  and (.hooks | keys) == ["Stop", "sessionEnd"] and (.hooks.sessionEnd | length) == 1
  and (.hooks.sessionEnd[0].command | test("telemetry-save"))' "$home/.cursor/hooks.json" >/dev/null ||
  fail "uninstall safety-hooks did not leave Cursor's foreign hook and telemetry hook alone: $(cat "$home/.cursor/hooks.json")"
[ -z "$(dangling "$home")" ] || fail "uninstall safety-hooks left dangling links: $(dangling "$home")"

# A part another installed part requires stays, even when named.
# --purge with a selection keeps dotagents' data, and says so.
mkdir -p "$home/.config/dotagents" "$home/.agents/telemetry"
out="$(uninstall "$home" --purge telemetry)"
[ -L "$home/.agents/skills/telemetry" ] || fail "uninstall telemetry removed it while telemetry-save requires it"
grep -q "^kept telemetry:" <<<"$out" || fail "uninstall telemetry did not say why it kept it: $out"
[ -d "$home/.config/dotagents" ] && [ -d "$home/.agents/telemetry" ] || fail "--purge with a selection deleted data"
grep -q "purge applies to a full uninstall only" <<<"$out" || fail "--purge with a selection did not say it kept the data: $out"
# Removing remote leaves nothing dangling, a stale link to remote-runs (the mod agent-flow replaced) included.
ln -s "$REPO/adapters/claude/mods/remote-runs" "$home/.claude/skills/remote-runs"
uninstall "$home" remote >/dev/null
[ ! -L "$home/.claude/skills/remote-runs" ] || fail "uninstall remote kept the stale remote-runs link"
[ ! -L "$home/.agents/bin/remote-agent" ] || fail "uninstall remote kept its links"
[ -z "$(dangling "$home")" ] || fail "uninstall remote left dangling links: $(dangling "$home")"

# A Claude attribution byline the user changed survives install and uninstall; the one dotagents emptied goes.
home="$SANDBOX/byline"
mkdir -p "$home/.claude"
echo '{"attribution": {"commit": "Assisted-by: me"}}' >"$home/.claude/settings.json"
install "$home" claude personal
jq -e '.attribution == {"commit": "Assisted-by: me", "pr": ""}' "$home/.claude/settings.json" >/dev/null ||
  fail "install personal did not keep the user's commit byline and empty the PR one: $(cat "$home/.claude/settings.json")"
uninstall "$home" claude personal >/dev/null
jq -e '.attribution == {"commit": "Assisted-by: me"}' "$home/.claude/settings.json" >/dev/null ||
  fail "uninstall personal did not keep the user's commit byline alone: $(cat "$home/.claude/settings.json")"

# Pi: removing the remote group from Pi drops remote-subagents' two links and the intercom setting, and keeps the user's own config key.
home="$SANDBOX/pi"
mkdir -p "$home/.pi/agent/extensions/subagent"
echo '{"asyncByDefault": true}' >"$home/.pi/agent/extensions/subagent/config.json"
install "$home" pi remote
uninstall "$home" pi remote >"$SANDBOX/pi.out" || fail "uninstall pi remote exited non-zero: $(cat "$SANDBOX/pi.out")"
[ ! -L "$home/.pi/agent/agents/remote-runner.md" ] && [ ! -L "$home/.agents/bin/pi-remote-runner" ] ||
  fail "uninstall pi remote kept a Pi link"
jq -e '. == {"asyncByDefault": true}' "$home/.pi/agent/extensions/subagent/config.json" >/dev/null ||
  fail "pi-subagents config not back to the user's own: $(cat "$home/.pi/agent/extensions/subagent/config.json")"
[ -L "$home/.agents/skills/remote-subagents" ] || fail "uninstall pi remote removed the shared skill"
install "$home" pi remote
uninstall "$home" all >/dev/null || fail "uninstall all after install pi exited non-zero"
[ -z "$(ours "$home")" ] || fail "uninstall all left Pi links: $(ours "$home")"
jq -e '. == {"asyncByDefault": true}' "$home/.pi/agent/extensions/subagent/config.json" >/dev/null ||
  fail "uninstall all: pi-subagents config not back to the user's own"

# Pi, every part: removing to-epic takes its agent's link and keeps the rest; uninstall all leaves the user's own
# MCP server and AGENTS.md backup restored, and no link of ours.
home="$SANDBOX/pifull"
mkdir -p "$home/.pi/agent"
echo "my pi instructions" >"$home/.pi/agent/AGENTS.md"
echo '{"mcpServers": {"mine": {"command": "x"}}}' >"$home/.pi/agent/mcp.json"
install "$home" pi "${every[@]}"
for f in AGENTS.md extensions/agent-identity.ts extensions/guard-merge.ts extensions/guard-secrets.ts extensions/telemetry-save.ts \
  agents/pr-reviewer.md; do
  [ -L "$home/.pi/agent/$f" ] || fail "install pi did not link ~/.pi/agent/$f"
done
uninstall "$home" pi to-epic >/dev/null || fail "uninstall pi to-epic exited non-zero"
[ ! -L "$home/.pi/agent/agents/source-reader.md" ] || fail "uninstall pi to-epic kept source-reader"
[ -L "$home/.pi/agent/agents/pr-reviewer.md" ] && [ -L "$home/.pi/agent/extensions/guard-merge.ts" ] ||
  fail "uninstall pi to-epic removed another part's Pi link"
uninstall "$home" all >/dev/null || fail "uninstall all after install pi exited non-zero"
[ -z "$(ours "$home")" ] || fail "uninstall all left Pi links: $(ours "$home")"
[ "$(cat "$home/.pi/agent/AGENTS.md")" = "my pi instructions" ] || fail "uninstall all did not restore the user's Pi AGENTS.md"
jq -e '. == {"mcpServers": {"mine": {"command": "x"}}}' "$home/.pi/agent/mcp.json" >/dev/null ||
  fail "Pi MCP servers not back to the user's own: $(cat "$home/.pi/agent/mcp.json")"

# OpenCode, every part: removing safety-hooks takes the guard plugins and keeps the agents and telemetry-save's; removing
# telemetry-save takes its plugin; removing global takes
# AGENTS.md and the agent-identity rules but not the user's own rule; uninstall all restores the user's AGENTS.md and
# leaves opencode.json as the user had it.
home="$SANDBOX/ocfull"
oc="$home/.config/opencode"
mkdir -p "$oc"
echo "my opencode instructions" >"$oc/AGENTS.md"
user_oc='{"model": "a/b", "permissions": [{"action": "webfetch", "resource": "*", "effect": "deny"}], "mcp": {"servers": {"mine": {"type": "local", "command": ["x"]}}}}'
echo "$user_oc" >"$oc/opencode.json"
install "$home" opencode "${every[@]}"
for f in AGENTS.md plugins/guard-merge.ts plugins/guard-secrets.ts plugins/telemetry-save.ts agents/pr-reviewer.md; do
  [ -L "$oc/$f" ] || fail "install opencode did not link ~/.config/opencode/$f"
done
uninstall "$home" opencode safety-hooks >/dev/null || fail "uninstall opencode safety-hooks exited non-zero"
[ ! -L "$oc/plugins/guard-merge.ts" ] && [ ! -L "$oc/plugins/guard-secrets.ts" ] || fail "uninstall opencode safety-hooks kept a plugin"
[ -L "$oc/agents/pr-reviewer.md" ] && [ -L "$oc/plugins/telemetry-save.ts" ] ||
  fail "uninstall opencode safety-hooks removed an agent or telemetry-save's plugin"
uninstall "$home" opencode telemetry-save >/dev/null || fail "uninstall opencode telemetry-save exited non-zero"
[ ! -L "$oc/plugins/telemetry-save.ts" ] || fail "uninstall opencode telemetry-save kept its plugin"
uninstall "$home" opencode global >/dev/null || fail "uninstall opencode global exited non-zero"
[ "$(cat "$oc/AGENTS.md")" = "my opencode instructions" ] || fail "uninstall opencode global did not restore AGENTS.md"
jq -e '.permissions == [{"action": "webfetch", "resource": "*", "effect": "deny"}]' "$oc/opencode.json" >/dev/null ||
  fail "uninstall opencode global: permissions are $(jq -c .permissions "$oc/opencode.json")"
uninstall "$home" all >/dev/null || fail "uninstall all after install opencode exited non-zero"
[ -z "$(ours "$home")" ] || fail "uninstall all left OpenCode links: $(ours "$home")"
jq -e --argjson u "$user_oc" '. == $u' "$oc/opencode.json" >/dev/null ||
  fail "opencode.json not back to the user's own: $(cat "$oc/opencode.json")"

# A skill's links out of skills/ (~/.agents/remote/README.md for remote-subagents, ~/.agents/docs/... for build-epic)
# go with the last installed skill that links them, and take the folders they emptied with them; a dry run keeps them.
home="$SANDBOX/outside"
mkdir -p "$home"
install "$home" shared remote-subagents epics
for p in remote/README.md docs/build-epic-launcher.md; do
  [ -L "$home/.agents/$p" ] || fail "install shared remote-subagents epics did not link ~/.agents/$p"
done
uninstall "$home" --dry-run epics >/dev/null || fail "uninstall --dry-run epics exited non-zero"
[ -L "$home/.agents/docs/build-epic-launcher.md" ] || fail "uninstall --dry-run epics removed ~/.agents/docs"
uninstall "$home" epics >/dev/null || fail "uninstall epics exited non-zero"
[ ! -e "$home/.agents/docs" ] || fail "uninstall epics kept ~/.agents/docs: $(ls -A "$home/.agents/docs")"
[ -L "$home/.agents/remote/README.md" ] || fail "uninstall epics removed ~/.agents/remote/README.md, which remote-subagents links"
home="$SANDBOX/outside-alone"
mkdir -p "$home"
install "$home" shared remote
uninstall "$home" remote >/dev/null || fail "uninstall remote exited non-zero"
[ ! -e "$home/.agents/remote" ] || fail "uninstall remote kept ~/.agents/remote"

[ "$fails" -eq 0 ] || { echo "uninstall.test.sh: $fails failure(s)"; exit 1; }
echo "uninstall.test.sh: ok"
