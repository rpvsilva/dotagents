#!/usr/bin/env bash
# Runs scripts/protect-main.sh against a stub gh and checks the ruleset and Actions policy it sends, and to which endpoints.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# Stub gh: `repo view` prints o/r; `api` logs "<arguments>" to $SANDBOX/calls and any stdin body to $SANDBOX/body
# (a ruleset) or $SANDBOX/policy (an Actions policy). `api repos/<repo>/rulesets` prints $SANDBOX/list.json and
# `api repos/<repo>/actions/policies` $SANDBOX/policies.json; when $SANDBOX/deny holds an HTTP code, every api call
# prints gh's error line for it and fails.
mkdir "$SANDBOX/bin"
cat >"$SANDBOX/bin/gh" <<EOF2
#!/usr/bin/env bash
if [ "\$1 \$2" = "repo view" ]; then echo o/r; exit 0; fi
echo "\$*" >>"$SANDBOX/calls"
if [ -s "$SANDBOX/deny" ]; then echo "gh: Upgrade to GitHub Pro (HTTP \$(cat "$SANDBOX/deny"))" >&2; exit 1; fi
case "\$*" in "api repos/"*/rulesets) cat "$SANDBOX/list.json"; exit 0 ;; "api repos/"*/actions/policies) cat "$SANDBOX/policies.json"; exit 0 ;; esac
case "\$*" in *actions/policies*) cat >"$SANDBOX/policy" ;; *) cat >"$SANDBOX/body" ;; esac
echo '{}'
EOF2
chmod +x "$SANDBOX/bin/gh"

# Runs the script with the stub first on PATH and a dummy token; output in $SANDBOX/out, status in $?.
run() {
  rm -f "$SANDBOX/calls" "$SANDBOX/body" "$SANDBOX/policy"
  PATH="$SANDBOX/bin:$PATH" GH_TOKEN=dummy "$REPO/scripts/protect-main.sh" "$@" >"$SANDBOX/out" 2>&1 </dev/null
}

echo '[{"id":5,"name":"other"}]' >"$SANDBOX/list.json"
echo '{"total_count":1,"policies":[{"id":7,"name":"other"}]}' >"$SANDBOX/policies.json"
: >"$SANDBOX/deny"

# Create: no ruleset named main.
run || fail "create: exited non-zero: $(cat "$SANDBOX/out")"
grep -qx "api -X POST repos/o/r/rulesets --input -" "$SANDBOX/calls" || fail "create: no POST to repos/o/r/rulesets: $(cat "$SANDBOX/calls")"
grep -q "PUT" "$SANDBOX/calls" && fail "create: also sent a PUT"

