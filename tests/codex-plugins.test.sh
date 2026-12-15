#!/usr/bin/env bash
# Runs scripts/codex-plugins.sh against a stub codex and checks what it adds and installs.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# Stub codex: lists come from $SANDBOX/{markets,plugins} (one name per line; a plugin line "<id> off" is installed
# but disabled), in codex's JSON shapes; marketplace add and plugin add append to them and log the call; a plugin
# named "broken@m" fails to install. An added marketplace is named after its source's last part.
mkdir "$SANDBOX/bin"
cat >"$SANDBOX/bin/codex" <<EOF
#!/usr/bin/env bash
echo "\$*" >>"$SANDBOX/calls"
case "\$2 \$3 \$4" in
  "marketplace list --json") jq -R '{name: .}' "$SANDBOX/markets" | jq -s '{marketplaces: .}' ;;
  "list --json ") jq -R 'split(" ") | {pluginId: .[0], installed: true, enabled: (.[1] != "off")}' "$SANDBOX/plugins" | jq -s '{installed: ., available: []}' ;;
  "marketplace add "*) echo "\${4##*/}" >>"$SANDBOX/markets" ;;
  "add "*) [ "\$3" = broken@m ] && exit 1; echo "\$3" >>"$SANDBOX/plugins" ;;
esac
EOF
chmod +x "$SANDBOX/bin/codex"

cat >"$SANDBOX/plugins.txt" <<'EOF'
# a comment, then a blank line

have@official owner/official
new@official owner/official
other@extra owner/extra
EOF

# Runs the script; $1 is the wanted exit ("ok" or "fail").
plugins() {
  local want="$1" got
  : >"$SANDBOX/calls"
  if PATH="$SANDBOX/bin:$PATH" "$REPO/scripts/codex-plugins.sh" "$SANDBOX/plugins.txt" >"$SANDBOX/out"; then got=ok; else got=fail; fi
  [ "$got" = "$want" ] || fail "wanted $want, got $got: $(cat "$SANDBOX/out")"
}
called() { grep -qxF -- "$1" "$SANDBOX/calls" || fail "not called: codex $1"; }
not_called() { if grep -qF -- "$1" "$SANDBOX/calls"; then fail "called: codex $1"; fi; }

# First run: missing marketplace added once, missing plugins installed, present one left alone.
echo official >"$SANDBOX/markets"
echo have@official >"$SANDBOX/plugins"
plugins ok
called "plugin marketplace add owner/extra"
not_called "marketplace add owner/official"
called "plugin add new@official"
called "plugin add other@extra"
not_called "add have@official"

# Second run: nothing to do.
plugins ok
not_called "add"
grep -q "already installed" "$SANDBOX/out" || fail "second run did not say already installed"

# A CRLF plugins file (a Windows checkout) reads the same: no carriage return reaches a source or an id.
printf 'new@extra owner/extra\r\n' >"$SANDBOX/plugins.txt"
: >"$SANDBOX/markets"
: >"$SANDBOX/plugins"
plugins ok
called "plugin marketplace add owner/extra"
called "plugin add new@extra"

# A failed install is reported, the rest still installs, and the exit is non-zero.
printf 'broken@m o/m\nlate@m o/m\n' >"$SANDBOX/plugins.txt"
plugins fail
called "plugin add late@m"
grep -q "broken@m: install failed" "$SANDBOX/out" || fail "failed install not reported"

# A plugin installed but turned off stays off: no add, said so.
echo 'off@m o/m' >"$SANDBOX/plugins.txt"
echo m >"$SANDBOX/markets"
echo 'off@m off' >"$SANDBOX/plugins"
plugins ok
not_called "add"
grep -q "off@m: turned off in Codex's config.toml, left off" "$SANDBOX/out" || fail "plugin turned off not reported"

[ "$fails" -eq 0 ] || { echo "codex-plugins.test.sh: $fails failure(s)"; exit 1; }
echo "codex-plugins.test.sh: ok"
