"""Tests for the Codex extractor, on hand-written Codex rollouts in a throwaway sessions folder."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "extract.py"
THREAD = "019b1c2e-7a10-7d3e-9f00-1a2b3c4d5e6f"
CHILD = "019b1c2e-9999-7d3e-9f00-1a2b3c4d5e6f"


def at(second):
    return f"2026-12-14T10:{second // 60:02d}:{second % 60:02d}.000Z"


def line(second, kind, payload):
    return {"timestamp": at(second), "type": kind, "payload": payload}


def event(second, **payload):
    return line(second, "event_msg", payload)


def item(second, **payload):
    return line(second, "response_item", payload)


def tokens(input_tokens, cached, output):
    return {"input_tokens": input_tokens, "cached_input_tokens": cached, "cache_write_input_tokens": 0,
            "output_tokens": output, "reasoning_output_tokens": 0, "total_tokens": input_tokens + output}


def record(second, usage, model="gpt-5.5-codex"):
    return line(second, "token_usage_record", {"thread_id": THREAD, "response_id": f"resp_{second}", "model": model,
                                               "usage": usage, "turn_token_usage": usage, "thread_token_usage": usage})


def call(second, call_id, name, args):
    return item(second, type="function_call", name=name, arguments=json.dumps(args), call_id=call_id)


def output(second, call_id, text="ok"):
    return item(second, type="function_call_output", call_id=call_id, output=text)


def meta(thread, mode="paginated", **extra):
    return line(0, "session_meta", {"session_id": THREAD, "id": thread, "timestamp": at(0), "cwd": "/w",
                                    "originator": "codex_cli_rs", "cli_version": "0.130.0", "source": "cli",
                                    "model_provider": "openai", "history_mode": mode, **extra})


def typed(second, text):
    return event(second, type="item_completed", thread_id=THREAD, turn_id="t1",
                 item={"type": "UserMessage", "id": "u", "content": [{"type": "text", "text": text}]})


PAGINATED = [
    meta(THREAD),
    event(1, type="task_started", turn_id="t1"),
    line(1, "turn_context", {"turn_id": "t1", "cwd": "/w", "model": "gpt-5.5-codex"}),
    item(1, type="message", role="user", content=[{"type": "input_text", "text": "<environment_context>x"}]),
    item(1, type="message", role="user", content=[{"type": "input_text", "text": "fix the test"}]),
    typed(1, "fix the test"),
    call(2, "c1", "exec_command", {"cmd": "pytest -q"}),
    output(5, "c1", "1 failed"),
    record(5, tokens(9000, 4000, 200)),
    item(6, type="custom_tool_call", call_id="c2", name="apply_patch",
         input="*** Begin Patch\n*** Update File: parser.py\n@@\n-a\n+b\n*** End Patch\n"),
    item(7, type="custom_tool_call_output", call_id="c2", output="Success."),
    call(7, "c3", "exec_command", {"cmd": "cat /home/u/.agents/skills/to-epic/SKILL.md"}),
    output(8, "c3"),
    record(8, tokens(10000, 9000, 100)),
    call(10, "c4", "spawn_agent", {"agent_type": "source-reader", "message": "read notes.md\nthen report"}),
    output(11, "c4", json.dumps({"agent_id": CHILD, "nickname": "Reader"})),
    record(11, tokens(11000, 10000, 50)),
    item(70, type="message", role="assistant", content=[{"type": "output_text", "text": "done"}]),
    record(70, tokens(12000, 11000, 30)),
    event(70, type="task_complete", turn_id="t1"),
]

CHILD_LOG = [
    meta(CHILD, parent_thread_id=THREAD, agent_role="source-reader", agent_nickname="Reader",
         source={"subagent": {"thread_spawn": {"parent_thread_id": THREAD, "depth": 1}}}),
    line(12, "turn_context", {"cwd": "/w", "model": "gpt-5.5-mini"}),
    call(13, "k1", "exec_command", {"cmd": ["bash", "-lc", "cat notes.md"]}),
    output(14, "k1"),
    record(14, tokens(3000, 0, 40), model="gpt-5.5-mini"),
]

LEGACY = [
    meta(THREAD, mode="legacy"),
    line(1, "turn_context", {"cwd": "/w", "model": "gpt-5.1-codex"}),
    item(1, type="message", role="user", content=[{"type": "input_text", "text": "list files"}]),
    event(1, type="user_message", message="list files", local_images=[], text_elements=[]),
    item(2, type="local_shell_call", call_id="s1", status="completed",
         action={"type": "exec", "command": ["ls", "-la"]}),
    event(3, type="token_count", info={"total_token_usage": tokens(500, 100, 20),
                                       "last_token_usage": tokens(500, 100, 20), "model_context_window": 1000}),
    event(3, type="token_count", info={"total_token_usage": tokens(500, 100, 20),
                                       "last_token_usage": tokens(500, 100, 20), "model_context_window": 1000}),
    event(4, type="token_count", info=None, rate_limits={}),
    event(9, type="token_count", info={"total_token_usage": tokens(1100, 600, 30),
                                       "last_token_usage": tokens(600, 500, 10), "model_context_window": 1000}),
]


SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "PI_SESSION_FILE", "OPENCODE_SESSION_ID", "CODEX_THREAD_ID")


def outputs(found):
    """(the orchestrator's output tokens, {description: output tokens}) of a --spend report."""
    def out(tokens):
        return sum(t["output"] for t in tokens.values())
    return out(found["tokensByModel"]), {a["description"]: out(a["tokensByModel"]) for a in found["subagents"]}


class ExtractTest(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in SESSION_ENV:
            os.environ.pop(name, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.sessions = Path(self.tmp.name) / "sessions" / "2026" / "12" / "14"
        self.sessions.mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, lines):
        path = self.sessions / name
        path.write_text("".join(json.dumps(x) + "\n" for x in lines))
        return path

    def run_extract(self, session, *extra):
        return subprocess.run([sys.executable, str(SCRIPT), "--session", str(session), "--whole", "--cwd",
                               self.tmp.name, *extra], capture_output=True, text=True)

    def extract(self, session):
        proc = self.run_extract(session)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_paginated_session_with_a_subagent(self):
        session = self.write(f"rollout-2026-12-14T10-00-00-{THREAD}.jsonl", PAGINATED)
        self.write(f"rollout-2026-12-14T10-00-12-{CHILD}.jsonl", CHILD_LOG)
        run = self.extract(session)
        self.assertEqual((run["tool"], run["sessionId"], run["claudeVersions"]), ("codex", THREAD, ["0.130.0"]))
        self.assertEqual(run["humanMessages"], 0)  # the first prompt starts the span; injected context is no prompt
        first, skill = run["spans"]
        self.assertEqual(first["skill"], None)
        # Reading SKILL.md starts the skill's span mid-response, as Claude's Skill call does: that response is a
        # turn in both spans, its tokens in the skill's, where it closed.
        self.assertEqual(first["tools"], {"Bash": 1, "Edit": 1})
        self.assertEqual(first["turns"], 2)
        self.assertEqual(first["tokensByModel"], {"gpt-5.5-codex": {
            "input": 5000, "output": 200, "cacheRead": 4000, "cacheWrite5m": 0, "cacheWrite1h": 0}})
        self.assertEqual(skill["skill"], "to-epic")
        self.assertEqual(skill["turns"], 4)  # its own three, and the subagent's one
        self.assertEqual(skill["tools"], {"Skill": 1, "Agent": 1, "Bash": 1})
        self.assertEqual(skill["tokensByModel"], {
            "gpt-5.5-codex": {"input": 3000, "output": 180, "cacheRead": 30000, "cacheWrite5m": 0, "cacheWrite1h": 0},
            "gpt-5.5-mini": {"input": 3000, "output": 40, "cacheRead": 0, "cacheWrite5m": 0, "cacheWrite1h": 0}})
        self.assertEqual([(s["type"], s["description"]) for s in skill["subagents"]], [("source-reader", "Reader")])
        labels = {(s["tool"], s["label"], s["seconds"]) for s in run["steps"]}
        self.assertIn(("Bash", "pytest -q", 3.0), labels)
        self.assertIn(("Edit", "parser.py", 1.0), labels)
        self.assertIn(("Agent", "source-reader: read notes.md", 1.0), labels)
        self.assertIn(("Bash", "bash -lc 'cat notes.md'", 1.0), labels)

    def test_a_budgeted_run_of_the_session_is_saved_through_its_pointer(self):
        top = Path(self.tmp.name).resolve() / "repo"
        subprocess.run(["git", "init", "-q", str(top)], check=True)
        folder = Path(self.tmp.name) / "run"
        folder.mkdir()
        (folder / "budget.json").write_text(json.dumps({
            "skill": "to-epic", "repo": "/secret", "budget_usd": 5, "warn_at": 0.8, "enforced": False,
            "phase": "stopped", "spent_usd": 5.2, "estimated": True, "warnings": [],
            "stops": [{"at": "2026-12-23T01:00:00.000Z", "reason": "budget", "spent_usd": 5.2, "budget_usd": 5}]}))
        (top / ".git" / "skill-runs").mkdir()
        (top / ".git" / "skill-runs" / f"{THREAD}.json").write_text(json.dumps({"runs": [str(folder)]}))
        session = self.write(f"rollout-2026-12-14T10-00-00-{THREAD}.jsonl", LEGACY)
        proc = subprocess.run([sys.executable, str(SCRIPT), "--session", str(session), "--whole", "--cwd", str(top)],
                              capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["budgets"], [{
            "skill": "to-epic", "budget_usd": 5, "warn_at": 0.8, "enforced": False, "phase": "stopped",
            "spent_usd": 5.2, "estimated": True, "warnings": [],
            "stops": [{"at": "2026-12-23T01:00:00.000Z", "reason": "budget", "spent_usd": 5.2, "budget_usd": 5}]}])

    def test_legacy_session_counts_each_new_token_count_once(self):
        run = self.extract(self.write(f"rollout-2026-12-14T10-00-00-{THREAD}.jsonl", LEGACY))
        (span,) = run["spans"]
        self.assertEqual(span["turns"], 2)
        self.assertEqual(span["tools"], {"Bash": 1})
        self.assertEqual(span["tokensByModel"], {"gpt-5.1-codex": {
            "input": 500, "output": 30, "cacheRead": 600, "cacheWrite5m": 0, "cacheWrite1h": 0}})
        self.assertEqual(run["steps"][0]["label"], "ls -la")

    def test_a_code_mode_script_is_one_call_per_tool_it_calls(self):
        # Codex 0.177's `exec` tool runs JavaScript that calls the real tools; this one's output says it failed.
        script = ('const a = await tools.exec_command({cmd: "git status", yield_time_ms: 1000});\n'
                  'const r = await tools.apply_patch("*** Begin Patch\\n*** Add File: notes/a.md\\n+x\\n*** End Patch");\n'
                  "text(r);\n")
        run = self.extract(self.write(f"rollout-x-{THREAD}.jsonl", [
            meta(THREAD),
            line(1, "turn_context", {"cwd": "/w", "model": "gpt-6-luna"}),
            typed(1, "go"),
            item(2, type="custom_tool_call", call_id="x1", name="exec", input=script),
            item(4, type="custom_tool_call_output", call_id="x1", output=[
                {"type": "input_text", "text": "Script failed\nWall time 0.1 seconds"},
                {"type": "input_text", "text": "Script error:\nCommand blocked by PreToolUse hook"}]),
            record(4, tokens(100, 0, 10), model="gpt-6-luna"),
        ]))
        self.assertEqual(run["spans"][0]["tools"], {"Bash": 1, "Edit": 1})
        self.assertEqual([(s["tool"], s["label"], s["seconds"], s["failed"]) for s in run["steps"]],
                         [("Bash", "git status", 2.0, True), ("Edit", "notes/a.md", 2.0, True)])

    def test_damaged_lines_are_skipped_and_an_empty_session_has_nothing(self):
        session = self.sessions / f"rollout-x-{THREAD}.jsonl"
        session.write_text(json.dumps(meta(THREAD)) + "\n{half a line\n")
        proc = self.run_extract(session)
        self.assertEqual(proc.returncode, 2, proc.stderr)

    def live(self, *args, **env):
        """extract.py on the sessions under the temporary CODEX_HOME."""
        proc = subprocess.run([sys.executable, str(SCRIPT), "--cwd", "/w", *args], capture_output=True, text=True,
                              env={**os.environ, "CODEX_HOME": self.tmp.name, **env})
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def two_sessions(self):
        """PAGINATED with its subagent, and a newer session in the same folder."""
        session = self.write(f"rollout-2026-12-14T10-00-00-{THREAD}.jsonl", PAGINATED)
        self.write(f"rollout-2026-12-14T10-00-12-{CHILD}.jsonl", CHILD_LOG)
        other = self.write("rollout-2026-12-14T11-00-00-other.jsonl", [meta("other"), typed(1, "hi")])
        os.utime(session, (1, 1))
        return session, other

    def test_spend_reads_the_running_thread_else_the_newest_session(self):
        self.two_sessions()
        found = self.live("--spend", CODEX_THREAD_ID=THREAD)
        self.assertEqual((found["sessionId"], found["tokens"]), (THREAD, True))
        self.assertEqual(outputs(found), (380, {"Reader": 40}))
        self.assertEqual(self.live("--spend")["sessionId"], "other")
        self.assertEqual(self.live("--spend", CODEX_THREAD_ID="no-such-thread")["sessionId"], "other")

    def test_spend_leaves_out_a_subagent_started_before_the_window(self):
        session, _ = self.two_sessions()
        self.assertEqual(outputs(self.live("--spend", "--session", str(session), "--since", at(20))), (30, {}))
        self.assertEqual(outputs(self.live("--spend", "--session", str(session), "--until", at(10))),
                         (300, {"Reader": 40}))

    def test_a_running_subagent_no_output_names_yet_is_counted(self):
        session = self.write(f"rollout-2026-12-14T10-00-00-{THREAD}.jsonl", PAGINATED[:15])  # up to spawn_agent
        self.write(f"rollout-2026-12-14T10-00-12-{CHILD}.jsonl", [{**CHILD_LOG[0], "timestamp": at(12)}] + CHILD_LOG[1:])
        self.assertEqual(PAGINATED[14]["payload"]["name"], "spawn_agent")
        self.assertEqual(outputs(self.live("--spend", "--session", str(session)))[1], {"Reader": 40})

    def test_now_gives_the_start_of_a_skill_whose_file_the_model_read(self):
        session, _ = self.two_sessions()
        found = self.live("--now", "--skill", "to-epic", "--session", str(session))
        self.assertEqual(found, {"sessionId": THREAD, "start": at(1), "skill": "to-epic", "skillStart": at(7)})

    def test_now_gives_a_typed_skills_start_without_changing_the_saved_run(self):
        injected = item(3, type="message", role="user", content=[{"type": "input_text", "text":
                        "<skill>\n<name>build-epic</name>\n<path>/s/build-epic/SKILL.md</path>\nx\n</skill>"}])
        session = self.write(f"rollout-x-{THREAD}.jsonl", [
            meta(THREAD), typed(1, "look"), record(2, tokens(100, 0, 1)), typed(3, "$build-epic"), injected,
            record(4, tokens(100, 0, 2))])
        found = self.live("--now", "--skill", "build-epic", "--session", str(session))
        self.assertEqual((found["skill"], found["skillStart"]), ("build-epic", at(3)))
        self.assertEqual([s["skill"] for s in self.extract(session)["spans"]], [None])


if __name__ == "__main__":
    unittest.main()