# The JSON that was sent.
body="$SANDBOX/body"
[ "$(jq -r .name "$body")" = main ] || fail "json: name is not main"
[ "$(jq -r '.conditions.ref_name.include[0]' "$body")" = refs/heads/main ] || fail "json: not targeting refs/heads/main"
[ "$(jq -r '[.rules[].type] | sort | join(",")' "$body")" = "deletion,non_fast_forward,pull_request,required_status_checks" ] || fail "json: wrong rule types"
[ "$(jq -r '[.rules[] | select(.type == "required_status_checks") | .parameters.required_status_checks[].context] | join(",")' "$body")" = "lint,test,secrets" ] || fail "json: required checks are not lint, test, secrets"
grep -q agent-pr-gate-job "$body" && fail "json: requires agent-pr-gate-job"
pr='.rules[] | select(.type == "pull_request") | .parameters'
[ "$(jq -r "$pr | .require_code_owner_review" "$body")" = true ] || fail "json: code owner review is off"
[ "$(jq -r "$pr | .required_approving_review_count" "$body")" = 0 ] || fail "json: approving review count is not 0"
[ "$(jq -r "$pr | .dismiss_stale_reviews_on_push" "$body")" = true ] || fail "json: stale reviews are not dismissed on push"
[ "$(jq -r "$pr | .require_extra_approval_for_unattributed_changes" "$body")" = true ] || fail "json: unattributed changes need no extra approval"
[ "$(jq -r "$pr | .allowed_merge_methods | join(\",\")" "$body")" = "squash,merge" ] || fail "json: merge methods are not squash and merge"

# The Actions policy: created, aimed at the gate workflow alone, allowing exactly the events in its on:.
grep -qx "api -X POST repos/o/r/actions/policies --input -" "$SANDBOX/calls" || fail "policy create: no POST to repos/o/r/actions/policies: $(cat "$SANDBOX/calls")"
policy="$SANDBOX/policy"
[ "$(jq -r .name "$policy")" = agent-pr-gate ] || fail "policy: name is not agent-pr-gate"
[ "$(jq -r .enforcement "$policy")" = active ] || fail "policy: not active"
[ "$(jq -c .conditions.workflow_path "$policy")" = '{"include":[".github/workflows/agent-pr-gate.yml"],"exclude":[]}' ] || fail "policy: not aimed at the gate workflow alone"
[ -f "$REPO/.github/workflows/agent-pr-gate.yml" ] || fail "policy: the gate workflow it names is missing"
[ "$(jq -r '[.rules[] | select(.type == "restrict_action_events") | .parameters.allowed_events[]] | sort | join(",")' "$policy")" = \
  "$(ruby -ryaml -e 'puts YAML.load_file(ARGV[0])[true].keys.sort.join(",")' "$REPO/.github/workflows/agent-pr-gate.yml")" ] ||
  fail "policy: allowed events differ from the gate workflow's on:"

# Update: a ruleset named main exists, by id, and no second one is created.
echo '[{"id":5,"name":"other"},{"id":42,"name":"main"}]' >"$SANDBOX/list.json"
run || fail "update: exited non-zero: $(cat "$SANDBOX/out")"
grep -qx "api -X PUT repos/o/r/rulesets/42 --input -" "$SANDBOX/calls" || fail "update: no PUT to ruleset 42: $(cat "$SANDBOX/calls")"
echo '{"total_count":2,"policies":[{"id":7,"name":"other"},{"id":9,"name":"agent-pr-gate"}]}' >"$SANDBOX/policies.json"
run || fail "update: exited non-zero: $(cat "$SANDBOX/out")"
grep -qx "api -X PUT repos/o/r/actions/policies/9 --input -" "$SANDBOX/calls" || fail "update: no PUT to policy 9: $(cat "$SANDBOX/calls")"
grep -q "POST" "$SANDBOX/calls" && fail "update: also sent a POST"

# An explicit repo argument replaces the default.
run other/repo || fail "repo argument: exited non-zero"
grep -q "repos/other/repo/rulesets" "$SANDBOX/calls" || fail "repo argument: not used: $(cat "$SANDBOX/calls")"

# --dry-run prints the JSON and writes nothing.
run --dry-run || fail "dry-run: exited non-zero"
[ ! -e "$SANDBOX/body" ] && [ ! -e "$SANDBOX/policy" ] || fail "dry-run: sent a body"
if [ -e "$SANDBOX/calls" ]; then grep -qE "POST|PUT|-X" "$SANDBOX/calls" && fail "dry-run: wrote: $(cat "$SANDBOX/calls")"; fi
jq -se '.[0].rules | length == 4' "$SANDBOX/out" >/dev/null 2>&1 || fail "dry-run: output does not start with the ruleset JSON"
jq -se '.[1].name == "agent-pr-gate" and length == 2' "$SANDBOX/out" >/dev/null 2>&1 || fail "dry-run: output does not end with the policy JSON"

# A 403 or 404 (private repo on Free): non-zero, one line saying the repo must be public.
for code in 403 404; do
  echo "$code" >"$SANDBOX/deny"
  if run; then fail "HTTP $code: exited zero"; fi
  [ "$(wc -l <"$SANDBOX/out" | tr -d ' ')" = 1 ] || fail "HTTP $code: not one line: $(cat "$SANDBOX/out")"
  grep -q "need the repo public" "$SANDBOX/out" || fail "HTTP $code: message does not say the repo must be public: $(cat "$SANDBOX/out")"
done

[ "$fails" -eq 0 ] && echo "protect-main.test.sh: ok"
exit "$fails"
