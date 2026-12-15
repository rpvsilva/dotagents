#!/usr/bin/env bash
# Runs scripts/mcp-servers.sh against a throwaway $HOME and a stub claude, and checks each tool's config.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MCP="$REPO/scripts/mcp-servers.sh"
SANDBOX="$(mktemp -d)"
trap 'rm -rf "$SANDBOX"' EXIT
fails=0

fail() { echo "FAIL: $*"; fails=$((fails + 1)); }

# Passes when jq filter $2 is true on file $1.
check() { jq -e "$2" "$1" >/dev/null || fail "$3"; }

# Stub claude: mcp add-json/remove edit $HOME/.claude.json like the real one, and log the call.
mkdir "$SANDBOX/bin"
cat >"$SANDBOX/bin/claude" <<EOF
#!/usr/bin/env bash
echo "\$*" >>"$SANDBOX/calls"
f="\$HOME/.claude.json"; [ -e "\$f" ] || echo '{}' >"\$f"
case "\$2" in
  add-json) jq --arg n "\$3" --argjson s "\$4" '.mcpServers[\$n] = \$s' "\$f" >"\$f.tmp" ;;
  remove) jq --arg n "\$3" 'del(.mcpServers[\$n])' "\$f" >"\$f.tmp" ;;
esac
mv "\$f.tmp" "\$f"
EOF
chmod +x "$SANDBOX/bin/claude"

cat >"$SANDBOX/servers.json" <<'EOF'
{ "mcpServers": {
  "local": { "type": "stdio", "command": "${HOME}/bin/srv", "args": ["--x"], "env": { "KEY": "${T_KEY}" } },
  "remote": { "type": "http", "url": "https://example.test/mcp", "headers": { "Authorization": "Bearer ${T_TOKEN}" } } } }
EOF

home="$SANDBOX/home"
mkdir -p "$home/.codex" "$home/.cursor"
printf 'model = "o3"\n' >"$home/.codex/config.toml"
echo '{"mcpServers": {"mine": {"command": "x"}}}' >"$home/.cursor/mcp.json"
printf 'T_KEY=k1\nT_TOKEN=t1\n' >"$SANDBOX/mcp.env"

# Runs the script for tool $1 with the secrets file $2; output in $SANDBOX/out.
mcp() {
  HOME="$home" PATH="$SANDBOX/bin:$PATH" DOTAGENTS_MCP_ENV="$2" "$MCP" "$1" "$SANDBOX/servers.json" "$SANDBOX/backup" >"$SANDBOX/out" \
    || fail "$1: exited non-zero: $(cat "$SANDBOX/out")"
}

# First run: every tool gets both servers with variables filled; other servers and keys survive.
: >"$SANDBOX/calls"
for t in claude cursor codex; do mcp "$t" "$SANDBOX/mcp.env"; done
c="$home/.claude.json"
# Windows jq sees $HOME as a native path, so only the command's tail is compared.
check "$c" '.mcpServers.local | (.command | endswith("/bin/srv")) and (del(.command) == {type: "stdio", args: ["--x"], env: {KEY: "k1"}})' "claude: local server wrong"
check "$c" '.mcpServers.remote.headers.Authorization == "Bearer t1"' "claude: header not filled"
grep -q "add-json local {.*} --scope user" "$SANDBOX/calls" || fail "claude: not added at user scope"
u="$home/.cursor/mcp.json"
check "$u" '.mcpServers.mine.command == "x"' "cursor: existing server lost"
check "$u" '.mcpServers.local.env.KEY == "k1" and (.mcpServers.local | has("type") | not)' "cursor: local server wrong"
check "$u" '.mcpServers.remote.url == "https://example.test/mcp"' "cursor: remote server missing"
# Pi: a new ~/.pi/agent/mcp.json, private, with the same shape as Cursor's.
mcp pi "$SANDBOX/mcp.env"
pf="$home/.pi/agent/mcp.json"
check "$pf" '.mcpServers.local.env.KEY == "k1" and (.mcpServers.local | has("type") | not)' "pi: local server wrong"
check "$pf" '.mcpServers.remote.headers.Authorization == "Bearer t1"' "pi: header not filled"
case "$(ls -l "$pf")" in -rw-------*) ;; *) fail "pi: new mcp.json is not private: $(ls -l "$pf")" ;; esac
cp "$pf" "$SANDBOX/pi1"
mcp pi "$SANDBOX/mcp.env"
cmp -s "$pf" "$SANDBOX/pi1" || fail "pi: second run changed mcp.json"
# OpenCode: a new ~/.config/opencode/opencode.json, private, each server in OpenCode's shape under mcp.servers; then a
# file of the user's keeps its keys and servers, and a second run changes nothing.
mcp opencode "$SANDBOX/mcp.env"
of="$home/.config/opencode/opencode.json"
check "$of" '.mcp.servers.local | (.command[0] | endswith("/bin/srv")) and (.command[1:] == ["--x"]) and
  (del(.command) == {type: "local", environment: {KEY: "k1"}})' "opencode: local server wrong: $(cat "$of")"
