#!/usr/bin/env bash
# Symlink this repo into each AI tool's config folders.
# Usage: ./install.sh [all|shared|claude|codex|cursor|pi|opencode] [<group>|<part>...]   (default: all tools, every group but personal)
#        ./install.sh --version   (this checkout's release, from VERSION; see docs/releases.md)
#        ./install.sh --update [--yes]   (moves this checkout to the latest release, or pulls its branch, then installs
#                                          the saved selection again: scripts/update.sh)
# Words come in any order: a tool word picks the tools, every other word a group or part (scripts/parts.sh list,
# groups.json). A selection installs those parts, core and every part they require, and nothing else; installs add up.
# The tool word and the groups and parts named, or every group a bare run installs, are added to the saved selection
# (scripts/selection.sh) that --update installs again.
# Existing real files are moved to ~/.dotagents-backup/<timestamp>/ before linking.
# Config files other tools also write to get snippets merged in instead (scripts/merge-json.sh).
# MCP servers come from mcp/servers.json, secrets from ~/.config/dotagents/mcp.env (scripts/mcp-servers.sh).
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

usage() { echo "usage: $0 [all|shared|claude|codex|cursor|pi|opencode] [<group>|<part>...] | --version | --update [--yes]"; exit 1; }

# The release this checkout is: VERSION, plus +<short sha> when HEAD is not that release's tag v<VERSION> (commits past
# it, or no release yet: 0.0.0). A copy without git, such as a release's source archive, prints VERSION alone.
if [ "${1:-}" = --version ]; then
  [ $# -eq 1 ] || usage
  version="$(tr -d '[:space:]' <"$REPO/VERSION")"
  if head="$(git -C "$REPO" rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null)" &&
    [ "$(git -C "$REPO" rev-parse -q --verify "refs/tags/v$version^{commit}" 2>/dev/null)" != "$head" ]; then
    version="$version+${head:0:7}"
  fi
  echo "dotagents $version"
  exit 0
fi
if [ "${1:-}" = --update ]; then
  shift
  exec "$REPO/scripts/update.sh" "$@"
fi

# One tool word at most: a second would silently win over the first.
target="" words=()
for w in "$@"; do
  case "$w" in
    all | shared | claude | codex | cursor | pi | opencode) [ -z "$target" ] || usage; target="$w" ;;
    *) words+=("$w") ;;
  esac
done
target="${target:-all}"

# On a terminal, the plain output below is drawn as a live view (scripts/ui.sh); DOTAGENTS_PLAIN=1 keeps it plain.
if [ -t 1 ] && [ -z "${DOTAGENTS_PLAIN:-}" ] && [ "${TERM:-dumb}" != dumb ]; then
  DOTAGENTS_PLAIN=1 "$BASH" "${BASH_SOURCE[0]}" "$@" 2>&1 | "$REPO/scripts/ui.sh" install "$@"
  exit "${PIPESTATUS[0]}"
fi
BACKUP="$HOME/.dotagents-backup/$(date +%Y%m%d-%H%M%S)"
SHARED_SKILLS="$HOME/.agents/skills"
# Git Bash on Windows copies on `ln -s` unless told otherwise; real links need Developer Mode or admin.
export MSYS="${MSYS:+$MSYS }winsymlinks:nativestrict"

