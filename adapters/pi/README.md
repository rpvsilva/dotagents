# Pi adapter

`install.sh pi` links these into `~/.pi/agent/`, and skips Pi when that folder is missing. Pi reads skills from `~/.agents/skills` itself, so skills need nothing here.

- **Global instructions** (the `global` part): `global/AGENTS.md` is linked to `~/.pi/agent/AGENTS.md`. Pi loads that file in every session.
- **`global/agent-identity.ts`** (the `global` part): an extension linked into `~/.pi/agent/extensions/`. It blocks a bash call that runs `gh pr review` or `gh auth token`, like Claude's `settings/agent-identity.json` and Codex's `rules/agent-identity.rules`. Pi has no deny list, so this is an extension.
- **`hooks/<hook>.ts`**: one extension per hook, linked into `~/.pi/agent/extensions/`.
  - A guard hook's extension, on each `tool_call`, it sends the call to `~/.agents/hooks/<hook>.sh` as Claude Code's hook JSON: `.tool_input.command` for `bash`, the `path` of `read`, `edit`, `write`, `grep`, `find` and `ls` as `.tool_input.file_path`, and `.cwd`.
  - It blocks the call when the script exits 2, and gives the script's stderr as the reason.
  - `guard-merge` and `guard-secrets` are wired.
  - `allow-task-cleanup` has no Pi twin: it answers Claude Code's approval prompt, and Pi asks for none.
  - `update-check.ts` runs on `session_start` when the reason is `startup` or `new`: it runs `~/.agents/hooks/update-check.sh` and shows the `.systemMessage` it prints with `ctx.ui.notify`, as an info notice to you. No line, a failing hook or no UI shows nothing.
  - `telemetry-save.ts` runs on `session_shutdown` instead: it sends `~/.agents/hooks/telemetry-save.sh` the session file as `.transcript_path`, with `.session_id`, `.cwd` and `.tool` `pi`. A session with no file (`--no-session`) saves nothing.
- **`telemetry/extract.py`** (the `telemetry` skill): Pi's extractor, with the Claude extractor's options and output. It rewrites a Pi session into Claude's log shapes and measures it with `adapters/claude/telemetry/extract.py`'s code.
  - A typed `/skill:<name>` starts a span, and so does the model reading a `skills/<name>/SKILL.md`.
  - Pi's tools take Claude's names (`bash` Bash, `read` Read, `find` Glob, `subagent` Agent, ...), so reports and `analyse.py` read both alike.
  - Each pi-subagents child session (`<session>/<run id>/run-<n>/session.jsonl`) counts as a subagent of the `subagent` call whose result names its run.
  - Cost is priced by `skills/telemetry/pricing.json` under the model's bare id; a model with no row shows `unknown`.
- **`agents/*.md`**: one [pi-subagents](https://github.com/nicobailon/pi-subagents) agent per subagent, linked into `~/.pi/agent/agents/`.
  - Like the other tools' wrappers, each one only points at its brief in `~/.agents/skills/`.
  - It keeps Pi's base prompt, the repo's and the global instructions, and the skills list (`systemPromptMode: append`, `inheritProjectContext`, `inheritGlobalContext`, `inheritSkills`). A pi-subagents agent starts without them otherwise.
  - It drops `subagent`, and `edit` for the read-only reviewers and mappers (`excludeTools`), as the Claude wrappers' `disallowedTools` do.
  - It sets `acceptance` to `none`, since the brief says what the agent returns.
  - It sets no `model`, so a local run uses the session's model, and a remote run under the `pi` harness uses `remote.model`.
- **MCP servers** (the `mcp` part): `install.sh` writes `mcp/servers.json` into `~/.pi/agent/mcp.json`, next to the servers already there, with each `${VAR}` filled from `~/.config/dotagents/mcp.env`. Check them with `pi mcp list`.
- **`remote-subagents/`** (the `remote-subagents` skill): Pi's bash tool cannot run a command in the background, so a Pi session would run only one remote run at a time. This folder lets pi-subagents start each remote run as a background subagent instead.
  - `remote-runner.md` is linked to `~/.pi/agent/agents/remote-runner.md`. It is a pi-subagents agent (`runner.type: external-cli`, async) that runs `~/.agents/bin/pi-remote-runner` with the task on stdin, in the subagent call's cwd.
  - `remote-runner.sh` is linked to `~/.agents/bin/pi-remote-runner`. It reads `remote-agent-args: {"name": ..., "agent": ..., "attach": [...]}` from the task's first line and sends the rest to `remote-agent` as the brief. Its output is the run's `result.json`. It exits 0 when the run applied a patch or had no changes, else with `remote-agent`'s own code. Its header comment holds the full contract.
  - `subagent-config.json` is merged into `~/.pi/agent/extensions/subagent/config.json`. It sets `intercomBridge.mode` to `fork-only`, so a remote run is not told to message its supervisor, which it cannot do.

  A remote run started from Pi:

  ```
  subagent({ agent: "remote-runner", cwd: "<worktree>",
    task: "remote-agent-args: {\"name\": \"fix-login\", \"agent\": \"epic-implementer\"}\n<the brief>" })
  ```

The agents need pi-subagents. When an agent or `remote-subagents` is selected and Pi's settings list no pi-subagents, `install.sh pi` runs `pi install npm:pi-subagents@0.90.0`; a failed install fails the run. With `DOTAGENTS_SKIP_PLUGINS`, or no `pi` on `PATH`, it prints that command instead. `uninstall.sh pi` removes every link above, and the entries it merged into `mcp.json` and pi-subagents' config, leaving the rest of those files as they were. It leaves pi-subagents installed, since you may use it for agents of your own.
