#!/usr/bin/env bash
# Runs adapters/pi/remote-subagents/remote-runner.sh (Pi's remote-runner subagent) against a stub remote-agent: the
# task line it parses, the brief and arguments it passes on, what it prints and how it maps the exit codes.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUNNER="$REPO/adapters/pi/remote-subagents/remote-runner.sh"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# The stub records its arguments (NUL-separated) and stdin, prints progress on stderr and noise on stdout, and exits
# with $STUB_EXIT. `result <name>` prints a result.json naming the run.
cat >"$SANDBOX/remote-agent" <<'EOF'
#!/usr/bin/env bash
if [ "$1" = result ]; then [ -z "${STUB_NO_RESULT:-}" ] || exit 1; printf '{"name": "%s", "exit_code": %s}\n' "$2" "${STUB_EXIT:-0}"; exit 0; fi
printf '%s\0' "$@" >"$STUB_DIR/args"
if [ -n "${STUB_HELD:-}" ]; then echo "remote-agent: held: budget winding, \$22.60 of \$25.00 (/tmp/run)" >&2; exit 1; fi
cat >"$STUB_DIR/brief"
pwd >"$STUB_DIR/cwd"
echo "[run] progress" >&2
echo "stdout noise"
exit "${STUB_EXIT:-0}"
EOF
chmod +x "$SANDBOX/remote-agent"
export REMOTE_AGENT="$SANDBOX/remote-agent" STUB_DIR="$SANDBOX"

# Runs the runner in $SANDBOX/work on stdin $1 with STUB_EXIT $2: stdout to out, stderr to err, exit code to $code.
mkdir -p "$SANDBOX/work"
runit() {
  code=0
  (cd "$SANDBOX/work" && STUB_EXIT="$2" "$RUNNER" <<<"$1" >"$SANDBOX/out" 2>"$SANDBOX/err") || code=$?
}
# The stub's arguments, one per line, with a newline inside one written \n.
args() { while IFS= read -r -d '' a; do printf '%s\n' "${a//$'\n'/\\n}"; done <"$SANDBOX/args"; }

# pi-subagents' header up to <Task> is dropped; name, agent and attach become remote-agent's flags; the rest is the brief.
task='remote-agent-args: {"name": "fix-login", "agent": "epic-implementer", "attach": ["/tmp/a b", "/tmp/c\nd"]}
Fix the login.
Second line.'
runit "pi-subagents header
<Task>
$task" 0
[ "$code" -eq 0 ] || fail "applied run: wanted exit 0, got $code: $(cat "$SANDBOX/err")"
want='--name
fix-login
--agent
epic-implementer
--attach
/tmp/a b
--attach
/tmp/c\nd
-'
[ "$(args)" = "$want" ] || fail "remote-agent args: $(diff <(echo "$want") <(args))"
[ "$(cat "$SANDBOX/brief")" = $'Fix the login.\nSecond line.' ] || fail "brief: $(cat "$SANDBOX/brief")"
[ "$(cat "$SANDBOX/cwd")" = "$(cd "$SANDBOX/work" && pwd)" ] || fail "remote-agent ran in $(cat "$SANDBOX/cwd")"
jq -e '. == {"name": "fix-login", "exit_code": 0}' "$SANDBOX/out" >/dev/null || fail "stdout is not the result.json alone: $(cat "$SANDBOX/out")"
grep -qx '\[run\] progress' "$SANDBOX/err" || fail "progress not on stderr: $(cat "$SANDBOX/err")"
grep -qx 'stdout noise' "$SANDBOX/err" || fail "remote-agent's stdout not moved to stderr: $(cat "$SANDBOX/err")"

# No header at all, and no agent or attach: only --name.
runit 'remote-agent-args: {"name": "solo"}
Brief.' 0
[ "$(args)" = $'--name\nsolo\n-' ] || fail "name alone: $(args)"

# for_run is passed on as --for-run.
runit 'remote-agent-args: {"name": "solo", "for_run": "/tmp/skill run"}
Brief.' 0
[ "$(args)" = $'--name\nsolo\n--for-run\n/tmp/skill run\n-' ] || fail "for_run: $(args)"

# Exit codes: 3 (no changes) counts as done; 4 and 5 pass through; the result.json is printed either way.
for pair in 3:0 4:4 5:5; do
  runit 'remote-agent-args: {"name": "r"}
Brief.' "${pair%:*}"
  [ "$code" -eq "${pair#*:}" ] || fail "remote-agent exit ${pair%:*}: wanted ${pair#*:}, got $code"
  jq -e --argjson e "${pair%:*}" '.exit_code == $e' "$SANDBOX/out" >/dev/null || fail "exit ${pair%:*}: no result.json on stdout"
done

# A start remote-agent holds for the run's budget made no run folder: an older run of the same name has its result.json,
# and the runner must not print it. The exit code and the held line pass through.
runit_held() { STUB_HELD=1 runit "$@"; }
runit_held 'remote-agent-args: {"name": "r", "for_run": "/tmp/run"}
Brief.' 0
[ "$code" -eq 1 ] || fail "held start: wanted exit 1, got $code"
[ ! -s "$SANDBOX/out" ] || fail "held start: printed an older run's result: $(cat "$SANDBOX/out")"
# shellcheck disable=SC2016 # a literal $ in the line
grep -qx 'remote-agent: held: budget winding, \$22.60 of \$25.00 (/tmp/run)' "$SANDBOX/err" || fail "held start: line not on stderr: $(cat "$SANDBOX/err")"

# A wrong task line exits 2 before remote-agent runs.
for bad in 'Just a brief.' 'remote-agent-args: not json' 'remote-agent-args: {"agent": "x"}' \
  'remote-agent-args: {"name": "Bad Name"}' 'remote-agent-args: {"name": "ok", "attach": "one"}' \
  'remote-agent-args: {"name": "ok", "agent": 3}' 'remote-agent-args: {"name": "ok", "for_run": 3}' \
  'remote-agent-args: {"name": "ok", "for_run": false}'; do
  rm -f "$SANDBOX/args"
  runit "$bad"$'\nBrief.' 0
  [ "$code" -eq 2 ] || fail "task line '$bad': wanted exit 2, got $code"
  [ ! -e "$SANDBOX/args" ] || fail "task line '$bad': remote-agent ran"
  [ ! -s "$SANDBOX/out" ] || fail "task line '$bad': printed on stdout: $(cat "$SANDBOX/out")"
done

[ "$fails" -eq 0 ] || { echo "pi-remote-runner.test.sh: $fails failure(s)"; exit 1; }
echo "pi-remote-runner.test.sh: ok"
