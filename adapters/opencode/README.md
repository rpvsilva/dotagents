# OpenCode adapter

`install.sh opencode` links and merges these into `~/.config/opencode/`, and skips OpenCode when that folder is missing. It targets OpenCode 2 (checked on 2.5.1).

- **Skills** need nothing here. OpenCode reads `~/.agents/skills` and `~/.claude/skills` itself. A skill in both (Claude's link points at the shared one) is listed once.
- **Global instructions** (the `global` part): `global/AGENTS.md` is linked to `~/.config/opencode/AGENTS.md`. OpenCode loads that file in every session, and reads `~/.claude/CLAUDE.md` only when it is missing.
- **`global/agent-identity.json`** (the `global` part): deny rules merged into the `permissions` list of `~/.config/opencode/opencode.json`. Like Claude's `settings/agent-identity.json`, they deny a shell command starting with `gh pr review` or `gh auth token`. Two more rules catch the same commands after `VAR=value` words, which OpenCode keeps in the command it matches. OpenCode splits a compound command (`a && b`, `(b)`) and checks each part. Global rules apply to every agent.
- **`hooks/<hook>.ts`**: one plugin per hook, linked into `~/.config/opencode/plugins/`.
  - Each one is a V2 plugin (`export default { id, setup }`). Its `setup` hooks `execute.before`, which runs before every tool call.
  - It sends the call to `~/.agents/hooks/<hook>.sh` as Claude Code's hook JSON: `.tool_input.command` for `shell`, and the `path` of `read`, `edit`, `write`, `grep` and `glob` as `.tool_input.file_path`. `.cwd` is the call's `workdir`, else the session's folder.
  - When the script exits 2, the plugin throws, which rejects the call with the script's stderr as the reason. Any other exit, or a script that cannot run, lets the call through.
  - `guard-merge`, `guard-secrets` and `telemetry-save` are wired. `allow-task-cleanup` has no OpenCode twin: it answers Claude Code's approval prompt, and OpenCode's default agents allow every call.
  - MCP tools run through Code Mode's `execute` tool and are not checked, as on Pi.
  - `update-check/tui.ts` is a folder: a TUI plugin, the one kind that can show you a toast. `install.sh` links the folder as `~/.config/opencode/plugins/update-check/`, where OpenCode finds it by its `tui.ts`. Its `setup` runs when the terminal UI starts: it runs `~/.agents/hooks/update-check.sh` and shows the `.systemMessage` it prints with `ui.toast.show`, as an info toast to you. No line, a failing hook or no toast API shows nothing. Proven on OpenCode 2.5.1.
  - `telemetry-save.ts` subscribes to the session events instead. Each time a top-level session's run ends (`session.execution.succeeded`, `.failed` or `.interrupted`), it sends `~/.agents/hooks/telemetry-save.sh` OpenCode's database as `.transcript_path`, with `.session_id`, `.cwd` (the session's folder) and `.tool` `opencode`. A session that runs again is saved again, over its file. A subagent's session is skipped: its root's save measures it.
- **`telemetry/extract.py`** (the `telemetry` skill): OpenCode's extractor, with the Claude extractor's options and output, plus `--db`. It reads a session from OpenCode's SQLite database (`~/.local/share/opencode/opencode.db`, under `$XDG_DATA_HOME` when set), rewrites it into Claude's log shapes, and measures it with `adapters/claude/telemetry/extract.py`'s code.
  - It reads only the session tables (`session_v2`, `session_message`, `session_part`), through a read-only connection. The same file holds OpenCode's credentials.
  - With no `--session`, it measures the running session (`OPENCODE_SESSION_ID`, which OpenCode sets in its shell; from a subagent, its root's), else the newest top-level session in `--cwd`.
  - A `skill` message (a skill you activated) starts a span, and so does the model's `skill` call or its `read` of a `skills/<name>/SKILL.md`.
  - OpenCode's tools take Claude's names (`shell` Bash, `read` Read, `glob` Glob, `subagent` Agent, `skill` Skill, ...), so reports and `analyse.py` read both alike.
  - Each session whose `parent_id` is the run's, or one of its subagents', counts as a subagent of the `subagent` call whose result names it.
  - Each assistant message is a turn. Its tokens are priced by `skills/telemetry/pricing.json` under the model's bare id, with reasoning tokens counted as output; a model with no row shows `unknown`.
- **`agents/*.md`**: one OpenCode agent per subagent (`mode: subagent`), linked into `~/.config/opencode/agents/`.
  - Like the other tools' wrappers, each one only points at its brief in `~/.agents/skills/`.
  - The body becomes the agent's system prompt and replaces OpenCode's base prompt, as a Claude Code subagent's does. The global and project instructions and the skills list are still added.
  - Every wrapper denies the `subagent` action, so no subagent starts another.
  - The read-only reviewers and mappers (`pr-reviewer`, `security-mapper`, `security-reviewer`) deny `edit` inside the project and allow it outside (`/*`), as the Claude wrappers' `disallowedTools: Edit` does. OpenCode's `edit` action covers `edit`, `write` and `patch`, and names a file inside the project by a relative path. So they can still write their output file outside the worktree, but change nothing in it.
  - Each wrapper sets no `model`, so a local run uses the session's model, and a remote run under the `opencode` harness uses `remote.model`.
  - Check them with `opencode debug agents`.
- **MCP servers** (the `mcp` part): `install.sh` writes `mcp/servers.json` into `mcp.servers` of `~/.config/opencode/opencode.json`, next to the servers already there, with each `${VAR}` filled from `~/.config/dotagents/mcp.env`.
  - A stdio server becomes `{"type": "local", "command": [command, ...args], "environment": env}`, and an HTTP one `{"type": "remote", "url", "headers"}`.
  - A new `opencode.json` is made private, since it may hold those filled values.
  - OpenCode 2.5.1's `opencode mcp list` shows no servers under `--standalone`; check the config with `opencode debug config` instead.

**Remote runs** (the `remote-subagents` skill) need nothing here: OpenCode's `shell` tool takes `background: true`, so a session starts `remote-agent` in the background as the skill says, several at once, keeps working, and reads the run's output from the file OpenCode keeps for it. The outcome comes from `remote-agent result`, as from any tool.

OpenCode also reads an `opencode.jsonc` of yours beside `opencode.json`, so `install.sh` never touches it.

`uninstall.sh opencode` removes every link above. From `opencode.json` it removes only the rules and servers it merged, and leaves the rest as it was.

Evals run on OpenCode through `evals/_runner/adapters/opencode.py` ([docs/evals.md](../../docs/evals.md#opencode)).
