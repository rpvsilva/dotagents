#!/usr/bin/env bash
# Checks the saved selection (scripts/selection.sh, written by install.sh and uninstall.sh) and `install.sh --update`
# (scripts/update.sh) against a throwaway origin repo made from this checkout's files, with releases v1.0.0, v1.1.0
# and v2.0.0, and clones of it: on a release tag, shallow, and on a branch.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

export GIT_AUTHOR_NAME=test GIT_AUTHOR_EMAIL=test@example.com GIT_COMMITTER_NAME=test GIT_COMMITTER_EMAIL=test@example.com
export GIT_CONFIG_NOSYSTEM=1 DOTAGENTS_SKIP_PLUGINS=1 XDG_CONFIG_HOME="" XDG_CACHE_HOME=""

# Runs script $3 of checkout $1 with home $2 and the arguments after, stdin closed (no terminal).
run() { HOME="$2" "$1/$3" "${@:4}" </dev/null; }
saved() { cat "$1/.config/dotagents/installed" 2>/dev/null | grep -v '^#' || true; }
version() { tr -d '[:space:]' <"$1/VERSION"; }

# The origin: this checkout's files (tracked and untracked, ignored and dev-only folders left out), one commit and tag
# per release.
origin="$SANDBOX/origin"
mkdir -p "$origin"
git -C "$REPO" ls-files -z -co --exclude-standard -- . ':!evals' ':!tools' | while IFS= read -r -d '' f; do
  [ -e "$REPO/$f" ] || [ -L "$REPO/$f" ] && printf '%s\0' "$f"
done | tar -C "$REPO" --null -T - -cf - | tar -C "$origin" -xf -
git -C "$origin" init --quiet --initial-branch=main
release() {
  echo "$1" >"$origin/VERSION"
  printf '# Changelog\n\n## [%s](https://example.com) (2026-01-01)\n\n* %s\n\n%s' "$1" "$2" \
    "$(sed -n '/^## /,$p' "$origin/CHANGELOG.md" 2>/dev/null)" >"$origin/CHANGELOG.md.new"
  mv "$origin/CHANGELOG.md.new" "$origin/CHANGELOG.md"
  git -C "$origin" add -A
  git -C "$origin" commit --quiet -m "release $1"
  git -C "$origin" tag "v$1"
}
: >"$origin/CHANGELOG.md"
release 1.0.0 "first"
release 1.1.0 "the minor change"

# A tag checkout: install saves the selection, --update moves to the newest release and installs it again.
user="$SANDBOX/user"
home="$SANDBOX/home"
mkdir -p "$home/.claude"
git clone --quiet -c advice.detachedHead=false --branch v1.0.0 "file://$origin" "$user"
run "$user" "$home" install.sh claude pr-loop >/dev/null
[ "$(saved "$home")" = $'tool claude\npart pr-loop' ] || fail "install did not save claude pr-loop: $(saved "$home")"
out="$(run "$user" "$home" install.sh --update 2>&1)" || fail "update to 1.1.0 failed: $out"
[ "$(version "$user")" = 1.1.0 ] || fail "update left version $(version "$user"), want 1.1.0"
grep -q "dotagents 1.1.0 is out (you have 1.0.0)" <<<"$out" || fail "update did not name the versions: $out"
grep -q "the minor change" <<<"$out" || fail "update did not print the changelog: $out"
if grep -q "^\* first" <<<"$out"; then fail "update printed the installed version's changelog: $out"; fi
[ "$(readlink "$home/.claude/skills/ship-pr")" = "$home/.agents/skills/ship-pr" ] || fail "update did not keep the ship-pr skill installed"
[ "$(readlink "$home/.agents/skills/ship-pr")" = "$user/skills/ship-pr" ] || fail "ship-pr skill not linked into the checkout"
[ "$(saved "$home")" = $'tool claude\npart pr-loop' ] || fail "update changed the selection: $(saved "$home")"

out="$(run "$user" "$home" install.sh --update 2>&1)" || fail "update when up to date failed: $out"
grep -q "up to date" <<<"$out" || fail "update when up to date did not say so: $out"

