#!/usr/bin/env python3
"""Extract one telemetry run from a Cursor session as neutral run JSON, as adapters/claude/telemetry/extract.py does for
Claude Code: the same options, output and exit codes.

A Cursor session is an agent transcript (`~/.cursor/projects/<project>/agent-transcripts/<id>/<id>.jsonl`, what
Cursor's sessionEnd hook gives as transcript_path): one `{role, message: {content: [...]}}` line per message, in
Claude's content shapes (`text` and `tool_use` blocks), and a `{type: "turn_ended"}` line at the end of each turn.
Its lines are rewritten into the Claude log's shapes, then measured by the Claude extractor's own code. Cursor writes
much less than the other tools, so the run says less:
- no timestamps: the session ends at the transcript's last write and starts `--duration-ms` before it (the sessionEnd
  hook's duration_ms; without it the session lasts 0 s), and its lines are spread evenly between the two. So the
  run's start, end and wall-clock time are real, while per-step seconds, active seconds and human waits are estimates;
- no tokens: every turn has none, under the model `cursor:<model>` (`--model`, the hook's model, else `unknown`),
  which no price matches, so cost is unknown, and --spend says `"tokens": false`;
- no tool results: no call is marked failed;
- one assistant line is one turn;
- what the human typed is a `user` line's text, without the `<user_query>` tags Cursor wraps it in;
- tool names map to Claude's: Shell Bash, StrReplace Edit, Delete Write, and a Read of `.../skills/<name>/SKILL.md`
  is the model starting that skill (Claude's Skill tool);
- a subagent is a transcript in the session's `subagents/` folder. The parent records no call that started it, so each
  one is counted as a Task call at the end of the parent's log.
"""
import argparse
import importlib.util
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "claude_extract", Path(__file__).resolve().parents[2] / "claude" / "telemetry" / "extract.py")
claude = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(claude)

PROJECTS = Path.home() / ".cursor" / "projects"
NAMES = {"Shell": "Bash", "StrReplace": "Edit", "Delete": "Write"}
SKILL_FILE = re.compile(r"(?:^|/)skills/([^/]+)/SKILL\.md$")
QUERY = re.compile(r"^\s*<user_query>\s*(.*?)\s*</user_query>\s*$", re.S)


def blocks_of(line):
    """The content blocks of a transcript line, as dicts."""
    message = line.get("message") if isinstance(line.get("message"), dict) else {}
    content = message.get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def tool_use(block, call_id):
    """A Cursor tool_use block as a Claude one, with an id (Cursor writes none)."""
    name = block.get("name")
    given = block.get("input") if isinstance(block.get("input"), dict) else {}
    if name == "Read" and isinstance(given.get("path"), str):
        skill = SKILL_FILE.search(given["path"])
        if skill:
            return {"type": "tool_use", "id": call_id, "name": "Skill", "input": {"skill": skill.group(1)}}
    if name in ("Write", "StrReplace", "Delete", "Read"):
        given = {**given, "file_path": given.get("path")}
    return {"type": "tool_use", "id": call_id, "name": NAMES.get(name, name), "input": given}


def human_text(line):
    """What the human typed on a user line, without Cursor's <user_query> tags."""
    text = "\n".join(b.get("text", "") for b in blocks_of(line) if b.get("type") == "text" and isinstance(b.get("text"), str))
    found = QUERY.match(text)
    return found.group(1) if found else text


def convert(lines, model, prefix="cursor"):
    """Cursor transcript lines as Claude log entries without timestamps (see `stamp_all`); other lines are left out."""
    out = []
    turn = 0
    for line in lines:
        role = line.get("role")
        if role == "user":
            text = human_text(line)
            if text:
                out.append({"type": "user", "message": {"content": text}})
        elif role == "assistant":
            calls = [b for b in blocks_of(line) if b.get("type") == "tool_use"]
            content = [tool_use(b, f"{prefix}-{turn}-{i}") for i, b in enumerate(calls)]
            out.append({"type": "assistant", "requestId": f"{prefix}-{turn}",
                        "message": {"model": f"cursor:{model}", "content": content, "usage": {}}})
            turn += 1
    return out


def stamp_all(entries, start, end):
    """Gives the entries timestamps spread evenly from start to end (Cursor writes none)."""
    step = (end - start) / max(len(entries) - 1, 1)
    for i, entry in enumerate(entries):
        entry["timestamp"] = claude.stamp(start + step * i)
    return entries


def window(session, duration_ms):
    """(start, end) of the session: its transcript's last write, and duration_ms before it."""
    end = datetime.fromtimestamp(Path(session).stat().st_mtime, timezone.utc)
    return end - timedelta(milliseconds=max(duration_ms or 0, 0)), end


def load_subagents(session, model, start, end):
    """(meta, log, id) for each transcript in the session's subagents/ folder, as the Claude extractor's pool: meta's
    toolUseId names the Task call `main` adds for it."""
    found = []
    folder = Path(session).parent / "subagents"
    for path in sorted(folder.glob("*.jsonl")) if folder.is_dir() else []:
        agent_id = path.stem
        log = stamp_all(convert(claude.load(path), model, f"cursor-{agent_id}"), start, end)
        found.append(({"agentType": None, "description": None, "toolUseId": f"cursor-spawn-{agent_id}"}, log, agent_id))
    return found


def find_session(ref, cwd):
    """A transcript path from a path or session id; with no ref, the newest transcript of cwd's Cursor project."""
    if ref and Path(ref).is_file():
        return Path(ref)
    project = PROJECTS / re.sub(r"[^A-Za-z0-9]", "-", str(cwd)).strip("-") / "agent-transcripts"
    if ref:
        return next(PROJECTS.glob(f"*/agent-transcripts/{ref}/{ref}.jsonl"), project / ref / f"{ref}.jsonl")
    found = sorted(project.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime) if project.is_dir() else []
    if not found:
        sys.exit(f"No Cursor sessions found for {cwd} in {project}")
    return found[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", help="agent transcript .jsonl path or session id (default: newest here)")
    parser.add_argument("--skill", help="report only this skill's last span")
    parser.add_argument("--cwd", default=Path.cwd(), help="project directory (default: here)")
    parser.add_argument("--whole", action="store_true",
                        help="measure the whole session; earlier telemetry reports become ordinary spans")
    claude.add_live_options(parser)
    parser.add_argument("--model", default="unknown", help="the session's model (the sessionEnd hook's model)")
    parser.add_argument("--duration-ms", type=int, default=0, help="the session's length (the hook's duration_ms)")
    parser.add_argument("--cursor-version", help="the Cursor version (the hook's cursor_version)")
    args = parser.parse_args()
    args.session = find_session(args.session, Path(args.cwd).resolve())
    model = args.model or "unknown"
    start, end = window(args.session, args.duration_ms)
    pool = load_subagents(args.session, model, start, end)
    entries = convert(claude.load(args.session), model)
    if pool:
        entries.append({"type": "assistant", "requestId": "cursor-spawn", "message": {
            "model": f"cursor:{model}", "usage": {}, "content": [
                {"type": "tool_use", "id": meta["toolUseId"], "name": "Task", "input": {}} for meta, _, _ in pool]}})
    stamp_all(entries, start, end)
    version = [args.cursor_version] if args.cursor_version else []
    session_id = Path(args.session).stem
    run = (claude.live_report(args, entries, pool, session_id, tokens=False)
           or claude.measure_run(entries, pool, args, "cursor", session_id, lambda _: version))
    json.dump(run, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
