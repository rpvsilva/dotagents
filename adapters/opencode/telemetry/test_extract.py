"""Tests for the OpenCode extractor, on hand-written OpenCode 2 databases in a throwaway folder: the session tables in
2.5.1's shapes (session_v2, session_message, session_part), beside a credential table it must never read."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "extract.py"
ROOT = "ses_root"
CHILD = "ses_child"
GRANDCHILD = "ses_grand"
T0 = 1797079880000  # 2026-12-12, in epoch milliseconds

SCHEMA = """
create table session_v2 (id text primary key, project_id text not null, parent_id text, directory text not null,
  version text not null, agent text, time_created integer not null, time_updated integer not null);
create table session_message (id text primary key, session_id text not null, type text not null, seq integer not null,
  time_created integer not null, time_updated integer not null, data text not null);
create table session_part (message_id text not null, session_id text not null, ordinal integer not null,
  type text not null, call_id text, time_created integer not null, time_updated integer not null, data text not null);
create table credential (id text primary key, label text not null, value text not null);
"""


def ms(second):
    return T0 + second * 1000


def tokens(i=10, o=5, r=0, read=100, write=2):
    return {"input": i, "output": o, "reasoning": r, "cache": {"read": read, "write": write}}


class Db:
    """A throwaway OpenCode database, filled session by session."""

    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.executescript(SCHEMA)
        self.conn.execute("insert into credential values ('c', 'anthropic', 'sk-secret-value')")
        self.seq = 0

    def session(self, sid, parent=None, agent=None, directory="/w", second=0, version="2.5.1"):
        self.conn.execute("insert into session_v2 values (?, 'p', ?, ?, ?, ?, ?, ?)",
                          (sid, parent, directory, version, agent, ms(second), ms(second)))

    def message(self, sid, kind, second, data, parts=()):
        self.seq += 1
        mid = f"msg_{self.seq:03d}"
        data = {"time": {"created": ms(second)}, **data}
        self.conn.execute("insert into session_message values (?, ?, ?, ?, ?, ?, ?)",
                          (mid, sid, kind, self.seq, ms(second), ms(second), json.dumps(data)))
        for i, part in enumerate(parts):
            self.conn.execute("insert into session_part values (?, ?, ?, ?, ?, ?, ?, ?)",
                              (mid, sid, i, part["type"], part.get("id"), ms(second), ms(second), json.dumps(part)))

    def user(self, sid, second, text):
        self.message(sid, "user", second, {"text": text, "files": []})

    def assistant(self, sid, second, calls=(), model="claude-sonnet-5-5", toks=None):
        """calls: (call id, tool, input, seconds it took, status[, metadata])."""
        parts = []
        for call in calls:
            call_id, name, given, took, status = call[:5]
            state = {"status": status, "input": given}
            if len(call) > 5:
                state["metadata"] = call[5]
            parts.append({"type": "tool", "id": call_id, "name": name, "state": state,
                          "time": {"created": ms(second), "ran": ms(second), "completed": ms(second + took)}})
        parts.append({"type": "text", "text": "ok"})
        self.message(sid, "assistant", second, {"agent": "build", "model": {"id": model, "providerID": "anthropic"},
                                                "content": [], "tokens": toks or tokens(), "cost": 0}, parts)

    def close(self):
        self.conn.commit()
        self.conn.close()


def fill(db):
    """The main fixture: a root session, a user-activated skill, a subagent with a subagent of its own."""
    db.session(ROOT, second=0)
    db.user(ROOT, 1, "look around")
    db.assistant(ROOT, 2, [("call_0", "shell", {"command": "ls -la\nsecond line"}, 2, "completed")],
                 toks=tokens(r=3))
    db.message(ROOT, "idle", 5, {"outcome": "succeeded"})
    db.message(ROOT, "skill", 10, {"skill": "to-epic", "name": "to-epic", "text": "Turn notes into an epic."})
    # OpenCode's call ids repeat across messages: call_0 again.
    db.assistant(ROOT, 12, [("call_0", "read", {"path": "/w/notes.md"}, 1, "completed"),
                            ("call_1", "shell", {"command": "false"}, 3, "error")])
    db.assistant(ROOT, 20, [("call_0", "subagent", {"agent": "source-reader", "description": "read notes",
                                                    "prompt": "x"}, 1, "completed", {"sessionID": CHILD})])
    db.session(CHILD, parent=ROOT, agent="source-reader", second=21)
    db.user(CHILD, 21, "You are a subagent spawned by another session.\nx")
    db.assistant(CHILD, 25, [("call_0", "glob", {"pattern": "*.md", "path": "/w"}, 1, "completed"),
                             ("call_1", "subagent", {"agent": "general", "description": "dig"}, 1, "completed",
                              {"sessionID": GRANDCHILD})], toks=tokens(7, 3, 0, 0, 0))
    db.session(GRANDCHILD, parent=CHILD, agent="general", second=26)
    db.assistant(GRANDCHILD, 30, [("call_0", "webfetch", {"url": "https://example.test"}, 1, "completed")],
                 toks=tokens(1, 1, 0, 0, 0))
    db.assistant(CHILD, 70, [("call_2", "write", {"path": "/w/note.json", "content": "{}"}, 1, "completed")],
                 toks=tokens(7, 3, 0, 0, 0))
    db.message(ROOT, "synthetic", 80, {"metadata": {"source": "subagent", "childID": CHILD},
                                       "text": "<background-result>done</background-result>"})
    db.assistant(ROOT, 85, [("call_0", "edit", {"path": "/w/draft.md", "oldString": "a", "newString": "b"}, 1,
                             "completed")])
    db.assistant(ROOT, 90)


SESSION_ENV = ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE", "PI_SESSION_FILE", "OPENCODE_SESSION_ID", "CODEX_THREAD_ID")


def iso(second):
    return datetime.fromtimestamp(ms(second) / 1000, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def outputs(found):
    """(the orchestrator's output tokens, {description: output tokens}) of a --spend report."""
    def out(tokens):
        return sum(t["output"] for t in tokens.values())
    return out(found["tokensByModel"]), {a["description"]: out(a["tokensByModel"]) for a in found["subagents"]}


class OpenCodeExtract(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        for name in SESSION_ENV:
            os.environ.pop(name, None)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.db_path = self.home / ".local" / "share" / "opencode" / "opencode.db"
        self.db_path.parent.mkdir(parents=True)
        db = Db(self.db_path)
        fill(db)
        db.close()

    def run_extract(self, *args, env=None, cwd=None):
        environment = {k: v for k, v in os.environ.items() if k != "XDG_DATA_HOME"}
        environment.update(HOME=str(self.home), **(env or {}))
        return subprocess.run([sys.executable, "-I", str(SCRIPT), "--cwd", str(cwd or self.home), *args],
                              capture_output=True, encoding="utf-8", env=environment)

    def extract(self, *args, env=None, cwd=None):
        proc = self.run_extract(*args, env=env, cwd=cwd)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def test_names_the_tool_the_session_and_opencode_version(self):
        run = self.extract("--session", ROOT)
        self.assertEqual((run["tool"], run["sessionId"], run["schemaVersion"]), ("opencode", ROOT, 6))
        self.assertEqual(run["claudeVersions"], ["2.5.1"])

    def test_a_skill_message_starts_its_span(self):
        run = self.extract("--session", ROOT)
        self.assertEqual([(s["name"], s["skill"]) for s in run["spans"]], [("no skill", None), ("to-epic", "to-epic")])
        self.assertEqual(run["spans"][0]["tools"], {"Bash": 1})
        self.assertEqual(run["spans"][1]["humanMessages"], 0)  # the subagent's report is not the human

    def test_the_skill_tool_and_reading_a_skill_file_are_the_model_starting_that_skill(self):
        for name, given in (("skill", {"id": "to-epic"}), ("read", {"path": "/u/.agents/skills/to-epic/SKILL.md"})):
            with self.subTest(name):
                db = Db(self.home / f"{name}.db")
                db.session("s2")
                db.user("s2", 1, "turn my notes into an epic")
                db.assistant("s2", 2, [("call_0", name, given, 1, "completed")])
                db.assistant("s2", 5, [("call_0", "shell", {"command": "ls"}, 1, "completed")])
                db.assistant("s2", 8)
                db.close()
                run = self.extract("--db", str(self.home / f"{name}.db"), "--session", "s2")
                self.assertEqual([s["name"] for s in run["spans"]], ["to-epic"])
                self.assertEqual(run["spans"][0]["tools"], {"Skill": 1, "Bash": 1})

    def test_counts_turns_tools_and_tokens_under_claude_names(self):
        span = self.extract("--session", ROOT)["spans"][1]
        self.assertEqual(span["turns"], 7)  # 4 of its own, 2 of its subagent's, 1 of that one's
        self.assertEqual(span["tools"], {"Read": 1, "Bash": 1, "Agent": 2, "Edit": 1, "Glob": 1, "Write": 1,
                                         "WebFetch": 1})
        self.assertEqual(span["tokensByModel"]["claude-sonnet-5-5"],
                         {"input": 55, "output": 27, "cacheRead": 400, "cacheWrite5m": 8, "cacheWrite1h": 0})
        # Reasoning tokens are output tokens.
        first = self.extract("--session", ROOT)["spans"][0]
        self.assertEqual(first["tokensByModel"]["claude-sonnet-5-5"]["output"], 8)

    def test_links_subagent_sessions_to_the_calls_that_started_them(self):
        span = self.extract("--session", ROOT)["spans"][1]
        found = {(a["type"], a["description"], a["turns"], a["toolCalls"]) for a in span["subagents"]}
        self.assertEqual(found, {("source-reader", "read notes", 2, 3), ("general", "dig", 1, 1)})
        self.assertEqual(span["agentsAtOnce"]["peak"], 2)

    def test_steps_are_labelled_timed_and_marked_failed(self):
        steps = self.extract("--session", ROOT)["steps"]
        first = steps[0]
        self.assertEqual((first["tool"], first["label"], first["seconds"], first["failed"]), ("Bash", "ls -la", 2.0, False))
        failed = [s for s in steps if s["failed"]]
        self.assertEqual([(s["tool"], s["label"], s["seconds"]) for s in failed], [("Bash", "false", 3.0)])
        child = [(s["tool"], s["label"], s["subagent"], s["subagentId"]) for s in steps if s.get("subagent")]
        self.assertIn(("Glob", "*.md in /w", "source-reader", CHILD), child)
        self.assertIn(("WebFetch", "https://example.test", "general", GRANDCHILD), child)

    def test_finds_the_running_session_and_its_root(self):
        self.assertEqual(self.extract(env={"OPENCODE_SESSION_ID": ROOT})["sessionId"], ROOT)
        # Asked from inside a subagent, the whole run is its root's.
        self.assertEqual(self.extract(env={"OPENCODE_SESSION_ID": GRANDCHILD})["sessionId"], ROOT)
        self.assertEqual(self.extract("--session", CHILD)["sessionId"], ROOT)

    def test_without_a_session_takes_the_newest_top_level_one_in_cwd(self):
        db = Db(self.home / "two.db")
        db.session("older", directory="/proj", second=0)
        db.assistant("older", 1)
        db.session("newer", directory="/proj", second=50)
        db.assistant("newer", 51)
        db.session("kid", parent="newer", directory="/proj", second=60)
        db.session("elsewhere", directory="/other", second=90)
        db.close()
        self.assertEqual(self.extract("--db", str(self.home / "two.db"), cwd="/proj")["sessionId"], "newer")
        proc = self.run_extract("--db", str(self.home / "two.db"), cwd="/nowhere")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("No OpenCode sessions found", proc.stderr)

    def test_reads_xdg_data_home(self):
        moved = self.home / "data" / "opencode" / "opencode.db"
        moved.parent.mkdir(parents=True)
        self.db_path.rename(moved)
        self.assertEqual(self.extract("--session", ROOT, env={"XDG_DATA_HOME": str(self.home / "data")})["sessionId"],
                         ROOT)

    def test_opens_the_database_read_only_and_leaves_it_as_it_was(self):
        before = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        proc = self.run_extract("--session", ROOT, "--whole")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertNotIn("sk-secret-value", proc.stdout + proc.stderr)
        self.assertEqual(hashlib.sha256(self.db_path.read_bytes()).hexdigest(), before)

    def test_a_missing_database_or_session_exits_1(self):
        proc = self.run_extract("--db", str(self.home / "none.db"), "--session", ROOT)
        self.assertEqual(proc.returncode, 1)
        self.assertIn("Cannot read OpenCode sessions", proc.stderr)
        proc = self.run_extract("--session", "ses_nope")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("No OpenCode session ses_nope", proc.stderr)

    def test_a_skill_that_did_not_run_exits_2_naming_those_that_did(self):
        proc = self.run_extract("--session", ROOT, "--skill", "build-epic")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("to-epic", proc.stderr)

    def test_spend_reads_the_window_and_the_subagents_started_in_it(self):
        found = self.extract("--spend", "--since", iso(10), "--until", iso(25), env={"OPENCODE_SESSION_ID": ROOT})
        self.assertEqual((found["sessionId"], found["tokens"]), (ROOT, True))
        self.assertEqual(outputs(found), (10, {"read notes": 6, "dig": 1}))
        self.assertEqual(outputs(self.extract("--spend", "--session", ROOT, "--since", iso(21)))[1], {})

    def test_now_gives_a_typed_skills_start(self):
        found = self.extract("--now", "--skill", "to-epic", "--session", ROOT)
        self.assertEqual(found, {"sessionId": ROOT, "start": iso(1), "skill": "to-epic", "skillStart": iso(10)})

    def test_now_gives_the_start_of_a_skill_whose_file_the_model_read(self):
        db = Db(self.home / "read.db")
        db.session("s2")
        db.user("s2", 1, "turn my notes into an epic")
        db.assistant("s2", 2, [("call_0", "read", {"path": "/u/.agents/skills/to-epic/SKILL.md"}, 1, "completed")])
        db.close()
        found = self.extract("--now", "--skill", "to-epic", "--db", str(self.home / "read.db"), "--session", "s2")
        self.assertEqual((found["skill"], found["skillStart"]), ("to-epic", iso(2)))


if __name__ == "__main__":
    unittest.main()