link() {
  local src="$1" dest="$2"
  mkdir -p "$(dirname "$dest")"
  if [ -L "$dest" ]; then
    rm "$dest"
  elif [ -e "$dest" ]; then
    mkdir -p "$BACKUP"
    mv "$dest" "$BACKUP/$(echo "${dest#"$HOME"/}" | tr '/' '_')"
    echo "  backed up $dest"
  fi
  ln -s "$src" "$dest"
  echo "  $dest -> $src"
}

# A failed merge or plugin install is reported at the end, so it does not stop the other tools.
failed=0

# With no group or part named, every group but personal: the maintainer's own instructions, guardrails and plugins are
# one person's choices, installed only when `personal` is named.
if [ ${#words[@]} -eq 0 ]; then
  while IFS=$'\t' read -r g _; do
    [ "$g" = personal ] || words+=("$g")
  done < <(PARTS_REPO="$REPO" "$REPO/scripts/parts.sh" groups)
fi

# The parts to install, one per line: the selection, core and their required needs (scripts/parts.sh closure).
selected=""
if [ ${#words[@]} -gt 0 ]; then
  selected="$(PARTS_REPO="$REPO" "$REPO/scripts/parts.sh" closure "${words[@]}")" || usage
fi
"$REPO/scripts/selection.sh" add "$target" ${words[@]+"${words[@]}"}

# True when part $1 is to be installed.
has() {
  [ -n "$selected" ] || return 0
  case $'\n'"$selected"$'\n' in *$'\n'"$1"$'\n'*) return 0 ;; esac
  return 1
}

# Merges every *.json snippet in folder $1 into JSON file $2; with --each, only the snippets of selected parts
# (adapters/<tool>/hooks/<hook>.json).
merge() {
  local f each=""
  if [ "$1" = --each ]; then each=1; shift; fi
  for f in "$1"/*.json; do
    [ -e "$f" ] || continue
    [ -z "$each" ] || { f="${f##*/}"; has "${f%.json}"; } || continue
    "$REPO/scripts/merge-json.sh" "$1/${f##*/}" "$2" "$BACKUP" || failed=1
  done
}

# Links each file $2... into folder $1 when the part its name stands for is selected. The caller expands the glob,
# so a checkout path with a space stays one word.
link_each() {
  local dir="$1" f n
  shift
  for f in "$@"; do
    [ -e "$f" ] || continue
    n="${f##*/}"
    if has "${n%.*}"; then link "$f" "$dir/$n"; fi
  done
}

# Installs mcp/servers.json into tool $1's config.
mcp() { "$REPO/scripts/mcp-servers.sh" "$1" "$REPO/mcp/servers.json" "$BACKUP" || failed=1; }

# `remote-agent setup` draws its prompts with gum when it can find it, and asks plain questions without it.
# scripts/remote-gum.sh installs it: with brew, else on Linux and macOS the pinned release into ~/.agents/bin. Skipped
# with DOTAGENTS_SKIP_PLUGINS, like the other installs outside the links. Never a failure: setup works without it.
get_gum() {
  if [ -n "${DOTAGENTS_SKIP_PLUGINS:-}" ]; then echo "  gum: skipped (DOTAGENTS_SKIP_PLUGINS)"; return; fi
  "$REPO/scripts/remote-gum.sh" install || true
}

skills() { find "$REPO/skills" -mindepth 1 -maxdepth 1 -type d -exec basename {} \; ; }

# Tool-neutral skills live in ~/.agents/skills, which several agents read directly.
# Hook scripts go to ~/.agents/hooks, the one path every adapter's hook config calls: a real folder of one link per
# file (lib.sh and secret-patterns.txt always, each selected hook), so the links show which hooks are installed.
# Commands skills run from any project go to ~/.agents/bin (remote-agent: subagents on a cluster, Docker or an SSH host, remote/README.md; settings: reads and writes Settings; capped: runs a command under a memory and time cap).
install_shared() {
  echo "shared"
  [ -z "$selected" ] || echo "  parts: $(paste -sd ' ' - <<<"$selected")"
  for s in $(skills); do if has "$s"; then link "$REPO/skills/$s" "$SHARED_SKILLS/$s"; fi; done
  # A skill's link out of skills/ (../../remote/README.md) resolves through the repo when a tool follows the skill's
  # link, but a tool that resolves it textually from ~/.agents/skills/<skill>/ (OpenCode) looks in ~/.agents/: each
  # such file is linked there too.
  local p
  for s in $(skills); do
    has "$s" || continue
    while IFS= read -r p; do link "$REPO/$p" "$HOME/.agents/$p"; done < <(PARTS_REPO="$REPO" "$REPO/scripts/parts.sh" links "$s")
  done
  # An older install linked the whole folder: linking into that link would write into the repo, so it goes first.
  # Every hook was reachable through it and the tools' configs may call any of them, so each is linked back, selected
  # or not. A link to anywhere else is not ours: it is backed up as a real file would be.
  local old=""
  if [ -L "$HOME/.agents/hooks" ]; then
    case "$(readlink "$HOME/.agents/hooks")" in
      "$REPO" | "$REPO"/*) rm "$HOME/.agents/hooks"; old=1 ;;
      *)
        mkdir -p "$BACKUP"
        mv "$HOME/.agents/hooks" "$BACKUP/.agents_hooks"
        echo "  backed up $HOME/.agents/hooks"
        ;;
    esac
  fi
  # The hooks library is core: lib.sh and secret-patterns.txt come with every selection.
  link "$REPO/scripts/hooks/lib.sh" "$HOME/.agents/hooks/lib.sh"
  link "$REPO/scripts/hooks/secret-patterns.txt" "$HOME/.agents/hooks/secret-patterns.txt"
  for f in "$REPO"/scripts/hooks/*.sh; do
    [ "${f##*/}" != lib.sh ] || continue
    if [ -n "$old" ]; then link "$f" "$HOME/.agents/hooks/${f##*/}"; else link_each "$HOME/.agents/hooks" "$f"; fi
  done
  # The tools' configs call hooks merged by any earlier install, maybe from another checkout or through a folder link
  # backed up above. A called hook left unlinked exits 127, which blocks nothing: each one this checkout has is linked
  # to it, selected or not, and each it lacks is named.
  local c n
  for c in "$HOME/.claude/settings.json" "$HOME/.codex/hooks.json" "$HOME/.cursor/hooks.json"; do
    [ -f "$c" ] || continue
    { grep -o '\.agents/hooks/[A-Za-z0-9_.-]*\.sh' "$c" || true; } | while read -r n; do echo "${n##*/} $c"; done
  done | sort -u -k1,1 | while read -r n c; do
    f="$REPO/scripts/hooks/$n"
    if [ ! -f "$f" ]; then
      echo "  hook $n: called by $c, not in this checkout, skipped"
    elif [ "$(readlink "$HOME/.agents/hooks/$n" 2>/dev/null)" != "$f" ]; then
      link "$f" "$HOME/.agents/hooks/$n"
    fi
  done
  if has remote; then
    link "$REPO/scripts/remote-agent.sh" "$HOME/.agents/bin/remote-agent"
    get_gum
  fi
  link "$REPO/scripts/settings.sh" "$HOME/.agents/bin/settings"
  link "$REPO/scripts/capped" "$HOME/.agents/bin/capped"
}

install_claude() {
  echo "claude"
  for s in $(skills); do if has "$s"; then link "$SHARED_SKILLS/$s" "$HOME/.claude/skills/$s"; fi; done
  # A mod (a plugin folder with a hooks module) in ~/.claude/skills is loaded as a plugin and watched: a saved file reloads it.
  for m in "$REPO"/adapters/claude/mods/*/; do
    [ -f "$m.claude-plugin/plugin.json" ] || continue
    m="${m%/}"
    if has "${m##*/}"; then link "$m" "$HOME/.claude/skills/${m##*/}"; fi
  done
  # A link to a mod this checkout no longer has (remote-runs, replaced by agent-flow) points nowhere: removed.
  for m in "$HOME"/.claude/skills/*; do
    if [ -L "$m" ] && [ ! -e "$m" ] && [[ "$(readlink "$m")" == "$REPO"/adapters/claude/mods/* ]]; then
      rm "$m"
      echo "  removed stale $m"
    fi
  done
  if has global; then link "$REPO/global/AGENTS.md" "$HOME/.claude/CLAUDE.md"; fi
  link_each "$HOME/.claude/agents" "$REPO"/adapters/claude/agents/*.md
  # build-epic's launcher starts Claude Code without the tools and MCP servers a run never calls (docs/build-epic-launcher.md).
  if has build-epic; then link "$REPO/adapters/claude/build-epic/launch.sh" "$HOME/.agents/bin/build-epic"; fi
  merge --each "$REPO/adapters/claude/hooks" "$HOME/.claude/settings.json"
  if has global; then merge "$REPO/adapters/claude/settings" "$HOME/.claude/settings.json"; fi
  has global || has mcp || return 0
  # DOTAGENTS_SKIP_PLUGINS=1 skips plugins and MCP servers, both set through the claude CLI
  # (the tests set it, so they never install into a throwaway $HOME).
  if [ -n "${DOTAGENTS_SKIP_PLUGINS:-}" ]; then
    echo "  plugins and mcp: skipped (DOTAGENTS_SKIP_PLUGINS)"
  elif ! command -v claude >/dev/null; then
    echo "  plugins and mcp: claude not on PATH, skipped"
  else
    if has global; then "$REPO/scripts/claude-plugins.sh" "$REPO/adapters/claude/plugins.txt" || failed=1; fi
    if has mcp; then mcp claude; fi
  fi
}

install_codex() {
  [ -d "$HOME/.codex" ] || { echo "codex: ~/.codex not found, skipping"; return; }
  echo "codex"
  if has global; then
    link "$REPO/global/AGENTS.md" "$HOME/.codex/AGENTS.md"
    for r in "$REPO"/adapters/codex/rules/*.rules; do
      [ -e "$r" ] && link "$r" "$HOME/.codex/rules/$(basename "$r")"
    done
  fi
  link_each "$HOME/.codex/agents" "$REPO"/adapters/codex/agents/*.toml
  merge --each "$REPO/adapters/codex/hooks" "$HOME/.codex/hooks.json"
  if has mcp; then mcp codex; fi
  # Codex lists skills by name alone unless omit_skill_descriptions is off (on by default since 0.177), and a model
  # then rarely finds the skill a task needs; a user's own `= true` is kept.
  if [ -n "${DOTAGENTS_SKIP_PLUGINS:-}" ]; then echo "  codex skill descriptions: skipped (DOTAGENTS_SKIP_PLUGINS)"
  elif ! command -v codex >/dev/null; then echo "  codex skill descriptions: codex not on PATH, skipped"
  elif grep -Eq '^[[:space:]]*omit_skill_descriptions[[:space:]]*=[[:space:]]*true' "$HOME/.codex/config.toml" 2>/dev/null; then
    echo "  codex skill descriptions: turned off in Codex's config.toml, left off"
  elif codex features disable omit_skill_descriptions >/dev/null; then echo "  codex skill descriptions: shown"
  else echo "  codex skill descriptions: could not turn on"; failed=1; fi
  # Claude's plugins, with global: Codex reads their format (scripts/codex-plugins.sh).
  if has global; then
    if [ -n "${DOTAGENTS_SKIP_PLUGINS:-}" ]; then echo "  codex plugins: skipped (DOTAGENTS_SKIP_PLUGINS)"
    elif ! command -v codex >/dev/null; then echo "  codex plugins: codex not on PATH, skipped"
    else "$REPO/scripts/codex-plugins.sh" "$REPO/adapters/claude/plugins.txt" || failed=1; fi
  fi
  local h
  for h in "$REPO"/adapters/codex/hooks/*.json; do
    h="${h##*/}"
    if has "${h%.json}"; then echo "  codex: trust new or changed hooks with /hooks, or Codex skips them"; break; fi
  done
}

install_cursor() {
  [ -d "$HOME/.cursor" ] || { echo "cursor: ~/.cursor not found, skipping"; return; }
  echo "cursor"
  link_each "$HOME/.cursor/agents" "$REPO"/adapters/cursor/agents/*.md
  merge --each "$REPO/adapters/cursor/hooks" "$HOME/.cursor/hooks.json"
  # The agent-identity guardrail, with global: a hook script, since Cursor's deny list matches only a first word.
  if has global; then
    link "$REPO/adapters/cursor/global/agent-identity.sh" "$HOME/.cursor/hooks/agent-identity.sh"
    "$REPO/scripts/merge-json.sh" "$REPO/adapters/cursor/global/agent-identity.json" "$HOME/.cursor/hooks.json" "$BACKUP" ||
      failed=1
  fi
  if has mcp; then mcp cursor; fi
}

# The pi-subagents package Pi's subagents and remote runs need, at the version they are tested with.
PI_SUBAGENTS="npm:pi-subagents@0.90.0"

# Pi reads skills from ~/.agents/skills itself. It gets global/AGENTS.md and the agent-identity guardrail (an
# extension) with global, an extension per hook (adapters/pi/hooks/<hook>.ts), the subagent wrappers as pi-subagents
# agents, the MCP servers in ~/.pi/agent/mcp.json, and for remote-subagents the remote-runner agent that starts each
# remote run in the background, since Pi's bash tool cannot (adapters/pi/README.md). With an agent or
# remote-subagents, it runs `pi install` for pi-subagents when Pi's settings list none (DOTAGENTS_SKIP_PLUGINS, or no
# pi command, prints the command instead); a failed install fails the run. uninstall.sh leaves the package installed.
install_pi() {
  [ -d "$HOME/.pi/agent" ] || { echo "pi: ~/.pi/agent not found, skipping"; return; }
  echo "pi"
  if has global; then
    link "$REPO/global/AGENTS.md" "$HOME/.pi/agent/AGENTS.md"
    link "$REPO/adapters/pi/global/agent-identity.ts" "$HOME/.pi/agent/extensions/agent-identity.ts"
  fi
  link_each "$HOME/.pi/agent/extensions" "$REPO"/adapters/pi/hooks/*.ts
  link_each "$HOME/.pi/agent/agents" "$REPO"/adapters/pi/agents/*.md
  if has mcp; then mcp pi; fi
  local a="$REPO/adapters/pi/remote-subagents" f need=""
  if has remote-subagents; then
    link "$a/remote-runner.md" "$HOME/.pi/agent/agents/remote-runner.md"
    link "$a/remote-runner.sh" "$HOME/.agents/bin/pi-remote-runner"
    "$REPO/scripts/merge-json.sh" "$a/subagent-config.json" "$HOME/.pi/agent/extensions/subagent/config.json" "$BACKUP" ||
      failed=1
    need=1
  fi
  for f in "$REPO"/adapters/pi/agents/*.md; do f="${f##*/}"; if has "${f%.md}"; then need=1; fi; done
  [ -n "$need" ] || return 0
  jq -e 'any(.packages[]?; (if type == "object" then .source else . end) | tostring | startswith("npm:pi-subagents"))' \
    "$HOME/.pi/agent/settings.json" >/dev/null 2>&1 && return 0
  local hint="pi install $PI_SUBAGENTS"
  if [ -n "${DOTAGENTS_SKIP_PLUGINS:-}" ]; then
    echo "  pi-subagents: skipped (DOTAGENTS_SKIP_PLUGINS); subagents need it: $hint"
  elif ! command -v pi >/dev/null; then
    echo "  pi-subagents: no pi command on PATH; subagents need it: $hint"
  elif pi install "$PI_SUBAGENTS" </dev/null >/dev/null 2>&1; then
    echo "  pi-subagents: installed $PI_SUBAGENTS"
  else
    echo "  pi-subagents: '$hint' failed; run it yourself"
    failed=1
  fi
}

