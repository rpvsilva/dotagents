#!/usr/bin/env bash
# Runs one remote-agent task as a pi-subagents agent: the `remote-runner` profile beside this file starts it with the
# task on stdin (runner.type external-cli). Pi's bash tool has no background mode, so this is how a Pi session runs
# several remote runs at once. install.sh links this file to ~/.agents/bin/pi-remote-runner when remote-subagents is
# installed for Pi.
# Input on stdin: pi-subagents' own header, up to a line `<Task>` (none is fine), then the task. The task's first
# line is `remote-agent-args: <JSON object>`: `name` (required, [a-z0-9-]), `agent`, `attach` (an array of paths) and
# `for_run` (the calling skill's run folder) as remote-agent's --name, --agent, --attach and --for-run. The lines after
# it are the brief, sent to remote-agent on stdin.
# remote-agent runs in the current folder, the worktree (the subagent call's cwd).
# Stdout: the run's result.json (`remote-agent result <name>`), and nothing else: remote-agent's own stdout goes to
# stderr. Stderr: remote-agent's progress lines, as they come (pi-subagents keeps them in the run's stderr log).
# A start remote-agent holds for the run's budget (`remote-agent: held: budget ...`) prints no result.json: no run was made.
# Exit: 0 when remote-agent exits 0 (applied) or 3 (no changes), so pi-subagents marks both complete; else
# remote-agent's own code (4 the patch did not apply, 5 the usage limit, ...); 2 when the task line is wrong.
# REMOTE_AGENT names another remote-agent to run (the tests' stub).
set -euo pipefail

ra="${REMOTE_AGENT:-$HOME/.agents/bin/remote-agent}"

input="$(cat)"
if grep -qx '<Task>' <<<"$input"; then input="$(sed '1,/^<Task>$/d' <<<"$input")"; fi
first="$(head -n 1 <<<"$input")"
case "$first" in
  'remote-agent-args: '*) spec="${first#remote-agent-args: }" ;;
  *) echo "pi-remote-runner: the task's first line must be 'remote-agent-args: {\"name\": ...}'" >&2; exit 2 ;;
esac
jq -e 'type == "object" and (.name | type == "string" and test("^[a-z0-9-]+$"))
  and ((.agent // "") | type == "string") and (.for_run == null or (.for_run | type == "string"))
  and ((.attach // []) | type == "array" and all(type == "string"))' \
  <<<"$spec" >/dev/null 2>&1 ||
  { echo "pi-remote-runner: remote-agent-args needs a name of [a-z0-9-], and agent and attach as strings" >&2; exit 2; }

name="$(jq -r '.name' <<<"$spec")"
args=(--name "$name")
agent="$(jq -r '.agent // ""' <<<"$spec")"
[ -z "$agent" ] || args+=(--agent "$agent")
# Passed on even when empty, so remote-agent refuses it instead of running untied.
if jq -e '.for_run != null' <<<"$spec" >/dev/null; then args+=(--for-run "$(jq -r '.for_run' <<<"$spec")"); fi
# NUL-separated, so a path holding a newline stays one path.
while IFS= read -r -d '' a; do args+=(--attach "$a"); done < <(jq -j '.attach // [] | .[] | ., "\u0000"' <<<"$spec")

errlog="$(mktemp)"
trap 'rm -f "$errlog"' EXIT
set +e
# remote-agent's stdout goes to stderr, and its stderr is kept as well as shown, to see a held start.
tail -n +2 <<<"$input" | "$ra" "${args[@]}" - 2>&1 >&2 | tee "$errlog" >&2
code=${PIPESTATUS[1]}
set -e
# A start held for the run's budget made no run folder: `result` would print an older run of that name.
if ! grep -q '^remote-agent: held: budget ' "$errlog"; then "$ra" result "$name" || true; fi
case "$code" in 0 | 3) exit 0 ;; *) exit "$code" ;; esac
