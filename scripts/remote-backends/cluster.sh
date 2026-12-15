#!/usr/bin/env bash
# Cluster backend for scripts/remote-agent.sh: a warm sandbox from agent-sandbox on Kubernetes, claimed with a
# SandboxClaim and driven with `kubectl exec`.
# Usage: cluster.sh acquire <run> | put <run> <pod> <dir> | run <run> <pod> <argv>... | get <run> <pod> <dir> | release <run> | check | ping
# acquire claims a sandbox and prints its pod; its shutdownTime deletes it after REMOTE_HOURS if release never comes.
# put extracts the gzipped tar on stdin under the sandbox's $HOME/<dir>; get writes a tar of $HOME/<dir> on stdout.
# release deletes the claim (safe when acquire failed halfway), or says it kept it under REMOTE_KEEP.
# check names, one line each, what is missing: kubectl, the context, permission to create sandboxclaims and pods/exec
# in the namespace, and the warm pool there: REMOTE_POOL when set (a claim on a pool that does not exist fails with
# WarmPoolNotFound only once a run starts; another error reading it, no permission to get it, is no finding), else
# one pool the namespace holds alone (none, several, or a list it may not read, is named).
# ping asks the cluster for its version, giving up after 5 seconds (`remote-agent ready`): exit 0 when it answers, else
# one line on stdout with kubectl's error (e.g. Unable to connect to the server: ... no route to host) and exit 1.
# Settings: REMOTE_CONTEXT (kube context), required: every op but release refuses without it; REMOTE_POOL (warm pool),
# unset by default: acquire then claims from the namespace's only warm pool, and refuses, naming them, when it holds
# none or several; REMOTE_NAMESPACE (agents), REMOTE_HOURS (2), REMOTE_KEEP, REMOTE_CLAIM_TIMEOUT (seconds acquire waits
# for the claim to be Ready, 180);
# REMOTE_TASK (set by remote-agent.sh from --name, a valid label value).
# The claim and its pod are labelled sandbox.users.io/remote-agent-run=<run> and, with REMOTE_TASK,
# sandbox.users.io/remote-agent-task=<task>, so `kubectl get pods -L sandbox.users.io/remote-agent-task` tells the
# runs apart. agent-sandbox rejects pod labels outside its allowed domains (default: sandbox.users.io).
set -euo pipefail

# shellcheck source=lib.sh disable=SC1091
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

context="${REMOTE_CONTEXT:-}"
namespace="${REMOTE_NAMESPACE:-agents}"
pool="${REMOTE_POOL:-}"
hours="${REMOTE_HOURS:-2}"
claim_timeout="${REMOTE_CLAIM_TIMEOUT:-180}"

kc() { kubectl --context "$context" -n "$namespace" "$@"; }

# GNU tar in the pod would warn about the xattr headers macOS tar adds.
untar='tar -x --no-same-owner --warning=no-unknown-keyword -f -'

op="${1:-}"
problem=""
[ -n "$context" ] || problem="REMOTE_CONTEXT not set: the kube context (remote.context; \`remote-agent setup\`)"
if [ -n "$problem" ]; then
  # acquire already said it; release has nothing to remove.
  [ "$op" = release ] && exit 0
  if [ "$op" = check ] || [ "$op" = ping ]; then echo "$problem"; else say "$problem"; fi
  exit 1
fi
# find_pool prints the pool to claim from: REMOTE_POOL, else the namespace's only warm pool. Else it prints why not
# and fails.
find_pool() {
  local names count
  [ -z "$pool" ] || { printf '%s\n' "$pool"; return 0; }
  if ! names="$(kc get sandboxwarmpools -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' 2>&1)"; then
    echo "no remote.pool set, and the warm pools in namespace $namespace (context $context) could not be listed: $(printf '%s\n' "$names" | grep . | tail -1 || true)"
    return 1
  fi
  names="$(printf '%s\n' "$names" | grep . || true)"
  count="$(printf '%s\n' "$names" | grep -c . || true)"
  case "$count" in
    1) printf '%s\n' "$names" ;;
    0) echo "no warm pool in namespace $namespace (context $context): create one, or set remote.namespace to the one holding it"; return 1 ;;
    *) echo "several warm pools in namespace $namespace (context $context): $(printf '%s\n' "$names" | paste -sd ' ' -); pick one with remote.pool (\`remote-agent setup\`)"; return 1 ;;
  esac
}

case "$op" in
  acquire)
    claim="$2"
    if ! found="$(find_pool)"; then say "$found"; exit 1; fi
    pool="$found"
    labels="sandbox.users.io/remote-agent-run: $claim"
    [ -z "${REMOTE_TASK:-}" ] || labels="$labels, sandbox.users.io/remote-agent-task: $REMOTE_TASK"
    end=$(( $(date +%s) + hours * 3600 ))
    # GNU date takes -d @epoch, BSD date -r epoch.
    shutdown="$(date -u -d "@$end" +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || date -u -r "$end" +%Y-%m-%dT%H:%M:%SZ)"
    kc apply -f - >/dev/null <<YAML
apiVersion: extensions.agents.x-k8s.io/v1beta1
kind: SandboxClaim
metadata:
  name: $claim
  labels: {$labels}
