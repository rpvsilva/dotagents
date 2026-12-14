# Cursor adapter

- `agents/*.md`: subagent definitions, linked into `~/.cursor/agents/` by `install.sh` (skipped when `~/.cursor` is missing). Each one only points at a brief in `~/.agents/skills/`. Cursor also reads `~/.claude/agents/`, but files in `~/.cursor/agents/` win, so the Cursor copy can use Cursor-only frontmatter (`model: inherit`, `readonly`).
- `hooks/*.json`: hook config snippets. Each one calls a script in `~/.agents/hooks/` and prints `{"permission":"allow"}` when it passes, since Cursor blocks on missing JSON. `install.sh` merges them into `~/.cursor/hooks.json` (not linked, because other tools write to it).
- `global/agent-identity.{sh,json}`: the twin of Claude's `agent-identity.json`, installed with the `global` part. Cursor's deny list matches only a command's first word, so it cannot deny `gh pr review` without denying all of `gh`; this is a `beforeShellExecution` hook instead, which denies `gh pr review` and `gh auth token` in any command of the line. `install.sh` links the script to `~/.cursor/hooks/agent-identity.sh` and merges the snippet into `~/.cursor/hooks.json`.
- `guard-secrets` also runs on `preToolUse` for `Write`, `StrReplace` and `Grep`, whose input names the file as `tool_input.path` (as Cursor's transcripts record it).
- MCP servers: `install.sh` writes `mcp/servers.json` into `~/.cursor/mcp.json`, next to the servers already there.
- Skills: Cursor reads `~/.agents/skills` itself (as well as `~/.cursor/skills` and `~/.claude/skills`), which `install.sh` fills; nothing more to link.
- No global instructions: Cursor keeps user rules in its settings (**Customize → Rules**), not in a file, so `global/AGENTS.md` has nowhere to go. Paste it there by hand if you want it.
- Cursor is now Grok Build. This adapter covers the Agents Window (the former IDE) and the legacy `cursor-agent` CLI, which read `~/.cursor/`. The new `grok` CLI reads `~/.grok/` and is not wired yet.
