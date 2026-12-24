"""Tests for the Cursor extractor, on hand-written Cursor agent transcripts in a throwaway projects folder."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "extract.py"
SESSION = "5f0c9a1e-1111-4a2b-9c3d-0e1f2a3b4c5d"
END = 1797242400  # 2026-12-14T10:00:00Z
PRICING = HERE.parents[2] / "skills" / "telemetry" / "pricing.json"


def user(text):
    return {"role": "user", "message": {"content": [{"type": "text", "text": text}]}}


def assistant(*calls, text="ok"):
    return {"role": "assistant", "message": {"content": [{"type": "text", "text": text}] + [
        {"type": "tool_use", "name": name, "input": given} for name, given in calls]}}


ENDED = {"type": "turn_ended", "status": "success"}


class CursorExtractTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def transcript(self, lines, subagents=()):
        folder = self.tmp / "agent-transcripts" / SESSION
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{SESSION}.jsonl"
        path.write_text("".join(json.dumps(x) + "\n" for x in lines))
        for name, sub in subagents:
            (folder / "subagents").mkdir(exist_ok=True)
            (folder / "subagents" / f"{name}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in sub))
        os.utime(path, (END, END))
        return path

    def run_extract(self, path, *extra):
        out = subprocess.run([sys.executable, "-I", str(SCRIPT), "--session", str(path), "--whole",
                              "--cwd", str(self.tmp), *extra], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_tools_turns_and_names_map_to_claudes(self):
        path = self.transcript([
            user("<user_query>\nfix it\n</user_query>"),
            assistant(("Shell", {"command": "ls"}), ("Read", {"path": "/w/a.py"})),
            assistant(("StrReplace", {"path": "/w/a.py", "old_string": "a", "new_string": "b"}),
                      ("Write", {"path": "/w/b.py", "contents": "x"}), ("Delete", {"path": "/w/c.py"})),
            assistant(text="done"),
            ENDED,
        ])
        run = self.run_extract(path, "--model", "claude-4.6-sonnet")
        span = run["spans"][0]
        self.assertEqual(run["tool"], "cursor")
        self.assertEqual(run["sessionId"], SESSION)
        self.assertEqual(span["turns"], 3)
        self.assertEqual(span["tools"], {"Bash": 1, "Read": 1, "Edit": 1, "Write": 2})
        self.assertEqual(run["humanMessages"], 0)

    def test_no_tokens_and_an_unpriced_model_leave_cost_unknown(self):
        run = self.run_extract(self.transcript([user("hi"), assistant()]), "--model", "claude-sonnet-4-6")
        span = run["spans"][0]
        self.assertEqual(list(span["tokensByModel"]), ["cursor:claude-sonnet-4-6"])
        self.assertEqual(set(span["tokensByModel"]["cursor:claude-sonnet-4-6"].values()), {0})
        priced = json.loads(PRICING.read_text())["models"]
        self.assertNotIn("cursor:claude-sonnet-4-6", priced)
        self.assertFalse(any(m.startswith("cursor:") for m in priced))
        self.assertEqual(list(self.run_extract(self.transcript([user("hi"), assistant()]))["spans"][0]["tokensByModel"]),
                         ["cursor:unknown"])

    def test_the_session_ends_at_the_last_write_and_lasts_duration_ms(self):
        path = self.transcript([user("hi"), assistant(("Shell", {"command": "ls"})), assistant(), ENDED])
        run = self.run_extract(path, "--duration-ms", "120000", "--cursor-version", "2026.03.30")
        self.assertEqual(run["end"][:19], "2026-12-14T10:00:00")
        self.assertEqual(run["start"][:19], "2026-12-14T09:58:00")
        self.assertEqual(run["wallClockSeconds"], 120)
        self.assertEqual(run["claudeVersions"], ["2026.03.30"])
        self.assertEqual(self.run_extract(path)["wallClockSeconds"], 0)

    def live(self, path, *args):
        out = subprocess.run([sys.executable, "-I", str(SCRIPT), "--session", str(path), "--cwd", str(self.tmp), *args],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_spend_says_there_are_no_token_counts(self):
        path = self.transcript([user("hi"), assistant()], subagents=[("a1", [user("explore"), assistant()])])
        self.assertEqual(self.live(path, "--spend"),
                         {"sessionId": SESSION, "tokens": False, "tokensByModel": {}, "subagents": []})

    def test_now_names_the_skill_whose_file_was_read(self):
        path = self.transcript([user("go"), assistant(("Read", {"path": "/u/.agents/skills/to-epic/SKILL.md"}))])
        found = self.live(path, "--now", "--skill", "to-epic")
        self.assertEqual((found["sessionId"], found["skill"], found["skillStart"]),
                         (SESSION, "to-epic", "2026-12-14T10:00:00.000Z"))

    def test_reading_a_skill_file_starts_that_skill(self):
        path = self.transcript([
            user("use 2 agents here"),
            assistant(("Read", {"path": "/home/u/.agents/skills/configure/SKILL.md"})),
            assistant(("Shell", {"command": "settings set shared max_parallel 2 --repo"})),
        ])
        names = [s["name"] for s in self.run_extract(path)["spans"]]
        self.assertIn("configure", names)

    def test_each_subagent_transcript_is_a_task_call_with_its_own_numbers(self):
        path = self.transcript([user("look around"), assistant()], subagents=[
            ("a1", [user("explore"), assistant(("Grep", {"pattern": "x"})), assistant()]),
            ("b2", [user("explore more"), assistant()]),
        ])
        span = self.run_extract(path)["spans"][0]
        self.assertEqual(span["tools"]["Task"], 2)
        self.assertEqual(sorted(s["turns"] for s in span["subagents"]), [1, 2])
        self.assertEqual(span["tools"]["Grep"], 1)


if __name__ == "__main__":
    unittest.main()
