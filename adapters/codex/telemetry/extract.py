#!/usr/bin/env python3
"""Extract one telemetry run from a Codex session as neutral run JSON, as adapters/claude/telemetry/extract.py does for
Claude Code: the same options, output and exit codes.

A Codex session is a rollout file (`$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<time>-<thread id>.jsonl`, what Codex's
SessionEnd hook gives as transcript_path): one `{timestamp, type, payload}` line per item. Its lines are rewritten into
the Claude log's shapes, then measured by the Claude extractor's own code:
- what the human typed is an `event_msg` `user_message` (legacy history) or an `item_completed` whose item is a
  `UserMessage` (paginated history, which writes no user_message); with neither, a `response_item` user message that is
  not injected context (text starting `<` or `# AGENTS.md`);
- for --spend and --now only, a user message starting `<skill>` then `<name>` (the instructions Codex injects for a
  skill the user named) is a typed command;
- a tool call is a `response_item` `function_call`, `custom_tool_call` or `local_shell_call`, with Claude's names:
  exec_command, shell and local_shell_call Bash, apply_patch Edit (on the first file its patch names), spawn_agent
  Agent; a shell command naming `.../skills/<name>/SKILL.md` is the model starting that skill (Claude's Skill tool);
  a code-mode script (the custom tool `exec`, Codex 0.177 and later) is one call per `tools.<name>(...)` it makes,
  its input read from the script's string arguments; an `*_output` is the result, an error only when it starts
  `Script failed` or `Script error` (Codex's outputs carry no error flag);
- one model response is one turn: the tool calls since the previous response, closed by its `token_usage_record`
  (input_tokens less cached_input_tokens as input, cached_input_tokens as cacheRead, cache_write_input_tokens as
  cacheWrite5m, output_tokens, which holds the reasoning tokens, as output), under the record's model, else the last
  `turn_context` model. A file with no token_usage_record (older Codex) closes a response at each `token_count` whose
  last_token_usage differs from the one before.
A subagent is a rollout in the same sessions folder whose session_meta names this thread as its parent; it belongs to
the spawn_agent call whose output names its thread id. Model names keep Codex's own (gpt-...), which pricing.json may
not price: then cost is unknown.
"""
import argparse
import importlib.util
import json
import os
import re
import shlex
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "claude_extract", Path(__file__).resolve().parents[2] / "claude" / "telemetry" / "extract.py")
claude = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(claude)

SESSIONS = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
SHELLS = {"exec_command", "shell", "container.exec", "local_shell"}
SKILL_FILE = re.compile(r"(?:^|[\s/'\"])(?:[^\s'\"]*/)?skills/([^/\s'\"]+)/SKILL\.md(?:$|[\s'\"])")
PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+?)\r?$", re.M)
INJECTED = ("<", "# AGENTS.md")
SCRIPT_CALL = re.compile(r"\btools\.([A-Za-z_][A-Za-z0-9_]*)\(\s*")
SCRIPT_KEY = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*:\s*")
FAILED = ("Script failed", "Script error")
TYPED_SKILL = re.compile(r"\s*<skill>\s*<name>([^<\n]+)</name>")


def payload(line):
    return line.get("payload") if isinstance(line.get("payload"), dict) else {}


def arguments(call):
    """A function_call's arguments as a dict: Codex writes them as JSON text."""
    given = call.get("arguments")
    if isinstance(given, str):
        try:
            given = json.loads(given)
        except ValueError:
            return {}
    return given if isinstance(given, dict) else {}


def command_text(command):
    """A shell command as one string: Codex gives a string or an argv list."""
    if isinstance(command, list):
        return " ".join(shlex.quote(str(w)) for w in command)
    return command if isinstance(command, str) else ""


