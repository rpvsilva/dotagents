#!/usr/bin/env bash
# Runs `scripts/remote-agent.sh image` against the stub docker and ssh in tests/lib/remote-stubs.sh and a stub curl
# for the registry: a newer build of the default image is offered and pulled only with --yes, an up-to-date or
# unpulled image is left, remote.image pinned to an older release is moved to this checkout's VERSION only with --yes,
# and an image of your own, REMOTE_IMAGE in the environment, the cluster backend and an unreachable registry are left
# alone. Without a terminal or --yes it changes nothing and names the command.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The runner image the `image` Setting defaults to, and its repository.
IMAGE="$(jq -r .image.default "$REPO/remote/settings.json" | tr -d '\r')"
REPO_IMAGE="${IMAGE%:*}"
VERSION="$(tr -d '[:space:]' <"$REPO/VERSION")"
VERSION="${VERSION%%+*}"
# shellcheck source=lib/remote-stubs.sh disable=SC1091
. "$REPO/tests/lib/remote-stubs.sh"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

S="$SANDBOX/state"
H="$SANDBOX/home"
mkdir -p "$H"
stub_docker "$SANDBOX/bin" "$S"
stub_ssh "$SANDBOX/bin" "$S"
# The registry: a token, then the tag's digest from $S/registry-digest; down with $S/registry-down. Calls in $S/curl.
cat >"$SANDBOX/bin/curl" <<EOF
#!/bin/sh
echo "curl \$*" >>"$S/curl"
[ ! -e "$S/registry-down" ] || exit 7
case "\$*" in
  *"/token?"*) echo '{"token":"t"}' ;;
  *"/manifests/"*) printf 'HTTP/2 200\r\ndocker-content-digest: %s\r\n\r\n' "\$(cat "$S/registry-digest")" ;;
  *) exit 22 ;;
esac
EOF
chmod +x "$SANDBOX/bin/curl"

config() { remote_config "$SANDBOX/config" "$@"; }
# Runs `remote-agent image` with its arguments, stdin not a terminal; output in $SANDBOX/out, stub calls in $S/calls.
image() {
  rm -f "$S/calls" "$S/curl"
  (cd "$SANDBOX" && HOME="$H" PATH="$SANDBOX/bin:$PATH" XDG_CONFIG_HOME="$SANDBOX/config" \
    "$REPO/scripts/remote-agent.sh" image "$@") </dev/null >"$SANDBOX/out" 2>&1
}
out() { cat "$SANDBOX/out"; }
saved_image() { XDG_CONFIG_HOME="$SANDBOX/config" "$REPO/scripts/settings.sh" get remote image --machine; }
pulled() { grep -q "^pull " "$S/calls" 2>/dev/null; }

# A newer build of the default image: offered, the command named, nothing pulled without --yes.
config REMOTE_BACKEND=docker
echo sha256:aaaa >"$S/image-digest"
echo sha256:bbbb >"$S/registry-digest"
echo sha256:bbbb >"$S/pull-digest"
image || fail "stale: exit $?: $(out)"
grep -q "a newer $IMAGE is out" "$SANDBOX/out" || fail "stale: not offered: $(out)"
grep -q "remote-agent image --yes" "$SANDBOX/out" || fail "stale: command not named: $(out)"
! pulled || fail "stale: pulled without --yes"
grep -q "/token?scope=repository:${REPO_IMAGE#*/}:pull" "$S/curl" || fail "stale: no anonymous token asked: $(cat "$S/curl")"
grep -q "/v2/${REPO_IMAGE#*/}/manifests/${IMAGE##*:}" "$S/curl" || fail "stale: wrong manifest asked: $(cat "$S/curl")"

# With --yes: pulled, and then up to date.
image --yes || fail "stale --yes: exit $?: $(out)"
pulled || fail "stale --yes: not pulled: $(out)"
grep -q "pulled $IMAGE" "$SANDBOX/out" || fail "stale --yes: not said: $(out)"
image || fail "fresh: exit $?: $(out)"
grep -q "$IMAGE is up to date" "$SANDBOX/out" || fail "fresh: not said up to date: $(out)"
! pulled || fail "fresh: pulled"

