#!/usr/bin/env bash
# Runs scripts/settings.sh in a throwaway XDG_CONFIG_HOME and git repo: the Level order (flag > repo > machine >
# default), a skill's own key over a shared one, validation on set, machine-only keys, and loud failure on bad
# hand-edits. Uses the repo's real Declarations, and a throwaway copy of them for the `number` kind.
# shellcheck disable=SC2015 # `a && b || fail`: fail only reports, so it may run when either check fails
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

MACHINE="$SANDBOX/config/dotagents/settings.json"
BIN="$REPO/scripts/settings.sh"
R="$SANDBOX/repo"
git init -q "$R"
mkdir -p "$R/sub"

# Runs settings in the repo's sub folder with a clean environment plus any VAR=value given before --;
# stdout in $SANDBOX/out, stderr in $SANDBOX/err.
s() {
  local vars=()
  while [ $# -gt 0 ] && [ "$1" != -- ]; do vars+=("$1"); shift; done
  shift
  (cd "$R/sub" && env -i HOME="$SANDBOX" PATH="$PATH" XDG_CONFIG_HOME="$SANDBOX/config" ${vars[@]+"${vars[@]}"} \
    "$BIN" "$@") >"$SANDBOX/out" 2>"$SANDBOX/err"
}
out() { cat "$SANDBOX/out"; }
err() { cat "$SANDBOX/err"; }
# Expects `settings get $1 $2` to print $3.
expect() {
  s -- get "$1" "$2" || { fail "get $1 $2: exited non-zero: $(err)"; return; }
  [ "$(out)" = "$3" ] || fail "get $1 $2: printed '$(out)', not '$3'"
}

# --- get: the Declaration's default, for a shared key read through a skill.
expect build-epic max_parallel 4

# --- Level order: machine over default, repo over machine, a skill's own entry over the shared one at its Level.
mkdir -p "$(dirname "$MACHINE")" "$R/.agents"
echo '{"max_parallel": 3}' >"$MACHINE"
expect build-epic max_parallel 3
expect security-audit max_parallel 3
echo '{"max_parallel": 2}' >"$R/.agents/settings.json"
expect build-epic max_parallel 2
echo '{"max_parallel": 3, "build-epic": {"max_parallel": 6}}' >"$MACHINE"
expect build-epic max_parallel 2
rm "$R/.agents/settings.json"
expect build-epic max_parallel 6
expect security-audit max_parallel 3
expect shared max_parallel 3
# --machine and --repo read one Level only; nothing printed when it holds no value.
s -- get build-epic max_parallel --repo || fail "get --repo: exited non-zero: $(err)"
[ -z "$(out)" ] || fail "get --repo: printed '$(out)' for a Level that holds nothing"
s -- get shared max_parallel --machine; [ "$(out)" = 3 ] || fail "get --machine: printed '$(out)'"
rm "$MACHINE"

# --- set writes the chosen Level; get reads it back; unset removes it and drops an emptied section.
s -- set build-epic max_parallel 5 --repo || fail "set --repo: exited non-zero: $(err)"
jq -e '."build-epic".max_parallel == 5' "$R/.agents/settings.json" >/dev/null || fail "set --repo: file holds $(cat "$R/.agents/settings.json")"
expect build-epic max_parallel 5
s -- set shared max_parallel 7 --machine || fail "set shared: exited non-zero: $(err)"
jq -e '.max_parallel == 7' "$MACHINE" >/dev/null || fail "set shared: file holds $(cat "$MACHINE")"
s -- set remote backend docker --machine || fail "set enum: exited non-zero: $(err)"
s -- set remote keep yes --machine || fail "set bool: exited non-zero: $(err)"
jq -e '.remote == {"backend": "docker", "keep": true} and .max_parallel == 7' "$MACHINE" >/dev/null || fail "set: machine file holds $(cat "$MACHINE")"
expect remote keep true
s -- unset build-epic max_parallel --repo || fail "unset: exited non-zero: $(err)"
jq -e '. == {}' "$R/.agents/settings.json" >/dev/null || fail "unset: repo file holds $(cat "$R/.agents/settings.json")"
expect build-epic max_parallel 7
grep -q . < <(find "$(dirname "$MACHINE")" "$R/.agents" -name ".settings.json.*") && fail "set: temp file left behind"

# --- set refuses bad values, unknown keys and a Level the key does not allow, and leaves the file as it was.
cp "$MACHINE" "$SANDBOX/before"
refuse() {
  local why="$1"; shift
  local code=0; s -- set "$@" || code=$?
  [ "$code" != 0 ] || fail "set $*: accepted ($why)"
  [ -s "$SANDBOX/err" ] || fail "set $*: no message ($why)"
  cmp -s "$SANDBOX/before" "$MACHINE" || fail "set $*: the machine file changed ($why)"
}
refuse "below min" build-epic max_parallel 0 --machine
refuse "not a number" build-epic max_parallel lots --machine
refuse "a decimal for an int" build-epic max_parallel 2.5 --machine
refuse "not a choice" remote backend k8s --machine
refuse "not a bool" remote keep maybe --machine
refuse "machine-only key" remote backend docker --repo
refuse "unknown key" build-epic max_paralel 3 --machine
refuse "unknown section" nope max_parallel 3 --machine
refuse "no Level" build-epic max_parallel 3
refuse "a shared key the section does not read" remote tracker jira --machine
refuse "a shared key the skill does not read" fix-pr max_parallel 2 --machine
refuse "a repo-only key" remote allowed false --machine
# The remote cap is the backend's, apart from the skills' max_parallel: machine Level only, at least 1, default 4.
refuse "no sandboxes" remote max_sandboxes 0 --machine
refuse "a machine-only key" remote max_sandboxes 8 --repo
expect remote max_sandboxes 4
s REMOTE_MAX_SANDBOXES=2 -- get remote max_sandboxes; [ "$(out)" = 2 ] || fail "REMOTE_MAX_SANDBOXES: printed '$(out)', not 2"
s -- set remote backend k8s --machine || true
grep -q "one of: cluster, docker, ssh" "$SANDBOX/err" || fail "set enum: message does not list the choices"
code=0; s -- get build-epic max_paralel || code=$?
[ "$code" = 2 ] || fail "get unknown key: exit $code, not 2"

loud() {
  local why="$1" file="$2" key="$3"; shift 3
  local code=0; s -- get "$@" || code=$?
  [ "$code" = 1 ] || fail "get $* with $why: exit $code, not 1"
  # From the sandbox's own folder on: Windows prints the path as C:/.../Temp/tmp.XXXX/..., not /tmp/tmp.XXXX/...
  file="${SANDBOX##*/}/${file#"$SANDBOX"/}"
  grep -qF "$file" "$SANDBOX/err" && grep -qF "$key" "$SANDBOX/err" || fail "get $* with $why: message does not name $file and $key: $(err)"
}
# --- The `number` kind, on a throwaway copy of the checkout's Declarations with keys of that kind added.
COPY="$SANDBOX/checkout"
(cd "$REPO" && for f in scripts/settings.sh skills/*/settings.json remote/settings.json; do
  mkdir -p "$COPY/${f%/*}" && cp "$f" "$COPY/$f"
done)
# add_keys <file> <jq object>: adds the object's keys to a copied Declaration.
add_keys() { jq --argjson new "$2" '. + $new' "$1" >"$SANDBOX/decl" && mv "$SANDBOX/decl" "$1"; }
add_keys "$COPY/skills/_shared/settings.json" '{
  "amount": {"kind": "number", "default": null, "over": 0, "env": "DOTAGENTS_TEST_AMOUNT", "meaning": "A test amount."},
  "fraction": {"kind": "number", "default": 0.9, "over": 0, "max": 1, "meaning": "A test fraction."},
  "ranged": {"kind": "number", "default": null, "min": 1, "max": 5, "meaning": "A test range."}}'
add_keys "$COPY/skills/build-epic/settings.json" '{"amount": {"shared": true}, "fraction": {"shared": true}, "ranged": {"shared": true}}'
BIN="$COPY/scripts/settings.sh"
chmod +x "$BIN"
mv "$MACHINE" "$SANDBOX/machine-before"

# accepts <key> <value>: set takes it, the file holds a JSON number and get prints it back the same way.
accepts() {
  s -- set build-epic "$1" "$2" --machine || { fail "set $1 $2: refused: $(err)"; return; }
  jq -e --arg k "$1" '."build-epic"[$k] | type == "number"' "$MACHINE" >/dev/null || fail "set $1 $2: file holds $(cat "$MACHINE")"
  expect build-epic "$1" "$2"
}
# rejects <key> <value> <what it takes>: set refuses it, names the section, key and what it takes, and writes nothing.
rejects() {
  cp "$MACHINE" "$SANDBOX/before"
  local code=0; s -- set build-epic "$1" "$2" --machine || code=$?
  [ "$code" = 1 ] || fail "set $1 '$2': exit $code, not 1"
  grep -qF "build-epic.$1: \"$2\" is not $3" "$SANDBOX/err" || fail "set $1 '$2': message: $(err)"
  cmp -s "$SANDBOX/before" "$MACHINE" || fail "set $1 '$2': the machine file changed"
}
for v in 25 2.5 0.9; do accepts amount "$v"; done
for v in 0 -1 abc '' 1e3; do rejects amount "$v" "a number over 0"; done
accepts fraction 1
rejects fraction 1.5 "a number over 0 and at most 1"
accepts ranged 1
accepts ranged 5
rejects ranged 0.5 "a number from 1 to 5"
rejects ranged 5.5 "a number from 1 to 5"

# A bad value written by hand fails get, list and check, naming the file and key.
for bad in '"25"' 0; do
  echo "{\"amount\": $bad}" >"$MACHINE"
  loud "a bad number ($bad)" "$MACHINE" amount build-epic amount
  for cmd in "list build-epic" check; do
    read -ra words <<<"$cmd"
    code=0; s -- "${words[@]}" || code=$?
    [ "$code" = 1 ] || fail "$cmd with a bad number ($bad): exit $code, not 1"
    cat "$SANDBOX/out" "$SANDBOX/err" >"$SANDBOX/both"
    grep -qF amount < <(grep -F "${MACHINE#"$SANDBOX"}" "$SANDBOX/both") || fail "$cmd with a bad number ($bad): $(cat "$SANDBOX/both")"
  done
done
rm "$MACHINE"

# list ends the meaning with the accepted values.
s -- list build-epic || fail "list with number keys: exited non-zero: $(err)"
for line in $'build-epic.amount\t\tdefault\tA test amount. (a number over 0)' \
  $'build-epic.fraction\t0.9\tdefault\tA test fraction. (a number over 0 and at most 1)' \
  $'build-epic.ranged\t\tdefault\tA test range. (a number from 1 to 5)'; do
  grep -qxF "$line" "$SANDBOX/out" || fail "list: no line '$line' in: $(out)"
done

# The env variable is the flag Level of a number key, and env exports it.
echo '{"amount": 25}' >"$MACHINE"
s DOTAGENTS_TEST_AMOUNT=2.5 -- get build-epic amount; [ "$(out)" = 2.5 ] || fail "number env Level: printed '$(out)', not 2.5"
code=0; s DOTAGENTS_TEST_AMOUNT=1e3 -- get build-epic amount || code=$?
[ "$code" = 1 ] && grep -q DOTAGENTS_TEST_AMOUNT "$SANDBOX/err" || fail "bad number env value: exit $code, $(err)"
s DOTAGENTS_TEST_AMOUNT=2.5 -- env shared || fail "env shared: exited non-zero: $(err)"
grep -qxF "export DOTAGENTS_TEST_AMOUNT='2.5'" "$SANDBOX/out" || fail "env: the flag Level number not exported: $(out)"
s -- env shared; grep -qxF "export DOTAGENTS_TEST_AMOUNT='25'" "$SANDBOX/out" || fail "env: the file's number not exported: $(out)"
mv "$SANDBOX/machine-before" "$MACHINE"
BIN="$REPO/scripts/settings.sh"

# --- A list from a comma-separated string, read back one item per line.
s -- set to-epic labels 'needs triage, epic' --repo || fail "set list: exited non-zero: $(err)"
jq -e '."to-epic".labels == ["needs triage", "epic"]' "$R/.agents/settings.json" >/dev/null || fail "set list: file holds $(cat "$R/.agents/settings.json")"
expect to-epic labels $'needs triage\nepic'
rm "$R/.agents/settings.json" "$MACHINE"

# --- A bad hand-edit fails loudly, naming the file and key, instead of falling back to the default.
echo '{"max_parallel": "four"}' >"$MACHINE"
loud "a string for an int" "$MACHINE" max_parallel build-epic max_parallel
echo '{"max_parallel": 2.5}' >"$MACHINE"
loud "a decimal for an int" "$MACHINE" max_parallel build-epic max_parallel
echo '{"remote": {"backend": "k8s"}}' >"$MACHINE"
loud "an unknown choice" "$MACHINE" remote.backend remote backend
echo '{"max_parallel": ' >"$MACHINE"
loud "invalid JSON" "$MACHINE" settings.json build-epic max_parallel
rm "$MACHINE"
# A repo cannot set a machine-only key: a cloned repo must not redirect where snapshots go.
echo '{"remote": {"ssh_host": "evil@box"}}' >"$R/.agents/settings.json"
loud "a machine-only key in the repo file" "$R/.agents/settings.json" remote.ssh_host remote ssh_host
# ...but it can forbid remote runs.
echo '{"remote": {"allowed": false}}' >"$R/.agents/settings.json"
expect remote allowed false

# --- The env variable is the flag Level: it beats both files, and a bad one fails loudly.
echo '{"remote": {"hours": 4, "backend": "ssh", "ssh_host": "me@box"}}' >"$MACHINE"
s REMOTE_HOURS=1 -- get remote hours; [ "$(out)" = 1 ] || fail "env Level: printed '$(out)', not 1"
code=0; s REMOTE_HOURS=soon -- get remote hours || code=$?
[ "$code" = 1 ] && grep -q REMOTE_HOURS "$SANDBOX/err" || fail "bad env value: exit $code, $(err)"
s REMOTE_HOURS=1 -- get remote hours --machine; [ "$(out)" = 4 ] || fail "get --machine: the env Level counted"

# --- env: export lines for scripts, with defaults, the env Level, true bools as 1 and false ones unset (the
# backends treat any non-empty value as true, so REMOTE_KEEP=0 must not survive).
s REMOTE_KEEP=1 -- env remote || fail "env: exited non-zero: $(err)"
for line in "export REMOTE_BACKEND='ssh'" "export REMOTE_SSH_HOST='me@box'" "export REMOTE_HOURS='4'" \
  "export REMOTE_KEEP='1'" "export REMOTE_MAX_MB='200'" "export REMOTE_SSH_MODE='container'"; do
  grep -qxF "$line" "$SANDBOX/out" || fail "env: no line $line in: $(out)"
done
grep -q 'REMOTE_PLATFORM' "$SANDBOX/out" && fail "env: an unset key was exported"
s -- env remote; grep -qxF "unset REMOTE_KEEP" "$SANDBOX/out" || fail "env: a false bool not unset: $(out)"
s REMOTE_KEEP=0 -- env remote
( REMOTE_KEEP=0; eval "$(out)"; [ -z "${REMOTE_KEEP+set}" ] ) || fail "env: REMOTE_KEEP=0 survived eval: $(out)"
echo '{"remote": {"ssh_host": "a b'"'"'c"}}' >"$MACHINE"
s -- env remote; ( eval "$(out)"; [ "$REMOTE_SSH_HOST" = "a b'c" ] ) || fail "env: a value with a quote did not survive eval: $(out)"

# --- --dir reads the repo Level of another folder; outside a git repo there is none.
mkdir -p "$SANDBOX/plain"
s -- --dir "$SANDBOX/plain" get remote allowed; [ "$(out)" = true ] || fail "--dir outside a repo: printed '$(out)'"
(cd "$SANDBOX/plain" && env -i HOME="$SANDBOX" PATH="$PATH" XDG_CONFIG_HOME="$SANDBOX/config" \
  "$REPO/scripts/settings.sh" --dir "$R" get remote allowed) >"$SANDBOX/out" 2>&1
[ "$(out)" = false ] || fail "--dir into the repo: printed '$(out)', not the repo's false"
code=0; (cd "$SANDBOX/plain" && env -i HOME="$SANDBOX" PATH="$PATH" XDG_CONFIG_HOME="$SANDBOX/config" \
  "$REPO/scripts/settings.sh" set remote allowed false --repo) 2>/dev/null || code=$?
[ "$code" != 0 ] || fail "set --repo outside a repo: accepted"

# --- list: every declared key a section reads, with its value and Level.
echo '{"max_parallel": 3}' >"$MACHINE"
s -- list build-epic || fail "list: exited non-zero: $(err)"
grep -qF $'build-epic.max_parallel\t3\tmachine\tSubagents running at once' "$SANDBOX/out" || fail "list: max_parallel line: $(out)"
grep -qF $'build-epic.in_progress\t\tdefault\t' "$SANDBOX/out" || fail "list: in_progress line: $(out)"
grep -q $'^remote.backend\t.*one of: cluster, docker, ssh' <(s -- list remote; out) || fail "list: no accepted values in the meaning column"
s -- list; grep -q '^remote.backend' "$SANDBOX/out" && grep -q '^shared.max_parallel' "$SANDBOX/out" || fail "list with no section: $(out)"
s -- list remote; grep -q "^remote.max_parallel" "$SANDBOX/out" && fail "list remote: shows a shared key remote does not read: $(out)"
echo '{"max_parallel": 0}' >"$MACHINE"
code=0; s -- list build-epic || code=$?
[ "$code" = 1 ] && grep -q $'build-epic.max_parallel\tERROR: ' "$SANDBOX/out" || fail "list with a bad value: exit $code, $(out)"

# --- check: unknown keys and bad values in either file.
echo '{"max_parallel": 3, "build-epic": {"in_progres": "x"}, "colour": "red"}' >"$MACHINE"
code=0; s -- check || code=$?
[ "$code" = 1 ] || fail "check: exit $code with unknown keys"
grep -q 'build-epic.in_progres' "$SANDBOX/err" && grep -q 'colour' "$SANDBOX/err" || fail "check: unknown keys not named: $(err)"
echo '{"max_parallel": 3}' >"$MACHINE"
s -- check && [ "$(out)" = ok ] || fail "check: a valid setup: $(out) $(err)"
rm -f "$MACHINE" "$R/.agents/settings.json"

# --- Installed parts only: with ~/.agents/skills present, list names the linked skills, shared always, and remote
# only with a ~/.agents/bin/remote-agent link. A value saved for an unlinked skill is kept, valid and never listed.
mkdir -p "$SANDBOX/.agents/skills" "$SANDBOX/.agents/bin"
ln -s "$REPO/skills/build-epic" "$SANDBOX/.agents/skills/build-epic"
echo '{"to-epic": {"labels": ["epic"]}}' >"$MACHINE"
s -- list || fail "list installed: exited non-zero: $(err)"
grep -q '^build-epic\.' "$SANDBOX/out" && grep -q '^shared\.max_parallel' "$SANDBOX/out" || fail "list installed: no build-epic or shared keys: $(out)"
grep -q . < <(grep -v -e '^build-epic\.' -e '^shared\.' "$SANDBOX/out") && fail "list installed: lists an uninstalled part: $(out)"
s -- list to-epic || fail "list of an uninstalled skill: exited non-zero: $(err)"
[ ! -s "$SANDBOX/out" ] || fail "list of an uninstalled skill: printed '$(out)'"
ln -s "$REPO/scripts/remote-agent.sh" "$SANDBOX/.agents/bin/remote-agent"
s -- list; grep -q '^remote\.backend' "$SANDBOX/out" || fail "list with remote linked: no remote keys: $(out)"
s -- check && [ "$(out)" = ok ] || fail "check with a value for an uninstalled skill: $(out) $(err)"
expect to-epic labels epic
s -- set build-epic max_parallel 2 --machine || fail "set beside an uninstalled skill's value: $(err)"
jq -e '."to-epic".labels == ["epic"] and ."build-epic".max_parallel == 2' "$MACHINE" >/dev/null \
  || fail "set: the uninstalled skill's value was not kept: $(cat "$MACHINE")"
s -- list; grep -q '^to-epic\.' "$SANDBOX/out" && fail "list installed: lists the uninstalled skill's saved value: $(out)"
rm -rf "$SANDBOX/.agents/skills"
s -- list; grep -q '^to-epic\.labels' "$SANDBOX/out" && grep -q '^review-pr\.' "$SANDBOX/out" || fail "list with no ~/.agents/skills: not everything: $(out)"
rm -rf "$SANDBOX/.agents" "$MACHINE"

# --- The budget keys, on the real Declarations: shared by seven skills, unset by default, a skill's own entry wins.
BUDGET_SKILLS="build-epic security-audit renovate-prs tune-tests review-pr to-epic fix-pr"
for sk in $BUDGET_SKILLS; do
  s -- get "$sk" budget_usd || fail "get $sk budget_usd: exited non-zero: $(err)"
  [ -z "$(out)" ] || fail "get $sk budget_usd: printed '$(out)' with nothing set"
  expect "$sk" budget_warn 0.9
done
s -- list build-epic
grep -q $'^build-epic\.budget_usd\t\tdefault\t' "$SANDBOX/out" || fail "list: budget_usd not empty at default: $(out)"
grep -q $'^build-epic\.budget_warn\t0.9\tdefault\t' "$SANDBOX/out" || fail "list: budget_warn not 0.9 at default: $(out)"
code=0; s -- get address-review budget_usd || code=$?
[ "$code" = 2 ] || fail "get address-review budget_usd: exit $code, not 2"
s -- set shared budget_usd 25 --machine || fail "set shared budget_usd: $(err)"
for sk in $BUDGET_SKILLS; do expect "$sk" budget_usd 25; done
s -- set review-pr budget_usd 2.5 --repo || fail "set review-pr budget_usd --repo: $(err)"
expect review-pr budget_usd 2.5
expect build-epic budget_usd 25
s DOTAGENTS_BUDGET_USD=5 -- list build-epic
grep -q $'^build-epic\.budget_usd\t5\tflag\t' "$SANDBOX/out" || fail "list with DOTAGENTS_BUDGET_USD=5: not 5 at flag: $(out)"
rm -rf "$MACHINE" "$R/.agents"

[ "$fails" -eq 0 ] || { echo "settings.test.sh: $fails failure(s)"; exit 1; }
echo "settings.test.sh: ok"