def js_string(source, at):
    """The JavaScript string literal starting at source[at] (a quote), decoded; None when there is none."""
    quote = source[at] if at < len(source) else ""
    if quote not in "\"'`":
        return None
    out, i = [], at + 1
    while i < len(source):
        c = source[i]
        if c == quote:
            return "".join(out)
        if c == "\\" and i + 1 < len(source):
            nxt = source[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r"}.get(nxt, nxt))
            i += 2
            continue
        out.append(c)
        i += 1
    return None


def script_calls(source):
    """(tool name, input dict) for each `tools.<name>(...)` call in a Codex code-mode script (the custom tool `exec`,
    Codex 0.177 and later, which calls the real tools from JavaScript): a string first argument is the input (an
    apply_patch patch), an object's string fields are."""
    calls = []
    for found in SCRIPT_CALL.finditer(source):
        name, at = found.group(1), found.end()
        text = js_string(source, at)
        if text is not None:
            calls.append((name, {"input": text}))
            continue
        given = {}
        if source[at:at + 1] == "{":
            depth, end = 0, at
            for end in range(at, len(source)):
                depth += {"{": 1, "}": -1}.get(source[end], 0)
                if depth == 0:
                    break
            for key in SCRIPT_KEY.finditer(source, at, end):
                value = js_string(source, key.end())
                if value is not None:
                    given.setdefault(key.group(1), value)
        calls.append((name, given))
    return calls


def tool_uses(item):
    """A Codex tool call as Claude tool_use blocks (a code-mode script: one per tool it calls); [] for an item that
    is no tool call."""
    call_id = item.get("call_id") or item.get("id")
    if item.get("type") == "custom_tool_call" and item.get("name") == "exec" and isinstance(item.get("input"), str):
        calls = script_calls(item["input"]) or [("exec", {})]
        return [tool_use(name, given, call_id if len(calls) == 1 else f"{call_id}:{n}")
                for n, (name, given) in enumerate(calls)]
    block = tool_use_of(item, call_id)
    return [block] if block else []


def tool_use_of(item, call_id):
    """A plain Codex tool call item as one Claude tool_use block; None for an item that is no tool call."""
    kind = item.get("type")
    if kind == "local_shell_call":
        action = item.get("action") if isinstance(item.get("action"), dict) else {}
        return tool_use("local_shell", {"command": action.get("command")}, call_id)
    if kind == "function_call":
        return tool_use(item.get("name"), arguments(item), call_id)
    if kind == "custom_tool_call":
        return tool_use(item.get("name"), {"input": item.get("input")}, call_id)
    return None


def tool_use(name, given, call_id):
    """Codex tool $name, called with $given, as a Claude tool_use block."""
    if name in SHELLS:
        text = command_text(given.get("cmd", given.get("command")))
        skill = SKILL_FILE.search(text)
        if skill:
            return {"type": "tool_use", "id": call_id, "name": "Skill", "input": {"skill": skill.group(1)}}
        return {"type": "tool_use", "id": call_id, "name": "Bash", "input": {"command": text}}
    if name == "apply_patch":
        patch = given.get("input", given.get("patch", given.get("command")))
        found = PATCH_FILE.search(patch) if isinstance(patch, str) else None
        return {"type": "tool_use", "id": call_id, "name": "Edit", "input": {"file_path": found and found.group(1)}}
    if name == "spawn_agent":
        task = given.get("task_name") or given.get("message")
        task = task.splitlines()[0] if isinstance(task, str) and task.strip() else None
        return {"type": "tool_use", "id": call_id, "name": "Agent",
                "input": {"subagent_type": given.get("agent_type"), "description": task}}
    return {"type": "tool_use", "id": call_id, "name": name, "input": {}}


def usage_of(tokens):
    """Codex's TokenUsage as a Claude message's usage."""
    def count(key):
        value = tokens.get(key)
        return value if isinstance(value, int) else 0
    cached = count("cached_input_tokens")
    return {"input_tokens": max(count("input_tokens") - cached, 0), "output_tokens": count("output_tokens"),
            "cache_read_input_tokens": cached,
            "cache_creation": {"ephemeral_5m_input_tokens": count("cache_write_input_tokens")}}


def output_text(output):
    """A tool output's text: the string, or its text parts joined."""
    if isinstance(output, list):
        return "\n".join(p.get("text", "") for p in output if isinstance(p, dict) and isinstance(p.get("text"), str))
    return output if isinstance(output, str) else ""


def human_text(item):
    """The text of a paginated UserMessage item."""
    return "\n".join(c.get("text", "") for c in item.get("content") or []
                     if isinstance(c, dict) and isinstance(c.get("text"), str))


def convert(lines, typed_skills=False):
    """Codex rollout lines as Claude log entries (see the module docstring); other lines are left out. With
    typed_skills, the instructions Codex injects for a skill the user named are a typed command."""
    records = any(line.get("type") == "token_usage_record" for line in lines)
    prompts = any(line.get("type") == "event_msg" and (
        payload(line).get("type") == "user_message"
        or (payload(line).get("type") == "item_completed"
            and isinstance(payload(line).get("item"), dict) and payload(line)["item"].get("type") == "UserMessage"))
        for line in lines)
    out = []
    model = "unknown"
    response = 0
    inner = {}  # a call id: the tool_use ids its blocks got (a code-mode script's, one per tool it calls)
    last_usage = None

    def close(stamp, tokens, at_model):
        nonlocal response
        out.append({"type": "assistant", "timestamp": stamp, "requestId": f"codex-{response}",
                    "message": {"model": at_model, "content": [], "usage": usage_of(tokens)}})
        response += 1

    for line in lines:
        stamp = line.get("timestamp")
        if not isinstance(stamp, str):
            continue
        kind, item = line.get("type"), payload(line)
        if kind == "turn_context" and isinstance(item.get("model"), str):
            model = item["model"]
        elif kind == "event_msg":
            event = item.get("type")
            if event == "user_message" and isinstance(item.get("message"), str):
                out.append({"type": "user", "timestamp": stamp, "message": {"content": item["message"]}})
            elif event == "item_completed" and isinstance(item.get("item"), dict) \
                    and item["item"].get("type") == "UserMessage":
                out.append({"type": "user", "timestamp": stamp, "message": {"content": human_text(item["item"])}})
            elif event == "token_count" and not records and isinstance(item.get("info"), dict):
                last = item["info"].get("last_token_usage")
                if isinstance(last, dict) and last != last_usage:
                    last_usage = last
                    close(stamp, last, model)
        elif kind == "token_usage_record" and isinstance(item.get("usage"), dict):
            close(stamp, item["usage"], item.get("model") if isinstance(item.get("model"), str) else model)
        elif kind == "response_item":
            text = ""
            if item.get("type") == "message" and item.get("role") == "user":
                text = "\n".join(c.get("text", "") for c in item.get("content") or [] if isinstance(c, dict))
            named = TYPED_SKILL.match(text) if typed_skills else None
            if named:
                out.append({"type": "user", "timestamp": stamp,
                            "message": {"content": f"<command-name>/{named.group(1)}</command-name>"}})
                out.append({"type": "user", "timestamp": stamp, "message": {"content": [
                    {"type": "text", "text": f"{claude.LOADED} {named.group(1)}"}]}})
            elif item.get("type") == "message" and item.get("role") == "user" and not prompts:
                if text and not text.lstrip().startswith(INJECTED):
                    out.append({"type": "user", "timestamp": stamp, "message": {"content": text}})
            elif item.get("type") in ("function_call_output", "custom_tool_call_output") and item.get("call_id"):
                failed = output_text(item.get("output")).startswith(FAILED)
                out.append({"type": "user", "timestamp": stamp, "message": {"content": [
                    {"type": "tool_result", "tool_use_id": i, "is_error": failed}
                    for i in inner.get(item["call_id"], [item["call_id"]])]}})
            else:
                blocks = [b for b in tool_uses(item) if b["id"]]
                if blocks:
                    inner[item.get("call_id") or item.get("id")] = [b["id"] for b in blocks]
                    out.append({"type": "assistant", "timestamp": stamp, "requestId": f"codex-{response}",
                                "message": {"model": model, "content": blocks, "usage": {}}})
                    if item.get("type") == "local_shell_call" and item.get("status") == "completed":
                        out.append({"type": "user", "timestamp": stamp, "message": {"content": [
                            {"type": "tool_result", "tool_use_id": b["id"], "is_error": False} for b in blocks]}})
    # A response cut off at the end keeps its calls, as a turn with no tokens.
    return out


def meta_of(lines):
    """The session_meta payload, or {}."""
    return next((payload(line) for line in lines if line.get("type") == "session_meta"), {})


def thread_id(session, lines):
    """The session's thread id: session_meta's id, else the file name's trailing UUID."""
    found = meta_of(lines).get("id")
    if isinstance(found, str):
        return found
    stem = Path(session).name.split(".")[0]
    return stem[-36:] if len(stem) >= 36 else stem


def spawned(logs):
    """{child thread id: spawn_agent call id} from every spawn_agent call's output in these logs."""
    found = {}
    for lines in logs:
        calls = {payload(line).get("call_id") for line in lines
                 if line.get("type") == "response_item" and payload(line).get("type") == "function_call"
                 and payload(line).get("name") == "spawn_agent"}
        for line in lines:
            item = payload(line)
            if line.get("type") != "response_item" or item.get("type") != "function_call_output" \
                    or item.get("call_id") not in calls:
                continue
            output = item.get("output")
            try:
                result = json.loads(output) if isinstance(output, str) else output
            except ValueError:
                continue
            if isinstance(result, dict) and isinstance(result.get("agent_id"), str):
                found[result["agent_id"]] = item["call_id"]
    return found


def parent_of(meta):
    """The thread a subagent session's meta names as its parent, or None."""
    source = meta.get("source") if isinstance(meta.get("source"), dict) else {}
    sub = source.get("subagent") if isinstance(source.get("subagent"), dict) else {}
    spawn = sub.get("thread_spawn") if isinstance(sub.get("thread_spawn"), dict) else {}
    return meta.get("parent_thread_id") or spawn.get("parent_thread_id")


def sessions_root(session):
    """The sessions folder holding this rollout (its YYYY/MM/DD folders' parent), else the default."""
    for folder in Path(session).resolve().parents:
        if folder.name in ("sessions", "archived_sessions"):
            return folder
    return SESSIONS


def first_line(path):
    """The rollout's first line as a dict ({} when unreadable): session_meta comes first."""
    try:
        with open(path, "rb") as f:
            line = json.loads(f.readline().decode("utf-8"))
    except (OSError, ValueError):
        return {}
    return line if isinstance(line, dict) else {}


def load_subagents(session, lines):
    """(meta, log, id) for every subagent session this thread started, and theirs in turn, as the Claude extractor's
    pool: meta holds agentType (the child's agent_role), description (its agent_nickname) and toolUseId, the
    spawn_agent call that started it."""
    root = sessions_root(session)
    children = {}
    for path in sorted(root.glob("**/rollout-*.jsonl")) if root.is_dir() else []:
        meta = payload(first_line(path))
        if parent_of(meta) and isinstance(meta.get("id"), str) and path.resolve() != Path(session).resolve():
            children[meta["id"]] = (path, meta)
    wanted = {thread_id(session, lines)}
    raw = {}
    while True:
        new = {i: c for i, c in children.items() if parent_of(c[1]) in wanted and i not in raw}
        if not new:
            break
        for i, (path, _) in new.items():
            raw[i] = claude.load(path)
        wanted |= set(new)
    calls = spawned([lines] + list(raw.values()))
    found = []
    for i, log in raw.items():
        meta = children[i][1]
        found.append(({"agentType": meta.get("agent_role") or meta.get("agent_type"),
                       "description": meta.get("agent_nickname"), "toolUseId": calls.get(i)}, convert(log), i))
    return found


def find_session(ref, cwd):
    """A rollout path from a path or thread id; with no ref, the rollout of the thread Codex is running
    (CODEX_THREAD_ID), else the newest rollout whose session_meta cwd is cwd."""
    if ref and Path(ref).is_file():
        return Path(ref)
    if ref:
        return next(SESSIONS.glob(f"**/rollout-*{ref}.jsonl"), SESSIONS / f"{ref}.jsonl")
    thread = os.environ.get("CODEX_THREAD_ID")
    running = next(SESSIONS.glob(f"**/rollout-*{thread}.jsonl"), None) if thread else None
    if running:
        return running
    rollouts = sorted(SESSIONS.glob("**/rollout-*.jsonl"), key=lambda p: p.stat().st_mtime) if SESSIONS.is_dir() else []
    here = [p for p in rollouts if payload(first_line(p)).get("cwd") == str(cwd) and not parent_of(payload(first_line(p)))]
    if not here:
        sys.exit(f"No Codex sessions found for {cwd} in {SESSIONS}")
    return here[-1]


def versions(lines):
    """The Codex version that wrote the session, from session_meta's cli_version."""
    found = meta_of(lines).get("cli_version")
    return [found] if isinstance(found, str) else []


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--session", help="rollout .jsonl path or thread id (default: newest here)")
    parser.add_argument("--skill", help="report only this skill's last span")
    parser.add_argument("--cwd", default=Path.cwd(), help="project directory (default: here)")
    parser.add_argument("--whole", action="store_true",
                        help="measure the whole session; earlier telemetry reports become ordinary spans")
    claude.add_live_options(parser)
    args = parser.parse_args()
    args.session = find_session(args.session, Path(args.cwd).resolve())
    lines = claude.load(args.session)
    entries = convert(lines, typed_skills=args.spend or args.now)
    pool, session_id = load_subagents(args.session, lines), thread_id(args.session, lines)
    run = (claude.live_report(args, entries, pool, session_id)
           or claude.measure_run(entries, pool, args, "codex", session_id, lambda _: versions(lines)))
    json.dump(run, sys.stdout, indent=2)


if __name__ == "__main__":
    main()
