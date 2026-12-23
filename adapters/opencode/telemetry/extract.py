#!/usr/bin/env python3
"""Extract one telemetry run from an OpenCode session as neutral run JSON, as adapters/claude/telemetry/extract.py does
for Claude Code: the same options (plus --db), output and exit codes.

OpenCode 2 keeps its sessions in SQLite (~/.local/share/opencode/opencode.db, under $XDG_DATA_HOME when set). Only the
session tables are read (session_v2, session_message, session_part), through a read-only connection: the same file
holds OpenCode's credentials, which this never touches. Each session's messages are rewritten into the Claude log's
shapes, then measured by the Claude extractor's own code:
- a `skill` message (a skill the user activated) is a typed command, and its skill is loaded;
- a `skill` tool call, or a `read` of `.../skills/<name>/SKILL.md`, is the model starting that skill (Claude's Skill);
- OpenCode's tools take Claude's names (shell Bash, read Read, edit Edit, write Write, grep Grep, glob Glob, subagent
  Agent, skill Skill, webfetch WebFetch, websearch WebSearch, question AskUserQuestion), with the inputs a step's label
  reads; a tool call's result is its part's own state, timed when the call completed;
- an assistant message is one turn; its tokens give input, output (reasoning included), cache read and cache write
  (as cacheWrite5m) tokens under its model's bare id, so pricing.json prices it as it does Claude's;
- a `synthetic` message (a subagent's report handed back) is neither the human nor a tool result.
A session whose parent_id is this one is a subagent of the `subagent` call whose result names it, and so on down.
"""
import argparse
import importlib.util
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "claude_extract", Path(__file__).resolve().parents[2] / "claude" / "telemetry" / "extract.py")
claude = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(claude)

TOOLS = {"shell": "Bash", "read": "Read", "edit": "Edit", "write": "Write", "grep": "Grep", "glob": "Glob",
         "subagent": "Agent", "skill": "Skill", "webfetch": "WebFetch", "websearch": "WebSearch",
         "question": "AskUserQuestion"}
SKILL_FILE = re.compile(r"(?:^|/)skills/([^/]+)/SKILL\.md$")


def default_db():
    """OpenCode's database: $XDG_DATA_HOME/opencode/opencode.db, else ~/.local/share/opencode/opencode.db."""
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "opencode" / "opencode.db"


def stamp(ms):
    """An epoch-milliseconds time as the Claude log's ISO timestamp; None when it is not a number."""
    if isinstance(ms, bool) or not isinstance(ms, (int, float)):
        return None
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def json_of(text):
    """A stored JSON object, or {} when it is not one."""
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def connect(db):
    """A read-only connection to the database; exits 1 when it cannot be opened."""
    try:
        conn = sqlite3.connect(f"{Path(db).resolve().as_uri()}?mode=ro", uri=True)
        conn.execute("select 1 from session_v2 limit 1")
    except sqlite3.Error as e:
        sys.exit(f"Cannot read OpenCode sessions in {db}: {e}")
    return conn


def sessions_under(conn, root):
    """[(id, parent_id, agent, version)] for the root session and every session below it, the root first."""
    rows = conn.execute("select id, parent_id, agent, version from session_v2 where id = ?", (root,)).fetchall()
    if not rows:
        sys.exit(f"No OpenCode session {root}")
    found, todo = list(rows), [root]
    while todo:
        parent = todo.pop()
        kids = conn.execute("select id, parent_id, agent, version from session_v2 where parent_id = ? "
                            "order by time_created", (parent,)).fetchall()
        found += kids
        todo += [k[0] for k in kids]
    return found


def messages(conn, session):
    """[(message id, type, data, [part data])] for a session, in order."""
    out = []
    rows = conn.execute("select id, type, data from session_message where session_id = ? order by seq", (session,))
    for message_id, kind, data in rows.fetchall():
        parts = conn.execute("select data from session_part where message_id = ? order by ordinal", (message_id,))
        out.append((message_id, kind, json_of(data), [json_of(p[0]) for p in parts.fetchall()]))
    return out


def tool_use(call_id, part):
    """An OpenCode tool part as a Claude tool_use block."""
    name = part.get("name")
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    given = state.get("input") if isinstance(state.get("input"), dict) else {}
    path = given.get("path")
    if name == "read" and isinstance(path, str) and SKILL_FILE.search(path):
        return {"type": "tool_use", "id": call_id, "name": "Skill", "input": {"skill": SKILL_FILE.search(path).group(1)}}
    if name == "shell":
        given = {"command": given.get("command"), "run_in_background": given.get("background") is True}
    elif name in ("read", "edit", "write"):
        given = {"file_path": path}
    elif name == "subagent":
        given = {"subagent_type": given.get("agent"), "description": given.get("description")}
    elif name == "skill":
        given = {"skill": given.get("id")}
    return {"type": "tool_use", "id": call_id, "name": TOOLS.get(name, name), "input": given}


