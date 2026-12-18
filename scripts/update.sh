#!/usr/bin/env bash
# Updates this checkout and installs the saved selection again: what `./install.sh --update [--yes]` runs.
# --check changes nothing: it asks the remote alone (git ls-remote, no fetch), prints one line naming the update when
# there is one and nothing otherwise, and exits 0 either way, also when the remote cannot be reached. The update-check
# hook (scripts/hooks/update-check.sh) runs it once a day.
#   - On a branch (main, say): fetches its upstream, prints the commits coming in and fast-forwards to it.
#   - Detached (a release tag, as docs/releases.md clones one): finds the newest v<x.y.z> tag on the remote, prints the
#     CHANGELOG.md sections between this checkout's VERSION and it, and checks it out (a shallow clone fetches that
#     tag alone).
#   - A new major version breaks something an install relies on: it asks first on a terminal, and elsewhere stops
#     unless --yes is given.
#   - Then it runs the updated install.sh once per saved tool word with the saved groups and parts
#     (scripts/selection.sh), dropping and naming any the new version no longer has.
#   - Last, with remote-agent installed, it offers a newer runner image (scripts/remote-agent-image.sh: pull the
#     default image's new build, or move remote.image off an older release's tag), asking first; --yes answers yes.
#     It runs when dotagents is already up to date too, since the image is rebuilt weekly.
# It refuses a checkout with uncommitted changes to tracked files, a branch without an upstream or one that has
# diverged from it, and a home with no saved selection. Already up to date: says so and installs nothing.
# Everything runs inside main, which bash reads whole before it starts, so moving the checkout under it is safe.
set -euo pipefail

main() {
  local REPO yes=0 check=0 a
  REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
  for a in "$@"; do
    case "$a" in
      --yes) yes=1 ;;
      --check) check=1 ;;
      *) echo "usage: install.sh --update [--yes] | scripts/update.sh --check" >&2; return 1 ;;
    esac
  done
  if [ "$check" -eq 1 ]; then check "$REPO"; return 0; fi
  local sel="$REPO/scripts/selection.sh" tools parts
  tools="$("$sel" tools)"
  parts="$("$sel" parts)"
  if [ -z "$tools" ] || [ -z "$parts" ]; then
    echo "no saved selection in $("$sel" path): run ./install.sh with your tool and groups once, then --update" >&2
    return 1
  fi
  local g=(git -C "$REPO")
  "${g[@]}" rev-parse --git-dir >/dev/null 2>&1 || { echo "$REPO is not a git checkout: nothing to update" >&2; return 1; }
  if [ -n "$("${g[@]}" status --porcelain --untracked-files=no)" ]; then
    echo "$REPO has uncommitted changes: commit or stash them, then update" >&2
    return 1
  fi

  local cur new branch
  cur="$(tr -d '[:space:]' <"$REPO/VERSION")"
  if branch="$("${g[@]}" symbolic-ref -q --short HEAD)"; then
    local up
    up="$("${g[@]}" rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null)" ||
      { echo "branch $branch has no upstream: set one, or check out a release tag" >&2; return 1; }
    "${g[@]}" fetch --quiet "$("${g[@]}" config "branch.$branch.remote")"
    if [ "$("${g[@]}" rev-list --count "HEAD..$up")" -eq 0 ]; then
      echo "dotagents is up to date ($branch at $up, version $cur)"
      runner_image "$REPO" "$yes"
      return
    fi
    "${g[@]}" merge-base --is-ancestor HEAD "$up" ||
      { echo "branch $branch has diverged from $up: merge or rebase it yourself, then update" >&2; return 1; }
    new="$("${g[@]}" show "$up:VERSION" | tr -d '[:space:]')"
    echo "dotagents: $branch is $("${g[@]}" rev-list --count "HEAD..$up") commits behind $up (version $cur -> $new):"
    "${g[@]}" log --oneline --no-decorate "HEAD..$up" | head -n 40
    confirm_major "$cur" "$new" "$yes" || return 1
    "${g[@]}" merge --quiet --ff-only "$up"
  else
    local remote tag
    remote="$("${g[@]}" remote | grep -xF origin || "${g[@]}" remote | head -n 1)"
    [ -n "$remote" ] || { echo "$REPO has no remote to update from" >&2; return 1; }
    tag="$("${g[@]}" ls-remote --tags --refs "$remote" 'v*' | sed -n 's|.*refs/tags/\(v[0-9]*\.[0-9]*\.[0-9]*\)$|\1|p' |
      newest)"
    [ -n "$tag" ] || { echo "$remote has no release tags" >&2; return 1; }
    new="${tag#v}"
    if ! newer "$new" "$cur"; then
      echo "dotagents is up to date (version $cur; the latest release is $new)"
      runner_image "$REPO" "$yes"
      return
    fi
    if [ "$("${g[@]}" rev-parse --is-shallow-repository)" = true ]; then
      "${g[@]}" fetch --quiet --depth 1 "$remote" tag "$tag"
    else
      "${g[@]}" fetch --quiet --tags "$remote"
    fi
    echo "dotagents $new is out (you have $cur). What changed:"
    "${g[@]}" show "$tag:CHANGELOG.md" | changes "$cur"
    confirm_major "$cur" "$new" "$yes" || return 1
    "${g[@]}" -c advice.detachedHead=false checkout --quiet "$tag"
  fi
  echo "dotagents is now at $new; installing the saved selection again"

  # The saved words the new version still knows; the rest are named and left out.
  local known keep=() w t failed=0
  known="$(PARTS_REPO="$REPO" "$REPO/scripts/parts.sh" list | cut -f1; PARTS_REPO="$REPO" "$REPO/scripts/parts.sh" groups | cut -f1)"
  for w in $parts; do
    if grep -qxF "$w" <<<"$known"; then keep+=("$w"); else echo "  $w: not in dotagents $new, left out"; fi
  done
  [ ${#keep[@]} -gt 0 ] || { echo "none of the saved groups or parts is in dotagents $new: run ./install.sh with yours" >&2; return 1; }
  # `all` covers every tool, and any tool covers `shared`.
  if grep -qxF all <<<"$tools"; then tools=all; elif [ "$(wc -l <<<"$tools")" -gt 1 ]; then tools="$(grep -vxF shared <<<"$tools")"; fi
  for t in $tools; do "$REPO/install.sh" "$t" "${keep[@]}" || failed=1; done
  runner_image "$REPO" "$yes" || failed=1
  return "$failed"
}

# Checkout $1's runner image step, when remote-agent is installed; $2 = 1 answers yes to its questions.
runner_image() {
  [ -e "$HOME/.agents/bin/remote-agent" ] || return 0
  local flags=()
  [ "$2" -eq 0 ] || flags=(--yes)
  "$1/scripts/remote-agent-image.sh" ${flags[@]+"${flags[@]}"}
}

# --check for checkout $1: one line when its branch's upstream has a commit HEAD lacks, or, detached, when the remote has
# a newer release than VERSION. Never prompts: a remote asking for a password or an unknown host gives no line.
check() {
  local g=(git -C "$1") cur branch remote ref sha tag new
  export GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=true SSH_ASKPASS=true
  export GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh} -o BatchMode=yes -o ConnectTimeout=10"
  "${g[@]}" rev-parse --git-dir >/dev/null 2>&1 || return 0
  cur="$(tr -d '[:space:]' <"$1/VERSION")"
  if branch="$("${g[@]}" symbolic-ref -q --short HEAD)"; then
    remote="$("${g[@]}" config "branch.$branch.remote")" && ref="$("${g[@]}" config "branch.$branch.merge")" || return 0
    sha="$("${g[@]}" ls-remote "$remote" "$ref" 2>/dev/null | awk 'NR == 1 { print $1 }' || true)"
    [ -n "$sha" ] || return 0
    # Known and already in HEAD: nothing new. Unknown here: not fetched yet, so new.
    if "${g[@]}" cat-file -e "$sha^{commit}" 2>/dev/null && "${g[@]}" merge-base --is-ancestor "$sha" HEAD; then return 0; fi
    echo "dotagents: $branch has new commits on $remote (you have $cur): run $1/install.sh --update"
  else
    remote="$("${g[@]}" remote | grep -xF origin || "${g[@]}" remote | head -n 1)"
    [ -n "$remote" ] || return 0
    tag="$("${g[@]}" ls-remote --tags --refs "$remote" 'v*' 2>/dev/null |
      sed -n 's|.*refs/tags/\(v[0-9]*\.[0-9]*\.[0-9]*\)$|\1|p' | newest || true)"
    [ -n "$tag" ] || return 0
    new="${tag#v}"
    newer "$new" "$cur" || return 0
    echo "dotagents $new is out (you have $cur): run $1/install.sh --update"
  fi
}