# A pull that fails: the exit says so.
echo sha256:cccc >"$S/registry-digest"
: >"$S/no-pull"
if image --yes; then fail "pull refused: exit 0: $(out)"; fi
rm -f "$S/no-pull"

# Not pulled yet: left for the next run, no registry call.
: >"$S/image-missing"
image --yes || fail "missing: exit $?: $(out)"
grep -q "not pulled yet" "$SANDBOX/out" || fail "missing: not said: $(out)"
! pulled || fail "missing: pulled"
[ ! -s "$S/curl" ] || fail "missing: asked the registry"
rm -f "$S/image-missing"

# The registry does not answer: said, no question.
: >"$S/registry-down"
image --yes || fail "registry down: exit $?: $(out)"
grep -q "could not reach ${REPO_IMAGE%%/*}" "$SANDBOX/out" || fail "registry down: not said: $(out)"
! pulled || fail "registry down: pulled"
rm -f "$S/registry-down"

# SSH in container mode: the digest and the pull run on the host.
config REMOTE_BACKEND=ssh REMOTE_SSH_HOST=me@build-box
echo sha256:aaaa >"$S/image-digest"
image --yes || fail "ssh: exit $?: $(out)"
pulled || fail "ssh: not pulled: $(out)"
grep -q "pulling $IMAGE on me@build-box" "$SANDBOX/out" || fail "ssh: not pulled on the host: $(out)"

# Pinned to an older release: moving remote.image is offered, done only with --yes.
config REMOTE_BACKEND=docker REMOTE_IMAGE="$REPO_IMAGE:0.0.1"
image || fail "pinned: exit $?: $(out)"
grep -q "Move remote.image\|settings set remote image $REPO_IMAGE:$VERSION --machine" "$SANDBOX/out" || fail "pinned: not offered: $(out)"
[ "$(saved_image)" = "$REPO_IMAGE:0.0.1" ] || fail "pinned: moved without --yes: $(saved_image)"
image --yes || fail "pinned --yes: exit $?: $(out)"
[ "$(saved_image)" = "$REPO_IMAGE:$VERSION" ] || fail "pinned --yes: not moved to $VERSION: $(saved_image)"
! pulled || fail "pinned --yes: pulled (the next run pulls it)"

# Pinned to this release or a newer one: left.
config REMOTE_BACKEND=docker REMOTE_IMAGE="$REPO_IMAGE:999.0.0"
image --yes || fail "pinned newer: exit $?: $(out)"
[ "$(saved_image)" = "$REPO_IMAGE:999.0.0" ] || fail "pinned newer: moved: $(saved_image)"

# Left alone: an image of your own, REMOTE_IMAGE in the environment, the cluster.
config REMOTE_BACKEND=docker REMOTE_IMAGE=ghcr.io/you/runner:1
image --yes || fail "own: exit $?: $(out)"
grep -q "not the default image" "$SANDBOX/out" || fail "own: not said: $(out)"
[ ! -e "$S/calls" ] || fail "own: called docker: $(cat "$S/calls")"
config REMOTE_BACKEND=docker
(cd "$SANDBOX" && REMOTE_IMAGE="$REPO_IMAGE:main" HOME="$H" PATH="$SANDBOX/bin:$PATH" XDG_CONFIG_HOME="$SANDBOX/config" \
  "$REPO/scripts/remote-agent.sh" image --yes) </dev/null >"$SANDBOX/out" 2>&1 || fail "env: exit $?: $(out)"
grep -q "REMOTE_IMAGE is set in the environment" "$SANDBOX/out" || fail "env: not said: $(out)"
config REMOTE_BACKEND=cluster REMOTE_CONTEXT=kind
rm -f "$S/calls"
image --yes || fail "cluster: exit $?: $(out)"
grep -q "SandboxTemplate" "$SANDBOX/out" || fail "cluster: not said: $(out)"
[ ! -e "$S/calls" ] || fail "cluster: called docker: $(cat "$S/calls")"

# No backend: silent.
config
image --yes || fail "no backend: exit $?: $(out)"
[ ! -s "$SANDBOX/out" ] || fail "no backend: said something: $(out)"

[ "$fails" -eq 0 ] || { echo "remote-agent-image.test.sh: $fails failed"; exit 1; }
echo "remote-agent-image.test.sh: ok"
