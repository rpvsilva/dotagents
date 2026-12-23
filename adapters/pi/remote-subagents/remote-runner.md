---
name: remote-runner
description: "Runs one remote-agent task on the remote backend, in the background; its output is the run's result.json. The task's first line is remote-agent-args: {\"name\": ..., \"agent\": ..., \"attach\": [...], \"for_run\": ...}, the rest is the brief; cwd is the worktree."
runner:
  type: external-cli
  command: sh
  args: ["-c", "exec \"$HOME/.agents/bin/pi-remote-runner\""]
  promptDelivery: stdin
async: true
acceptanceRole: read-only
systemPromptMode: replace
inheritProjectContext: false
inheritGlobalContext: false
inheritSkills: false
---
