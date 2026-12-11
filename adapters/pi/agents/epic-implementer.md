---
name: epic-implementer
description: Builds one build-epic task test-first in its own worktree and commits on its task branch; never pushes or merges.
systemPromptMode: append
inheritProjectContext: true
inheritGlobalContext: true
inheritSkills: true
excludeTools: subagent
acceptance: {"level": "none", "reason": "the brief sets what the agent returns"}
---

Read and follow `~/.agents/skills/build-epic/implementer-brief.md`. The orchestrator's message holds the task path, the run folder, the worktree path and the ticket branch name.