def convert(rows):
    """One session's messages as Claude log entries (see the module docstring), and {child session id: the converted
    id of the subagent call that started it}. A tool call's id is `<message id>:<call id>`: OpenCode's call ids repeat
    across messages."""
    out, started = [], {}
    for message_id, kind, data, parts in rows:
        time = data.get("time") if isinstance(data.get("time"), dict) else {}
        when = stamp(time.get("created"))
        if when is None:
            continue
        if kind == "user":
            out.append({"type": "user", "timestamp": when, "message": {"content": str(data.get("text") or "")}})
        elif kind == "skill" and isinstance(data.get("skill"), str):
            out.append({"type": "user", "timestamp": when,
                        "message": {"content": f"<command-name>/{data['skill']}</command-name>"}})
            out.append({"type": "user", "timestamp": when, "message": {"content": [
                {"type": "text", "text": f"{claude.LOADED} {data['skill']}"}]}})
        elif kind == "synthetic":
            out.append({"type": "user", "timestamp": when, "message": {"content": [
                {"type": "text", "text": str(data.get("text") or "")}]}})
        elif kind == "assistant":
            tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
            cache = tokens.get("cache") if isinstance(tokens.get("cache"), dict) else {}
            model = data.get("model") if isinstance(data.get("model"), dict) else {}
            calls, results = [], []
            for part in parts:
                if part.get("type") != "tool" or not part.get("id"):
                    continue
                call_id = f"{message_id}:{part['id']}"
                calls.append(tool_use(call_id, part))
                state = part.get("state") if isinstance(part.get("state"), dict) else {}
                meta = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
                if part.get("name") == "subagent" and isinstance(meta.get("sessionID"), str):
                    started[meta["sessionID"]] = call_id
                part_time = part.get("time") if isinstance(part.get("time"), dict) else {}
                done = stamp(part_time.get("completed"))
                if done and state.get("status") in ("completed", "error"):
                    results.append({"type": "user", "timestamp": done, "message": {"content": [
                        {"type": "tool_result", "tool_use_id": call_id, "is_error": state.get("status") == "error"}]}})
            out.append({"type": "assistant", "timestamp": when, "requestId": message_id, "message": {
                "model": str(model.get("id")), "content": calls, "usage": {
                    "input_tokens": tokens.get("input", 0) or 0,
                    "output_tokens": (tokens.get("output", 0) or 0) + (tokens.get("reasoning", 0) or 0),
                    "cache_read_input_tokens": cache.get("read", 0) or 0,
                    "cache_creation": {"ephemeral_5m_input_tokens": cache.get("write", 0) or 0}}}})
            out += sorted(results, key=lambda e: e["timestamp"])
    return out, started


def load_run(conn, root):
    """(the root session's entries, the subagent pool as the Claude extractor takes it, the OpenCode versions):
    each session below the root is (meta, log, id), meta holding agentType, description (the subagent call's) and
    toolUseId, the call that started it."""
    sessions = sessions_under(conn, root)
    converted = {sid: convert(messages(conn, sid)) for sid, _, _, _ in sessions}
    calls = {}
    for sid, _, _, _ in sessions:
        for entry in converted[sid][0]:
            for block in claude.blocks(entry):
                if block.get("type") == "tool_use" and block.get("name") == "Agent":
                    calls[block["id"]] = block.get("input", {})
    pool = []
    for sid, parent, agent, _ in sessions[1:]:
        call = converted.get(parent, ([], {}))[1].get(sid)
        description = calls.get(call, {}).get("description")
        pool.append(({"agentType": agent, "description": description, "toolUseId": call}, converted[sid][0], sid))
    versions = list(dict.fromkeys(v for _, _, _, v in sessions if isinstance(v, str)))
    return converted[root][0], pool, versions


def find_session(conn, ref, cwd):
    """The root session's id: ref, else the session OpenCode is running (OPENCODE_SESSION_ID, or its root when that is
    a subagent's), else the newest top-level session started in cwd."""
    ref = ref or os.environ.get("OPENCODE_SESSION_ID")
    if ref:
        seen = set()
        while ref not in seen:
            seen.add(ref)
            row = conn.execute("select parent_id from session_v2 where id = ?", (ref,)).fetchone()
            if not row or not row[0]:
                break
            ref = row[0]
        return ref
    row = conn.execute("select id from session_v2 where parent_id is null and directory = ? "
                       "order by time_updated desc limit 1", (str(cwd),)).fetchone()
    if not row:
        sys.exit(f"No OpenCode sessions found in {cwd}")
    return row[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", help="session ID (default: current session)")
    parser.add_argument("--db", default=None, help="OpenCode's database (default: ~/.local/share/opencode/opencode.db)")
    parser.add_argument("--skill", help="report only this skill's last span")
    parser.add_argument("--cwd", default=Path.cwd(), help="project directory (default: here)")
    parser.add_argument("--whole", action="store_true",
                        help="measure the whole session; earlier telemetry reports become ordinary spans")
    claude.add_live_options(parser)
    args = parser.parse_args()
    conn = connect(args.db or default_db())
    root = find_session(conn, args.session, Path(args.cwd).resolve())
    entries, pool, versions = load_run(conn, root)
    run = (claude.live_report(args, entries, pool, root)
           or claude.measure_run(entries, pool, args, "opencode", root, lambda _: versions))
    json.dump(run, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
