# Pi adapter

Pi reads skills from `~/.agents/skills` itself. This adapter holds only what `remote-subagents` needs on Pi. Its other pieces (global instructions, subagent wrappers, hooks) are not wired yet.

Pi's bash tool cannot run a command in the background, so a Pi session could run only one remote run at a time. [pi-subagents](https://github.com/nicobailon/pi-subagents), an npm package for Pi, can start a subagent that is an external command instead of a model. Install it with `pi install npm:pi-subagents@0.90.0`. `install.sh pi` prints that line when it is missing.

When `remote-subagents` is installed, `install.sh pi` (skipped when `~/.pi/agent` is missing) sets up:

- `remote-subagents/remote-runner.md`, linked to `~/.pi/agent/agents/remote-runner.md`: a pi-subagents profile (`runner.type: external-cli`, async). It runs `~/.agents/bin/pi-remote-runner` with the task on stdin, in the subagent call's cwd.
- `remote-subagents/remote-runner.sh`, linked to `~/.agents/bin/pi-remote-runner`. It reads `remote-agent-args: {"name": ..., "agent": ..., "attach": [...]}` from the task's first line and sends the rest to `remote-agent` as the brief. Its output is the run's `result.json`. It exits 0 when the run applied a patch or had no changes, else with `remote-agent`'s own code. The header comment holds the full contract.
- `remote-subagents/subagent-config.json`, merged into `~/.pi/agent/extensions/subagent/config.json`. It sets `intercomBridge.mode` to `fork-only`, so pi-subagents does not tell a remote run to message its supervisor, which it cannot do.

A remote run started this way from Pi:

```
subagent({ agent: "remote-runner", cwd: "<worktree>",
  task: "remote-agent-args: {\"name\": \"fix-login\", \"agent\": \"implementer\"}\n<the brief>" })
```

`uninstall.sh pi` removes both links and the `intercomBridge` setting, and leaves the rest of the config as it is.
