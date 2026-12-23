#!/usr/bin/env python3
"""Extract one telemetry run from a Pi session as neutral run JSON, as adapters/claude/telemetry/extract.py does for
Claude Code: the same options, output and exit codes.

Pi's session entries are rewritten into the Claude log's shapes, then measured by the Claude extractor's own code:
- a typed `/skill:<name>` (a user message starting `<skill name=...>`) is a typed command, and its skill is loaded;
- a `read` of `.../skills/<name>/SKILL.md` is the model starting that skill (Claude's Skill tool);
- Pi's tools take Claude's names (bash Bash, read Read, edit Edit, write Write, grep Grep, find Glob, subagent Agent),
  with the inputs a step's label reads;
- an assistant message is one turn; its usage gives input, output, cacheRead and cacheWrite (as cacheWrite5m) tokens
  under its model's bare id, so pricing.json prices Pi's Anthropic models as it does Claude's.
A pi-subagents child session (`<session>/<run id>/run-<n>/session.jsonl`) is a subagent of the subagent call whose
result names its run id, of the agent that result names for run n.
"""
import argparse
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "claude_extract", Path(__file__).resolve().parents[2] / "claude" / "telemetry" / "extract.py")
claude = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(claude)

SESSIONS = Path.home() / ".pi" / "agent" / "sessions"
TOOLS = {"bash": "Bash", "read": "Read", "edit": "Edit", "write": "Write", "grep": "Grep", "find": "Glob",
         "subagent": "Agent"}
TYPED_SKILL = re.compile(r'^<skill name="([^"]+)" location="([^"]+)"')
SKILL_FILE = re.compile(r"(?:^|/)skills/([^/]+)/SKILL\.md$")