# A major release: refused without a terminal or --yes, taken with --yes.
release 2.0.0 "the breaking change"
out="$(run "$user" "$home" install.sh --update 2>&1)" && fail "major update without --yes exited 0: $out"
[ "$(version "$user")" = 1.1.0 ] || fail "major update without --yes moved the checkout"
grep -q -- "--yes" <<<"$out" || fail "major update refusal did not name --yes: $out"
out="$(run "$user" "$home" install.sh --update --yes 2>&1)" || fail "major update with --yes failed: $out"
[ "$(version "$user")" = 2.0.0 ] || fail "major update with --yes left version $(version "$user")"

# A shallow clone of a tag fetches the new tag alone.
shallow="$SANDBOX/shallow"
git clone --quiet -c advice.detachedHead=false --depth 1 --branch v1.0.0 "file://$origin" "$shallow"
out="$(run "$shallow" "$home" install.sh --update --yes 2>&1)" || fail "shallow update failed: $out"
[ "$(version "$shallow")" = 2.0.0 ] || fail "shallow update left version $(version "$shallow")"

# A branch: fast-forwards to its upstream and prints the commits coming in.
branch="$SANDBOX/branch"
git clone --quiet "file://$origin" "$branch"
git -C "$branch" reset --quiet --hard v1.1.0
out="$(run "$branch" "$home" install.sh --update --yes 2>&1)" || fail "branch update failed: $out"
[ "$(git -C "$branch" rev-parse HEAD)" = "$(git -C "$origin" rev-parse main)" ] || fail "branch update did not reach origin/main"
grep -q "release 2.0.0" <<<"$out" || fail "branch update did not list the commits: $out"
out="$(run "$branch" "$home" install.sh --update 2>&1)" || fail "branch update when up to date failed: $out"
grep -q "up to date" <<<"$out" || fail "branch update when up to date did not say so: $out"

# A part the new version lacks is named and left out; the rest installs.
git -C "$user" -c advice.detachedHead=false checkout --quiet v1.1.0
echo "part ghost" >>"$home/.config/dotagents/installed"
out="$(run "$user" "$home" install.sh --update --yes 2>&1)" || fail "update with an unknown saved part failed: $out"
grep -q "ghost: not in dotagents 2.0.0" <<<"$out" || fail "update did not name the unknown part: $out"

# Refusals: uncommitted changes, no saved selection, an unknown option.
echo "local edit" >>"$user/README.md"
out="$(run "$user" "$home" install.sh --update --yes 2>&1)" && fail "update with uncommitted changes exited 0"
grep -q "uncommitted changes" <<<"$out" || fail "dirty refusal did not say why: $out"
git -C "$user" checkout --quiet -- README.md
empty="$SANDBOX/empty"
mkdir -p "$empty"
out="$(run "$user" "$empty" install.sh --update 2>&1)" && fail "update with no saved selection exited 0"
grep -q "no saved selection" <<<"$out" || fail "no-selection refusal did not say why: $out"
out="$(run "$user" "$home" install.sh --update --nope 2>&1)" && fail "update with an unknown option exited 0: $out"

# --check names an update and changes nothing; up to date or unreachable, it prints nothing and exits 0.
chk="$SANDBOX/chk"
git clone --quiet -c advice.detachedHead=false --branch v1.0.0 "file://$origin" "$chk"
before="$(git -C "$chk" rev-parse HEAD)"
out="$("$chk/scripts/update.sh" --check 2>&1)" || fail "--check exited non-zero: $out"
[ "$out" = "dotagents 2.0.0 is out (you have 1.0.0): run $chk/install.sh --update" ] || fail "--check on 1.0.0 printed: $out"
[ "$(git -C "$chk" rev-parse HEAD)" = "$before" ] || fail "--check moved the checkout"
out="$("$user/scripts/update.sh" --check 2>&1)" || fail "--check up to date exited non-zero"
[ -z "$out" ] || fail "--check up to date printed: $out"
git -C "$branch" reset --quiet --hard v1.1.0
out="$("$branch/scripts/update.sh" --check 2>&1)" || fail "--check on a branch exited non-zero"
grep -q "^dotagents: main has new commits on origin (you have 1.1.0)" <<<"$out" || fail "--check behind on a branch printed: $out"
git -C "$branch" merge --quiet --ff-only origin/main
out="$("$branch/scripts/update.sh" --check 2>&1)" || fail "--check on an up-to-date branch exited non-zero"
[ -z "$out" ] || fail "--check on an up-to-date branch printed: $out"
git -C "$shallow" remote set-url origin "$SANDBOX/nowhere"
git -C "$shallow" -c advice.detachedHead=false checkout --quiet --detach
out="$("$shallow/scripts/update.sh" --check 2>&1)" || fail "--check with no remote exited non-zero: $out"
[ -z "$out" ] || fail "--check with no remote printed: $out"