# OpenCode 2 reads skills from ~/.agents/skills and ~/.claude/skills itself (a skill in both is listed once). It gets
# global/AGENTS.md and the agent-identity guardrail (deny rules merged into the `permissions` of opencode.json) with
# global, a plugin per hook (adapters/opencode/hooks/<hook>.ts, or a TUI plugin folder <hook>/tui.ts), the subagent wrappers in ~/.config/opencode/agents/,
# and the MCP servers in opencode.json's mcp.servers (adapters/opencode/README.md).
install_opencode() {
  local dir="$HOME/.config/opencode"
  [ -d "$dir" ] || { echo "opencode: ~/.config/opencode not found, skipping"; return; }
  echo "opencode"
  # The MCP servers go first: a new opencode.json is then made private, as it may hold their filled secrets.
  if has mcp; then mcp opencode; fi
  if has global; then
    link "$REPO/global/AGENTS.md" "$dir/AGENTS.md"
    "$REPO/scripts/merge-json.sh" "$REPO/adapters/opencode/global/agent-identity.json" "$dir/opencode.json" "$BACKUP" ||
      failed=1
  fi
  link_each "$dir/plugins" "$REPO"/adapters/opencode/hooks/*.ts
  # A hook whose wiring is a TUI plugin (it shows a toast) is a folder, adapters/opencode/hooks/<hook>/tui.ts: the
  # folder is linked, as OpenCode finds a TUI plugin by its folder.
  local d
  for d in "$REPO"/adapters/opencode/hooks/*/; do
    [ -f "${d}tui.ts" ] || continue
    d="${d%/}"
    if has "${d##*/}"; then link "$d" "$dir/plugins/${d##*/}"; fi
  done
  link_each "$dir/agents" "$REPO"/adapters/opencode/agents/*.md
}

case "$target" in
  shared) install_shared ;;
  claude) install_shared; install_claude ;;
  codex)  install_shared; install_codex ;;
  cursor) install_shared; install_cursor ;;
  pi)     install_shared; install_pi ;;
  opencode) install_shared; install_opencode ;;
  all)    install_shared; install_claude; install_codex; install_cursor; install_pi; install_opencode ;;
esac

[ "$failed" -eq 0 ] || { echo "some config snippets, plugins or MCP servers were not installed, see above"; exit 1; }
