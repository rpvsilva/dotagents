"""Tests for the Pi extractor, on hand-written Pi sessions in a throwaway folder."""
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
SESSION_ID = "01a266d8-076b-7468-8760-7f17e7d8f8a6"
RUN_ID = "2b6f6dea-abfe-4734-bc46-95952cd87850"


def at(second):
    return f"2026-12-11T20:{40 + second // 60:02d}:{second % 60:02d}.000Z"


def user(second, content):
    return {"type": "message", "timestamp": at(second), "message": {"role": "user", "content": content}}


def assistant(second, calls=(), model="qwen3-8-27b", usage=None):
    return {"type": "message", "timestamp": at(second), "message": {
        "role": "assistant", "model": model,
        "usage": usage or {"input": 10, "output": 5, "cacheRead": 100, "cacheWrite": 2},
        "content": [{"type": "thinking", "thinking": "..."}] + [
            {"type": "toolCall", "id": i, "name": n, "arguments": a} for i, n, a in calls]}}


def result(second, call_id, name, error=False, details=None):
    message = {"role": "toolResult", "toolCallId": call_id, "toolName": name, "isError": error,
               "content": [{"type": "text", "text": "out"}]}
    if details is not None:
        message["details"] = details
    return {"type": "message", "timestamp": at(second), "message": message}


TYPED = ('<skill name="to-epic" location="/home/u/.agents/skills/to-epic/SKILL.md">\n'
         "References are relative to /home/u/.agents/skills/to-epic.\n\nTurn notes into an epic.</skill>\n\nnotes.md")

MAIN = [
    {"type": "session", "version": 3, "id": SESSION_ID, "timestamp": at(0), "cwd": "/w"},
    {"type": "model_change", "timestamp": at(0), "provider": "gateway", "modelId": "qwen3-8-27b"},
    user(1, "look around"),
    assistant(2, [("c1", "bash", {"command": "ls -la\nsecond line"})]),
    result(4, "c1", "bash"),
    user(10, [{"type": "text", "text": TYPED}]),
    assistant(12, [("c2", "read", {"path": "/w/notes.md"}), ("c3", "bash", {"command": "false"})]),
    result(13, "c2", "read"),
    result(15, "c3", "bash", error=True),
    assistant(20, [("c4", "subagent", {"agent": "source-reader", "task": "read notes"})]),
    result(80, "c4", "subagent", details={"results": [{"agent": "source-reader", "sessionName": "source-reader: notes",
                                                        "sessionFile": f"/x/{RUN_ID}/run-0/session.jsonl"}]}),
    assistant(85, [("c5", "write", {"path": "/w/draft.md", "content": "x"})]),
    result(86, "c5", "write"),
    assistant(90),
]

CHILD = [
    {"type": "session", "version": 3, "id": "child", "timestamp": at(21), "cwd": "/w"},
    user(21, "read notes"),
    assistant(25, [("k1", "read", {"path": "/w/notes.md"}), ("k2", "find", {"pattern": "*.md", "path": "/w"})],
              usage={"input": 7, "output": 3, "cacheRead": 0, "cacheWrite": 0}),
    result(26, "k1", "read"),
    result(27, "k2", "find"),
    assistant(70, [("k3", "write", {"path": "/w/note.json"})], usage={"input": 7, "output": 3, "cacheRead": 0, "cacheWrite": 0}),
    result(71, "k3", "write"),
    assistant(75, usage={"input": 1, "output": 1, "cacheRead": 0, "cacheWrite": 0}),
]

MODEL_STARTED = [
    {"type": "session", "version": 3, "id": "s2", "timestamp": at(0), "cwd": "/w"},
    user(1, "turn my notes into an epic"),
    assistant(2, [("m1", "read", {"path": "/home/u/.agents/skills/to-epic/SKILL.md"})]),
    result(3, "m1", "read"),
    assistant(5, [("m2", "bash", {"command": "ls"})]),
    result(6, "m2", "bash"),
    assistant(8),
]


def write_log(path, entries):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "PI_SESSION_FILE", "OPENCODE_SESSION_ID", "CODEX_THREAD_ID")


def outputs(found):
    """(the orchestrator's output tokens, {description: output tokens}) of a --spend report."""
    def out(tokens):
        return sum(t["output"] for t in tokens.values())
    return out(found["tokensByModel"]), {a["description"]: out(a["tokensByModel"]) for a in found["subagents"]}


