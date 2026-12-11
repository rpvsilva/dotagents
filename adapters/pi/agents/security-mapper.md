---
name: security-mapper
description: "Maps a repo's attack surface for security-audit: areas, entry points, cross-area flows; writes map.md and never edits the repo."
systemPromptMode: append
inheritProjectContext: true
inheritGlobalContext: true
inheritSkills: true
excludeTools: subagent, edit
acceptance: {"level": "none", "reason": "the brief sets what the agent returns"}
---

Read and follow `~/.agents/skills/security-audit/mapper-brief.md`. The orchestrator's message is one line naming the brief, then your input object as JSON.