# The update-check hook, linked as install.sh links it: no line until a background check has run, then the line as
# JSON; once HEAD moves, nothing from the old check.
hh="$SANDBOX/hookhome"
mkdir -p "$hh/.agents/hooks"
ln -s "$chk/scripts/hooks/update-check.sh" "$hh/.agents/hooks/update-check.sh"
hook() { HOME="$hh" "$hh/.agents/hooks/update-check.sh" <<<'{"hook_event_name": "SessionStart"}'; }
out="$(hook)" || fail "update-check exited non-zero"
[ -z "$out" ] || fail "update-check printed before any check: $out"
cache="$hh/.cache/dotagents/update-check"
for _ in $(seq 1 100); do [ -n "$(sed -n 3p "$cache" 2>/dev/null)" ] && break; sleep 0.3; done
[ "$(sed -n 2p "$cache")" = "$before" ] || fail "update-check cached another HEAD: $(cat "$cache")"
out="$(hook)"
[ "$(jq -r .systemMessage <<<"$out" 2>/dev/null)" = "dotagents 2.0.0 is out (you have 1.0.0): run $chk/install.sh --update" ] ||
  fail "update-check after a check printed: $out"
git -C "$chk" -c advice.detachedHead=false checkout --quiet v2.0.0
out="$(hook)"
[ -z "$out" ] || fail "update-check after HEAD moved printed the old line: $out"
for _ in $(seq 1 100); do [ "$(sed -n 2p "$cache")" = "$(git -C "$chk" rev-parse HEAD)" ] && break; sleep 0.3; done
sleep 1

# install.sh with the updates group links the hook and wires it into Claude Code's SessionStart.
uh="$SANDBOX/updhome"
mkdir -p "$uh/.claude"
run "$REPO" "$uh" install.sh claude updates >/dev/null
[ "$(readlink "$uh/.agents/hooks/update-check.sh")" = "$REPO/scripts/hooks/update-check.sh" ] || fail "updates did not link update-check"
jq -e '.hooks.SessionStart[].hooks[].command | select(test("update-check.sh"))' "$uh/.claude/settings.json" >/dev/null ||
  fail "updates did not wire update-check into Claude's SessionStart"

# uninstall.sh takes out of the selection what it removes.
h="$SANDBOX/sel"
mkdir -p "$h/.claude"
run "$REPO" "$h" install.sh claude pr-loop small-tools >/dev/null
run "$REPO" "$h" install.sh shared remote >/dev/null
[ "$(saved "$h")" = $'tool claude\ntool shared\npart pr-loop\npart remote\npart small-tools' ] ||
  fail "installs did not add up in the selection: $(saved "$h")"
run "$REPO" "$h" uninstall.sh --dry-run remote >/dev/null
grep -qx "part remote" <<<"$(saved "$h")" || fail "uninstall --dry-run changed the selection"
run "$REPO" "$h" uninstall.sh remote >/dev/null
if grep -qx "part remote" <<<"$(saved "$h")"; then fail "uninstall remote kept it in the selection"; fi
run "$REPO" "$h" uninstall.sh ship-pr >/dev/null
s="$(saved "$h")"
if grep -qx "part pr-loop" <<<"$s" || grep -qx "part ship-pr" <<<"$s"; then fail "uninstall ship-pr kept pr-loop whole: $s"; fi
grep -qx "part fix-pr" <<<"$s" || fail "uninstall ship-pr dropped pr-loop's other parts: $s"
run "$REPO" "$h" uninstall.sh shared >/dev/null 2>&1 || true
run "$REPO" "$h" uninstall.sh claude >/dev/null
if grep -qx "tool claude" <<<"$(saved "$h")"; then fail "uninstall claude kept the tool in the selection"; fi
run "$REPO" "$h" uninstall.sh >/dev/null
[ ! -e "$h/.config/dotagents/installed" ] || fail "a full uninstall kept the selection: $(saved "$h")"

if [ "$fails" -gt 0 ]; then echo "$fails failure(s)"; exit 1; fi
echo "update: ok"