class PiExtract(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in SESSION_ENV:
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.folder = self.home / ".pi" / "agent" / "sessions" / "--w--"
        self.session = self.folder / f"2026-12-11T20-40-00-000Z_{SESSION_ID}.jsonl"
        write_log(self.session, MAIN)
        write_log(self.session.with_suffix("") / RUN_ID / "run-0" / "session.jsonl", CHILD)

    def run_extract(self, *args, env=None):
        environment = dict(os.environ)
        environment.update(HOME=str(self.home), **(env or {}))
        proc = subprocess.run([sys.executable, "-I", str(SCRIPT), "--cwd", str(self.home), *args],
                              capture_output=True, encoding="utf-8", env=environment)
        return proc

    def extract(self, *args, env=None):
        proc = self.run_extract(*args, env=env)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_names_the_tool_and_the_session_from_its_header(self):
        run = self.extract("--session", str(self.session))
        self.assertEqual((run["tool"], run["sessionId"], run["schemaVersion"]), ("pi", SESSION_ID, 6))
        self.assertEqual(run["claudeVersions"], [])

    def test_a_typed_skill_command_starts_its_span(self):
        run = self.extract("--session", str(self.session))
        self.assertEqual([(s["name"], s["skill"]) for s in run["spans"]], [("no skill", None), ("to-epic", "to-epic")])
        self.assertEqual(run["spans"][0]["tools"], {"Bash": 1})

    def test_reading_a_skill_file_is_the_model_starting_that_skill(self):
        session = self.folder / "2026-12-11T21-00-00-000Z_s2.jsonl"
        write_log(session, MODEL_STARTED)
        run = self.extract("--session", str(session))
        # The prompt before it holds no turn, so it makes no span of its own.
        self.assertEqual([s["name"] for s in run["spans"]], ["to-epic"])
        self.assertEqual(run["spans"][0]["tools"], {"Skill": 1, "Bash": 1})

    def test_counts_turns_tools_and_tokens_under_claude_names(self):
        span = self.extract("--session", str(self.session))["spans"][1]
        self.assertEqual(span["turns"], 7)  # 4 of its own, 3 of its subagent's
        self.assertEqual(span["tools"], {"Read": 2, "Bash": 1, "Agent": 1, "Write": 2, "Glob": 1})
        self.assertEqual(span["tokensByModel"]["qwen3-8-27b"],
                         {"input": 55, "output": 27, "cacheRead": 400, "cacheWrite5m": 8, "cacheWrite1h": 0})

    def test_links_a_subagent_session_to_the_call_that_started_it(self):
        span = self.extract("--session", str(self.session))["spans"][1]
        [agent] = span["subagents"]
        self.assertEqual((agent["type"], agent["description"], agent["turns"], agent["toolCalls"]),
                         ("source-reader", "source-reader: notes", 3, 3))
        self.assertEqual(span["agentsAtOnce"]["peak"], 1)

    def test_steps_are_labelled_timed_and_marked_failed(self):
        steps = self.extract("--session", str(self.session))["steps"]
        first = steps[0]
        self.assertEqual((first["tool"], first["label"], first["seconds"], first["failed"]), ("Bash", "ls -la", 2.0, False))
        failed = [s for s in steps if s["failed"]]
        self.assertEqual([(s["tool"], s["label"], s["seconds"]) for s in failed], [("Bash", "false", 3.0)])
        child = [s for s in steps if s.get("subagent")]
        self.assertEqual([(s["tool"], s["label"], s["subagentId"]) for s in child][:2],
                         [("Read", "/w/notes.md", f"{RUN_ID}-0"), ("Glob", "*.md in /w", f"{RUN_ID}-0")])

    def test_finds_the_session_by_id_and_by_pi_session_file(self):
        self.assertEqual(self.extract("--session", SESSION_ID)["sessionId"], SESSION_ID)
        self.assertEqual(self.extract(env={"PI_SESSION_FILE": str(self.session)})["sessionId"], SESSION_ID)

    def test_a_skill_that_did_not_run_exits_2_naming_those_that_did(self):
        proc = self.run_extract("--session", str(self.session), "--skill", "build-epic")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("to-epic", proc.stderr)

    def test_spend_reads_the_window_and_the_subagents_started_in_it(self):
        found = self.extract("--spend", "--since", at(10), "--until", at(30), env={"PI_SESSION_FILE": str(self.session)})
        self.assertEqual((found["sessionId"], found["tokens"]), (SESSION_ID, True))
        self.assertEqual(outputs(found), (10, {"source-reader: notes": 7}))

    def test_a_running_subagent_no_result_names_yet_is_counted(self):
        write_log(self.session, MAIN[:10])  # up to the subagent call
        with open(self.session.with_suffix("") / RUN_ID / "run-0" / "session.jsonl", "a") as log:
            log.write('{"type": "message", "mess')
        found = self.extract("--spend", "--session", str(self.session))
        self.assertEqual(outputs(found), (15, {None: 7}))
        self.assertEqual(outputs(self.extract("--spend", "--session", str(self.session), "--since", at(25)))[1], {})

    def test_a_child_started_before_the_unanswered_call_is_not_counted_as_its_own(self):
        write_log(self.session, MAIN[:10])
        write_log(self.session.with_suffix("") / "earlier-run" / "run-0" / "session.jsonl",
                  [{**CHILD[0], "timestamp": at(5)}, assistant(6, usage={"output": 1000})])
        self.assertEqual(outputs(self.extract("--spend", "--session", str(self.session))), (15, {None: 7}))

    def test_now_gives_a_typed_skills_start(self):
        found = self.extract("--now", "--skill", "to-epic", "--session", str(self.session))
        self.assertEqual(found, {"sessionId": SESSION_ID, "start": at(1), "skill": "to-epic", "skillStart": at(10)})

    def test_now_gives_the_start_of_a_skill_whose_file_the_model_read(self):
        session = self.folder / "2026-12-11T21-00-00-000Z_s2.jsonl"
        write_log(session, MODEL_STARTED)
        found = self.extract("--now", "--skill", "to-epic", "--session", str(session))
        self.assertEqual((found["skill"], found["skillStart"]), ("to-epic", at(2)))


if __name__ == "__main__":
    unittest.main()