spec:
  additionalPodMetadata:
    labels: {$labels}
  warmPoolRef:
    name: $pool
  lifecycle:
    shutdownTime: "$shutdown"
    shutdownPolicy: Delete
YAML
    # Wait for Ready, but stop at once on a failure the controller does not get past by itself (e.g.
    # InvalidMetadata); the reasons skipped below are the ones agent-sandbox reports while it is still working.
    give_up=$((SECONDS + claim_timeout))
    while :; do
      conditions="$(kc get sandboxclaim "$claim" \
        -o jsonpath='{range .status.conditions[*]}{.type}{"\t"}{.status}{"\t"}{.reason}{"\t"}{.message}{"\n"}{end}' || true)"
      [ "$(printf '%s\n' "$conditions" | awk -F '\t' '$1 == "Ready" { print $2 }')" != True ] || break
      failed="$(printf '%s\n' "$conditions" | awk -F '\t' '$2 == "False" && ($3 != "" || $4 != "") &&
        $3 !~ /^(SandboxNotReady|SandboxCreatePending|SandboxMissing|AdoptionConflict|DependenciesNotReady|ReconcilerError)$/ {
          print $1 " " $3 ": " $4 }')"
      if [ -n "$failed" ]; then
        say "sandboxclaim/$claim failed:"
        printf '%s\n' "$failed" | sed 's/^/  /' >&2
        exit 1
      fi
      if [ "$SECONDS" -ge "$give_up" ]; then
        say "sandboxclaim/$claim not Ready after ${claim_timeout}s; its conditions:"
        if [ -z "$conditions" ]; then echo "  (none)" >&2; fi
        printf '%s\n' "$conditions" | awk -F '\t' 'NF { print "  " $1 "=" $2 " " $3 ": " $4 }' >&2
        exit 1
      fi
      sleep 2
    done
    sandbox="$(kc get sandboxclaim "$claim" -o jsonpath='{.status.sandbox.name}')"
    pod="$(kc get sandbox "$sandbox" -o jsonpath='{.metadata.annotations.agents\.x-k8s\.io/pod-name}')"
    pod="${pod:-$sandbox}"
    node="$(kc get pod "$pod" -o jsonpath='{.spec.nodeName}' 2>/dev/null || true)"
    say "claimed $claim ($pod${node:+ on $node})"
    printf '%s\n' "$pod"
    ;;
  put)
    dir="\"\$HOME\"/$(sq "$4")"
    kc exec -i "$3" -- sh -c "mkdir -p $dir && gzip -dc | $untar -C $dir"
    ;;
  run)
    pod="$3"
    shift 3
    kc exec -i "$pod" -- "$@"
    ;;
  get)
    kc exec "$3" -- sh -c "tar -cf - -C \"\$HOME\"/$(sq "$4") ."
    ;;
  release)
    if [ -n "${REMOTE_KEEP:-}" ]; then
      say "kept sandboxclaim/$2"
    else
      kc delete sandboxclaim "$2" --wait=false --ignore-not-found >/dev/null || true
    fi
    ;;
  check)
    command -v kubectl >/dev/null 2>&1 || { echo "kubectl not found on PATH"; exit 1; }
    # Captured first: under pipefail, grep -q stopping early could fail kubectl with SIGPIPE.
    contexts="$(kubectl config get-contexts -o name 2>/dev/null || true)"
    if ! grep -qxF "$context" < <(printf '%s\n' "$contexts"); then
      echo "kube context $context not found (kubectl config get-contexts; REMOTE_CONTEXT to pick another)"
      exit 1
    fi
    missing=0
    for what in sandboxclaims.extensions.agents.x-k8s.io pods/exec; do
      # A subresource is asked with --subresource: `can-i create pods/exec` asks about a pod named exec.
      case "$what" in
        */*) ask="${what%%/*} --subresource=${what#*/}" ;;
        *) ask="$what" ;;
      esac
      # shellcheck disable=SC2086 # $ask is one resource and an optional flag, no spaces inside either
      if [ "$(kc auth can-i create $ask 2>/dev/null || true)" != yes ]; then
        echo "no permission to create ${what%%.*} in namespace $namespace (context $context)"
        missing=1
      fi
    done
    if [ -z "$pool" ]; then
      if ! found="$(find_pool)"; then echo "$found"; missing=1; fi
    elif err="$(kc get sandboxwarmpool "$pool" -o name 2>&1 >/dev/null)"; then :
    elif grep -q 'NotFound\|not found' < <(printf '%s' "$err"); then
      echo "warm pool $pool not found in namespace $namespace (context $context): set remote.pool (or remote.namespace) to one that exists"
      missing=1
    fi
    exit "$missing"
    ;;
  ping)
    command -v kubectl >/dev/null 2>&1 || { echo "kubectl not found on PATH"; exit 1; }
    if ! err="$(kubectl --context "$context" --request-timeout=5s version 2>&1 >/dev/null)"; then
      echo "context $context: $(printf '%s\n' "$err" | grep . | tail -1 || true)"
      exit 1
    fi
    ;;
  *)
    echo "usage: cluster.sh acquire|put|run|get|release|check|ping <run> [<pod> ...]" >&2
    exit 1
    ;;
esac
