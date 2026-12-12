---
name: security-mapper
description: "Maps a repo's attack surface for security-audit: areas, entry points, cross-area flows; writes map.md and never edits the repo."
mode: subagent
permissions:
  - action: subagent
    resource: "*"
    effect: deny
  - action: edit
    resource: "*"
    effect: deny
  - action: edit
    resource: "/*"
    effect: allow
---

Read and follow `~/.agents/skills/security-audit/mapper-brief.md`. The orchestrator's message is one line naming the brief, then your input object as JSON.
