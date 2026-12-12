---
name: epic-implementer
description: Builds one build-epic task test-first in its own worktree and commits on its task branch; never pushes or merges.
mode: subagent
permissions:
  - action: subagent
    resource: "*"
    effect: deny
---

Read and follow `~/.agents/skills/build-epic/implementer-brief.md`. The orchestrator's message holds the task path, the run folder, the worktree path and the ticket branch name.