def text_of(content):
    """A message's text: the string itself, or its text blocks joined."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def tool_use(block):
    """A Pi tool call as a Claude tool_use block."""
    name = block.get("name")
    given = block.get("arguments") if isinstance(block.get("arguments"), dict) else {}
    path = given.get("path")
    if name == "read" and isinstance(path, str) and SKILL_FILE.search(path):
        return {"type": "tool_use", "id": block.get("id"), "name": "Skill",
                "input": {"skill": SKILL_FILE.search(path).group(1)}}
    if name in ("read", "edit", "write"):
        given = {"file_path": path}
    elif name == "subagent":
        given = {"subagent_type": given.get("agent")}
    return {"type": "tool_use", "id": block.get("id"), "name": TOOLS.get(name, name), "input": given}


def convert(pi_entries):
    """Pi session entries as Claude log entries (see the module docstring); other entries are left out."""
    out = []
    for index, entry in enumerate(pi_entries):
        message = entry.get("message")
        stamp = entry.get("timestamp")
        if entry.get("type") != "message" or not isinstance(message, dict) or not isinstance(stamp, str):
            continue
        role = message.get("role")
        if role == "user":
            text = text_of(message.get("content"))
            typed = TYPED_SKILL.match(text)
            if typed:
                out.append({"type": "user", "timestamp": stamp,
                            "message": {"content": f"<command-name>/{typed.group(1)}</command-name>"}})
                out.append({"type": "user", "timestamp": stamp, "message": {"content": [
                    {"type": "text", "text": f"{claude.LOADED} {Path(typed.group(2)).parent}"}]}})
            else:
                out.append({"type": "user", "timestamp": stamp, "message": {"content": text}})
        elif role == "assistant":
            usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
            content = message.get("content") if isinstance(message.get("content"), list) else []
            blocks = [tool_use(b) for b in content if isinstance(b, dict) and b.get("type") == "toolCall"]
            out.append({"type": "assistant", "timestamp": stamp,
                        # Each Pi assistant message is one whole turn, so its place in the file names it.
                        "requestId": f"pi-{index}",
                        "message": {"model": str(message.get("model")), "content": blocks, "usage": {
                            "input_tokens": usage.get("input", 0), "output_tokens": usage.get("output", 0),
                            "cache_read_input_tokens": usage.get("cacheRead", 0),
                            "cache_creation": {"ephemeral_5m_input_tokens": usage.get("cacheWrite", 0)}}}})
        elif role == "toolResult":
            out.append({"type": "user", "timestamp": stamp, "message": {"content": [
                {"type": "tool_result", "tool_use_id": message.get("toolCallId"),
                 "is_error": message.get("isError") is True}]}})
    return out


def started_by(pi_logs, run_id):
    """(the subagent call's id, {run index: (agent, session name)}) for the call whose result names run_id;
    (None, {}) when none does."""
    for log in pi_logs:
        calls = {}
        for entry in log:
            message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
            if message.get("role") == "assistant":
                for b in message.get("content") or []:
                    if isinstance(b, dict) and b.get("type") == "toolCall" and b.get("name") == "subagent":
                        calls[b.get("id")] = b.get("arguments") if isinstance(b.get("arguments"), dict) else {}
            elif message.get("role") == "toolResult" and message.get("toolCallId") in calls:
                if run_id not in json.dumps(message):
                    continue
                details = message.get("details") if isinstance(message.get("details"), dict) else {}
                results = details.get("results") if isinstance(details.get("results"), list) else []
                agents = {i: (r.get("agent"), r.get("sessionName")) for i, r in enumerate(results) if isinstance(r, dict)}
                return message["toolCallId"], agents or {0: (calls[message["toolCallId"]].get("agent"), None)}
    return None, {}


def load_subagents(session, entries):
    """(meta, log, id) for every pi-subagents child session under the session's folder, as the Claude extractor's
    pool: meta holds agentType, description (pi-subagents' session name for it) and toolUseId, the subagent call
    that started it; id is `<run id>-<n>`."""
    folder = Path(session).with_suffix("")
    children = sorted(folder.glob("*/run-*/session.jsonl")) if folder.is_dir() else []
    raw = {child: claude.load(child) for child in children}
    found = []
    for child in children:
        run_id, run = child.parent.parent.name, child.parent.name
        index = int(run[4:]) if run[4:].isdigit() else 0
        call, agents = started_by([entries] + list(raw.values()), run_id)
        agent, name = agents.get(index, (None, None))
        meta = {"agentType": agent, "description": name, "toolUseId": call}
        found.append((meta, convert(raw[child]), f"{run_id}-{index}"))
    return found


def find_session(ref, cwd):
    """A session path from a path or ID; with no ref, the session Pi is running (PI_SESSION_FILE), else the newest
    in cwd's folder."""
    if ref and Path(ref).is_file():
        return Path(ref)
    if ref:
        return next(SESSIONS.glob(f"*/*_{ref}.jsonl"), SESSIONS / f"{ref}.jsonl")
    if os.environ.get("PI_SESSION_FILE") and Path(os.environ["PI_SESSION_FILE"]).is_file():
        return Path(os.environ["PI_SESSION_FILE"])
    project = SESSIONS / ("--" + re.sub(r"[/\\:]", "-", str(cwd).lstrip("/\\")) + "--")
    sessions = sorted(project.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)
    if not sessions:
        sys.exit(f"No Pi sessions found in {project}")
    return sessions[-1]


def session_id(session, entries):
    """The session header's id, else the file name's part after the timestamp."""
    header = next((e for e in entries if e.get("type") == "session"), {})
    return header.get("id") if isinstance(header.get("id"), str) else Path(session).stem.split("_")[-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", help="session .jsonl path or ID (default: current session)")
    parser.add_argument("--skill", help="report only this skill's last span")
    parser.add_argument("--cwd", default=Path.cwd(), help="project directory (default: here)")
    parser.add_argument("--whole", action="store_true",
                        help="measure the whole session; earlier telemetry reports become ordinary spans")
    claude.add_live_options(parser)
    args = parser.parse_args()
    args.session = find_session(args.session, Path(args.cwd).resolve())
    pi_entries = claude.load(args.session)
    entries, pool = convert(pi_entries), load_subagents(args.session, pi_entries)
    found_id = session_id(args.session, pi_entries)
    run = (claude.live_report(args, entries, pool, found_id)
           or claude.measure_run(entries, pool, args, "pi", found_id, lambda _: []))
    json.dump(run, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
