---
name: pr-fixer
description: Takes one PR's failing checks from red to green and pushes; never merges. Start one per PR to fix.
systemPromptMode: append
inheritProjectContext: true
inheritGlobalContext: true
inheritSkills: true
excludeTools: subagent
acceptance: {"level": "none", "reason": "the brief sets what the agent returns"}
---

Read and follow `~/.agents/skills/fix-pr/SKILL.md`. The orchestrator's message holds the PR number(s), branch, the repo's commands, and any extra brief to follow on top.