check "$of" '.mcp.servers.remote == {type: "remote", url: "https://example.test/mcp", headers: {Authorization: "Bearer t1"}}' \
  "opencode: remote server wrong: $(cat "$of")"
case "$(ls -l "$of")" in -rw-------*) ;; *) fail "opencode: new opencode.json is not private: $(ls -l "$of")" ;; esac
echo '{"model": "a/b", "mcp": {"servers": {"mine": {"type": "local", "command": ["x"]}}}}' >"$of"
mcp opencode "$SANDBOX/mcp.env"
check "$of" '.model == "a/b" and .mcp.servers.mine == {type: "local", command: ["x"]} and (.mcp.servers | keys == ["local", "mine", "remote"])' \
  "opencode: the user's keys or server lost: $(cat "$of")"
cp "$of" "$SANDBOX/oc1"
mcp opencode "$SANDBOX/mcp.env"
cmp -s "$of" "$SANDBOX/oc1" || fail "opencode: second run changed opencode.json"
toml="$home/.codex/config.toml"
grep -qx 'model = "o3"' < <(head -1 "$toml") || fail "codex: existing key lost"
grep -qx '\[mcp_servers."local"\]' "$toml" || fail "codex: local table missing"
grep -qx 'env = { "KEY" = "k1" }' "$toml" || fail "codex: env not written"
grep -qx 'http_headers = { "Authorization" = "Bearer t1" }' "$toml" || fail "codex: headers not written"
[ -n "$(find "$SANDBOX/backup" -name '*config.toml')" ] || fail "codex: original not backed up"

# Second run: no claude calls, files unchanged.
cp "$toml" "$SANDBOX/toml1"
cp "$u" "$SANDBOX/cursor1"
: >"$SANDBOX/calls"
for t in claude cursor codex; do mcp "$t" "$SANDBOX/mcp.env"; done
[ ! -s "$SANDBOX/calls" ] || fail "second run called claude: $(cat "$SANDBOX/calls")"
cmp -s "$toml" "$SANDBOX/toml1" || fail "codex: second run changed config.toml"
cmp -s "$u" "$SANDBOX/cursor1" || fail "cursor: second run changed mcp.json"

# Changed secret: claude server replaced, codex block rewritten in place, not doubled.
printf 'T_KEY=k2\nT_TOKEN=t1\n' >"$SANDBOX/mcp.env"
: >"$SANDBOX/calls"
mcp claude "$SANDBOX/mcp.env"
mcp codex "$SANDBOX/mcp.env"
grep -q "^mcp remove local --scope user" "$SANDBOX/calls" || fail "claude: changed server not removed first"
check "$c" '.mcpServers.local.env.KEY == "k2"' "claude: changed server not updated"
[ "$(grep -c '^\[mcp_servers."local"\]' "$toml")" = 1 ] || fail "codex: block doubled"
grep -qx 'env = { "KEY" = "k2" }' "$toml" || fail "codex: block not updated"

# Unset variable: that server is skipped and named; the rest installs.
printf 'T_KEY=k3\n' >"$SANDBOX/partial.env"
mcp cursor "$SANDBOX/partial.env"
grep -q "remote: skipped, T_TOKEN not set" "$SANDBOX/out" || fail "unset variable not reported"
check "$u" '.mcpServers.local.env.KEY == "k3"' "partial: set server not installed"

# New Cursor file is private, since it holds secrets (Windows has no such modes).
rm "$u"
mcp cursor "$SANDBOX/mcp.env"
if [[ "$OSTYPE" != msys* && "$OSTYPE" != cygwin* ]]; then
  [ "$(stat -c %a "$u" 2>/dev/null || stat -f %Lp "$u")" = 600 ] || fail "cursor: new mcp.json is not 600"
fi

[ "$fails" -eq 0 ] || { echo "mcp-servers.test.sh: $fails failure(s)"; exit 1; }
echo "mcp-servers.test.sh: ok"
