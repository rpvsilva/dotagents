---
name: source-reader
description: Reads one source (meeting notes, a doc, a link) for to-epic and writes one cited note of needs, decisions and open questions.
systemPromptMode: append
inheritProjectContext: true
inheritGlobalContext: true
inheritSkills: true
excludeTools: subagent
acceptance: {"level": "none", "reason": "the brief sets what the agent returns"}
---

Read and follow `~/.agents/skills/to-epic/reader-brief.md`. Your prompt names that brief, then holds your `reader` input object as JSON.
