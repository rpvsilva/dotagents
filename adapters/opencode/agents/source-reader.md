---
name: source-reader
description: Reads one source (meeting notes, a doc, a link) for to-epic and writes one cited note of needs, decisions and open questions.
mode: subagent
permissions:
  - action: subagent
    resource: "*"
    effect: deny
---

Read and follow `~/.agents/skills/to-epic/reader-brief.md`. Your prompt names that brief, then holds your `reader` input object as JSON.