# Prints the newest of the v<x.y.z> tags on stdin.
newest() {
  local t best=""
  while IFS= read -r t; do
    if [ -z "$best" ] || newer "${t#v}" "${best#v}"; then best="$t"; fi
  done
  echo "$best"
}

# True when version $1 is newer than $2 (x.y.z; a +<sha> suffix is ignored).
newer() {
  local a b i
  IFS=. read -r -a a <<<"${1%%+*}"
  IFS=. read -r -a b <<<"${2%%+*}"
  for i in 0 1 2; do
    [ "${a[i]:-0}" -eq "${b[i]:-0}" ] || { [ "${a[i]:-0}" -gt "${b[i]:-0}" ]; return; }
  done
  return 1
}

# Prints the changelog on stdin from its first release section down to, not including, version $1's; at most 60 lines.
changes() {
  awk -v cur="$1" '
    /^## / { on = 1; if (index($0, "## [" cur "]") == 1 || index($0, "## " cur " ") == 1) exit }
    on { print; if (++n == 60) { print "  ... (the rest is in CHANGELOG.md)"; exit } }'
}

# A new major version $2 over $1 goes ahead only with --yes ($3 = 1) or a yes on the terminal.
confirm_major() {
  [ "${2%%.*}" -gt "${1%%.*}" ] || return 0
  echo "dotagents $2 is a new major version: read its BREAKING CHANGES above before you go on"
  [ "$3" -eq 1 ] && return 0
  if [ -t 0 ]; then
    local reply
    read -r -p "Update to $2? [y/N] " reply
    case "$reply" in y | Y | yes) return 0 ;; esac
    echo "not updated"
    return 1
  fi
  echo "not updated: run ./install.sh --update --yes to take it" >&2
  return 1
}

main "$@"; exit $?
