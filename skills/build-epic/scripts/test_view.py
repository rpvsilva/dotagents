"""Tests for `view.py`: what the human reads (the plan, a stuck task, the report) rendered from the run folder."""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
VIEW = HERE / "view.py"


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ViewTest(unittest.TestCase):
    def setUp(self):
        self.run_dir = run = Path(tempfile.mkdtemp()).resolve() / "run"
        write(run / "tickets" / "01-notes.md", "# TT: Notes\nStatus: ready\nIssue: #404\nBlocked by: none\n")
        write(run / "tickets" / "02-snooze.md",
              "# TT: Snooze\nStatus: claimed\nIssue: #405\nBlocked by: 01\nClaimed by: someone\n")
        write(run / "tasks" / "01-01-note.md", "# 01-01: todo note\nStatus: blocked\nTicket: 01\nBlocked by: none\n"
              "Writes: a.py\nTier: high\n\n## Check\nGAP: run it by hand\n")
        write(run / "spec.md", "# Spec\n\n## Open questions\n1. Max length? Assumed: 1000.\n")
        write(run / "map.md", "# Map\n\n## Gaps\n- help text untested\n\n## Lanes\n- Lane 1: 01 -> 02\n")

    def view(self, *args):
        p = subprocess.run([sys.executable, "-I", str(VIEW), str(self.run_dir), *args], capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout

    def test_the_plan_shows_tickets_tasks_lanes_gaps_and_questions_from_the_files(self):
        text = self.view("plan")
        self.assertIn("- **01** Notes (#404); blocked by: none", text)
        self.assertIn("claimed by someone", text)
        self.assertIn("  - 01-01 todo note; blocked by: none; tier: high; check: GAP: run it by hand", text)
        self.assertIn("## Lanes\n\n- Lane 1: 01 -> 02", text)
        self.assertIn("- 01-01: GAP: run it by hand\n- help text untested", text)
        self.assertIn("1. Max length? Assumed: 1000.", text)
        self.assertIn(f"Spec: {self.run_dir.resolve() / 'spec.md'}", text)

    def test_a_stuck_task_is_rendered_never_raw(self):
        write(self.run_dir / "reports" / "01-01.json", json.dumps({
            "status": "blocked", "why": "the store has no ids", "commit": "", "files": [], "tests": [],
            "suites": [], "followups": []}))
        text = self.view("task", "01-01")
        self.assertIn("Status: blocked: the store has no ids", text)
        self.assertNotIn('"status"', text)
        write(self.run_dir / "reports" / "01-01.json", "status: blocked\nwhy: x\n")
        self.assertIn("No valid output at", self.view("task", "01-01"))

    def test_the_report_gathers_waits_and_every_follow_up(self):
        write(self.run_dir / "reports" / "01-01.json", json.dumps({
            "status": "done", "commit": "abc1234", "files": [], "tests": [], "suites": [],
            "followups": [{"severity": "should-fix", "kind": "owner-doc", "path": "AGENTS.md", "item": "Checks",
                           "claim": "name the suite", "patch": "+x"}]}))
        write(self.run_dir / "reviews" / "7-abc1234.json", json.dumps({
            "status": "done", "mode": "ticket", "findings": [], "checked": "all", "process": [],
            "followups": [{"severity": "nit", "kind": "interaction", "path": "b.py", "line": 3, "claim": "flag"}]}))
        text = self.view("report")
        self.assertIn("- ticket 02 claimed by someone", text)
        self.assertIn("### reports/01-01.json\n- should-fix owner-doc AGENTS.md#Checks: name the suite\n```diff\n+x\n```",
                      text)
        self.assertIn("### reviews/7-abc1234.json\n- nit interaction b.py:3: flag", text)


    # Budget

    def record(self, phase="stopped", **extra):
        write(self.run_dir / "budget.json", json.dumps({
            "schema": "skill-budget/v1", "skill": "build-epic", "repo": "/r", "cwd": "/r", "tool": "claude",
            "budget_usd": 25, "warn_at": 0.9, "source": "flag", "enforced": True, "why": None, "phase": phase,
            "stretches": [], "remote": {}, "spent_usd": 26.5, "estimated": False, "unpriced": [], "warnings": [],
            "stops": [{"at": "t", "reason": "budget", "spent_usd": 26.5, "budget_usd": 25}], **extra}))

    def test_a_report_without_a_budget_record_is_as_before(self):
        text = self.view("report")
        self.assertNotIn("## Budget", text)
        self.assertNotIn("## Done", text)
        self.assertTrue(text.startswith("# Run report\n\n"), text)

    def test_a_report_of_a_budget_stop_opens_with_the_budget_block_then_done_and_left(self):
        write(self.run_dir / "tickets" / "01-notes.md", "# TT: Notes\nStatus: merged\nIssue: #404\nBlocked by: none\n")
        write(self.run_dir / "tasks" / "01-01-note.md", "# 01-01: todo note\nStatus: done\nTicket: 01\nBlocked by: none\n")
        write(self.run_dir / "tasks" / "02-01-more.md",
              "# 02-01: more\nStatus: in-progress\nTicket: 02\nBlocked by: none\nHeld: budget\n")
        write(self.run_dir / "tickets" / "02-snooze.md",
              "# TT: Snooze\nStatus: building\nIssue: #405\nBlocked by: 01\nBranch: feat/s\n")
        self.record()
        shown = subprocess.run([sys.executable, "-I", str(HERE.parents[1] / "_shared" / "budget.py"), "show",
                                str(self.run_dir)], capture_output=True, text=True).stdout.rstrip()
        self.assertIn("Budget: stopped, reason: budget", shown)
        text = self.view("report")
        self.assertTrue(text.startswith("# Run report\n\n## Budget\n\n" + shown + "\n\n## Done\n"), text)
        done, left = text.split("## Done")[1].split("## Left")
        self.assertIn("- ticket 01 merged: Notes", done)
        self.assertIn("  - task 01-01 done", done)
        self.assertIn("- ticket 02 building, next: tasks 02-01: Snooze", left)
        self.assertIn("  - task 02-01 in-progress (held: budget)", left)
        self.assertLess(text.index("## Left"), re.search(r"^01 +merged", text, re.M).start())  # the table follows

    def test_a_task_held_for_a_reissue_shows_as_waiting_to_be_started_again(self):
        write(self.run_dir / "tasks" / "02-01-more.md",
              "# 02-01: more\nStatus: in-progress\nTicket: 02\nBlocked by: none\nHeld: reissue\n")
        self.record()
        self.assertIn("  - task 02-01 in-progress (waiting to be started again)", self.view("report"))

    def test_a_report_before_the_plan_exists_names_the_setup_step_it_stopped_at(self):
        run = Path(tempfile.mkdtemp()).resolve() / "run"
        write(run / "run.md", "# Run\nRepo: /r\nDefault: main\n")
        self.run_dir = run
        self.record(spent_usd=26)
        text = self.view("report")
        self.assertIn("## Budget\n\nBudget: stopped, reason: budget\nSpent: $26.00 of $25.00 (104%), final", text)
        self.assertIn("## Done\n\n- nothing yet", text)
        self.assertIn("## Left\n\n- the plan: stopped at `rules run`", text)
        write(run / "decisions.md", "# D\nmerge_identity: app\nreview_before_agent_merge: no\n")
        self.assertIn("- the plan: stopped at `plan A`", self.view("report"))

    def test_a_run_with_the_budget_off_in_its_record_adds_one_budget_line(self):
        self.record(phase="open", budget_usd=None)
        text = self.view("report")
        self.assertIn("## Budget\n\nBudget: off for this run", text)


if __name__ == "__main__":
    unittest.main()
