#!/usr/bin/env bash
# Offers a newer runner image, run as `remote-agent image [--yes]` and by `install.sh --update` (scripts/update.sh).
# Only the default image counts: remote.image in the repository of its declared default (remote/settings.json), on the
# docker backend or ssh in container mode. An image of your own, remote.images (built on the default: rebuild them),
# REMOTE_IMAGE set in the environment and the cluster backend (its SandboxTemplate picks the image) are left alone,
# with one line saying so.
#   - remote.image pinned to a release (x.y.z) older than this checkout's VERSION: asks to move remote.image to
#     VERSION's tag (`settings set remote image <repo>:<VERSION> --machine`). The release's image is published with it.
#   - Any other tag (main, latest, 2): compares the image's digest on the host with the registry's for that tag
#     (anonymously, through the registry's token endpoint) and, when they differ, asks to pull it. An image not on the
#     host yet is left: the next run pulls it.
# Asks on a terminal; --yes answers yes; elsewhere it prints the command to run and changes nothing. A registry that
# does not answer gives one line and no question. Exit 0 unless a change you chose fails.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# shellcheck source=remote-settings.sh disable=SC1091
. "$REPO/scripts/remote-settings.sh"

yes=0
for a in "$@"; do
  case "$a" in
    --yes) yes=1 ;;
    *) echo "usage: remote-agent image [--yes]" >&2; exit 1 ;;
  esac
done

note() { echo "  runner image: $*"; }

# True when the human says yes to question $1: --yes, or y on a terminal. Elsewhere prints command $2 and fails.
ask() {
  [ "$yes" -eq 0 ] || return 0
  if [ -t 0 ]; then
    local reply
    read -r -p "  $1 [y/N] " reply
    case "$reply" in y | Y | yes) return 0 ;; esac
    return 1
  fi
  note "run \`$2\` to take it"
  return 1
}

# True when version $1 is older than $2 (x.y.z).
older() {
  local a b i
  IFS=. read -r -a a <<<"$1"
  IFS=. read -r -a b <<<"$2"
  for i in 0 1 2; do
    [ "${a[i]:-0}" -eq "${b[i]:-0}" ] || { [ "${a[i]:-0}" -lt "${b[i]:-0}" ]; return; }
  done
  return 1
}

# Prints the registry's digest for tag $3 of repository $2 on registry host $1, nothing when it does not answer.
registry_digest() {
  local token
  command -v curl >/dev/null 2>&1 || return 0
  token="$(curl -fsS --max-time 10 "https://$1/token?scope=repository:$2:pull" 2>/dev/null | jq -r '.token // empty' 2>/dev/null || true)"
  [ -n "$token" ] || return 0
  curl -fsSI --max-time 10 -H "Authorization: Bearer $token" \
    -H 'Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json' \
    "https://$1/v2/$2/manifests/$3" 2>/dev/null | tr -d '\r' | sed -n 's/^[Dd]ocker-[Cc]ontent-[Dd]igest: *\(sha256:[0-9a-f]*\)$/\1/p' || true
}

env_image="${REMOTE_IMAGE:-}"
remote_settings "$PWD" || exit 1
case "${REMOTE_BACKEND:-}" in
  docker) ;;
  ssh) [ "${REMOTE_SSH_MODE:-container}" = container ] || { note "ssh in bare mode runs no image: nothing to check"; exit 0; } ;;
  cluster) note "the cluster's SandboxTemplate picks the image: not checked"; exit 0 ;;
  *) exit 0 ;;
esac
if [ -n "$env_image" ]; then
  note "REMOTE_IMAGE is set in the environment ($env_image): not checked"
  exit 0
fi
image="${REMOTE_IMAGE:-}"
default="$(jq -r '.image.default // empty' "$REPO/remote/settings.json")"
repo="${default%:*}"
case "$image" in
  "$repo":*) ;;
  *) note "$image is not the default image: not checked"; exit 0 ;;
esac
tag="${image#"$repo":}"
host="${repo%%/*}"
path="${repo#*/}"

version="$(tr -d '[:space:]' <"$REPO/VERSION")"
version="${version%%+*}"
if [[ "$tag" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
  if ! older "$tag" "$version"; then
    note "$image matches dotagents $version"
    exit 0
  fi
  # shellcheck disable=SC2088 # shown to the human, who runs it from their shell
  cmd="~/.agents/bin/settings set remote image $repo:$version --machine"
  echo "  runner image: remote.image is $image, and dotagents is now $version"
  ask "Move remote.image to $repo:$version?" "$cmd" || exit 0
  "$REPO/scripts/settings.sh" set remote image "$repo:$version" --machine >/dev/null
  note "remote.image is now $repo:$version (the next run pulls it)"
  exit 0
fi

backend="$REPO/scripts/remote-backends/$REMOTE_BACKEND.sh"
while IFS= read -r v; do export "${v?}"; done < <(compgen -v REMOTE_)
local_digests="$("$backend" digest 2>/dev/null || true)"
if [ -z "$local_digests" ]; then
  note "$image is not pulled yet: the next run pulls it"
  exit 0
fi
remote_digest="$(registry_digest "$host" "$path" "$tag")"
if [ -z "$remote_digest" ]; then
  note "could not reach $host to compare $image: not checked"
  exit 0
fi
if grep -qxF "$remote_digest" <<<"$local_digests"; then
  note "$image is up to date"
  exit 0
fi
echo "  runner image: a newer $image is out"
ask "Pull it now?" "remote-agent image --yes" || exit 0
"$backend" pull
note "pulled $image"
