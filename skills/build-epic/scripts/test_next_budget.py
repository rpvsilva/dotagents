"""Tests for `next.py` and a run's budget: the lines held back while it winds down, the end line, the stops, and how
often the spend is measured. The spend comes from a stub `budget.py check` that answers from `<run>/stub.json`, never
from real logs."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import next as nxt  # noqa: E402
from steplib import budget, runfolder  # noqa: E402
from testkit import Kit  # noqa: E402

REPO = HERE.parents[2]
WARNING = "Budget: $22.6 of $25 spent (90%). No new subagent or remote run starts; those running finish."
STUB = '''import json, sys
from pathlib import Path
run = Path(sys.argv[2])
with open(run.parent / "measures.txt", "a") as f:
    f.write("check\\n")
want = json.loads((run / "stub.json").read_text())
record = json.loads((run / "budget.json").read_text())
record["phase"] = want["phase"]
(run / "budget.json").write_text(json.dumps(record))
print(want.get("line") or "OK budget " + want["phase"])
sys.exit(0)
'''


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def ticket(tt, status, blocked="none", pr=None):
    return (f"# Ticket {tt}\nStatus: {status}\nIssue: #{tt}\nBranch: feat/t{tt}\nBlocked by: {blocked}\n"
            + (f"PR: #{pr}\n" if pr else ""))


def task(ident, status, writes="a.py", blocked="none", extra=""):
    return (f"# {ident}: task {ident}\nStatus: {status}\nTicket: {ident[:2]}\nBlocked by: {blocked}\n"
            f"Writes: {writes}\n{extra}\n## Acceptance criteria\n- works\n")


def record(phase="open", **extra):
    base = {"schema": "skill-budget/v1", "skill": "build-epic", "repo": "/r", "cwd": "/r", "tool": "claude",
            "budget_usd": 25, "warn_at": 0.9, "source": "flag", "enforced": True, "why": None, "phase": phase,
            "stretches": [], "remote": {}, "spent_usd": 1, "estimated": False, "unpriced": [], "warnings": [],
            "stops": []}
    return json.dumps({**base, **extra})


class BudgetRun(unittest.TestCase):
    """A planned and approved run in a throwaway folder, its budget record stubbed."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.tmp)]))
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        subprocess.run(["git", "-C", str(self.repo), "init", "-q", "-b", "main"], check=True)
        self.run_dir = run = self.tmp / "run"
        write(run / "run.md", f"# Run\nRepo: {self.repo}\nDefault: main\nRemote: none\nIdentity: login\n")
        write(run / "decisions.md", "# Decisions\nbase: main\nci: off\nmerge_identity: app\n"
              "review_before_agent_merge: no\ntest_command: true\nparallel: 2\napproved: yes\n")
        write(run / "spec.md", "# Spec\n")
        write(run / "areas.md", "# Areas\n\nno exploration needed\n")
        write(run / "map.md", "# Map\n")
        stub = write(self.tmp / "stub_budget.py", STUB)
        patch = mock.patch.object(budget, "SHARED", stub)
        patch.start()
        self.addCleanup(patch.stop)
        home = mock.patch.dict(os.environ, {"HOME": str(self.tmp / "home")})
        home.start()
        self.addCleanup(home.stop)
        self.clock = [0.0]

    def phase(self, phase, line=None):
        write(self.run_dir / "stub.json", json.dumps({"phase": phase, "line": line}))
        (self.run_dir / "budget.json").write_text(record("open"), encoding="utf-8")

    def measures(self):
        path = self.tmp / "measures.txt"
        return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0

    def put(self, *files):
        for name, text in files:
            write(self.run_dir / name, text)

    def lines(self, *flags):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(nxt.main([str(self.run_dir), *flags]), 0)
        return [ln.split("  (")[0] for ln in buf.getvalue().splitlines()]


class WindingTest(BudgetRun):
    def building(self):
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tickets/02-b.md", ticket("02", "ready")),
                 ("tickets/03-c.md", ticket("03", "ready", blocked="01")),
                 ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py", extra="Finished: abc1234\n")),
                 ("tasks/01-02-y.md", task("01-02", "ready", "y.py")),
                 ("tasks/02-01-z.md", task("02-01", "ready", "z.py")))

    def test_open_phase_prints_every_line_as_with_no_budget(self):
        self.building()
        plain = self.lines()
        self.phase("open")
        self.assertEqual(self.lines(), plain)
        self.assertTrue({"merge 01-01", "start 02", "dispatch 01-02"} <= set(plain), plain)

    def test_winding_drops_start_and_dispatch_but_keeps_merge_and_wait(self):
        self.building()
        self.phase("winding")
        self.assertEqual(self.lines(), ["merge 01-01", "wait 03 on ticket 01"])

    def test_winding_keeps_ship_open_post_triage_and_merge_but_not_review(self):
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "done", "x.py")))
        self.phase("winding")
        self.assertEqual(self.lines(), ["ship 01 open"])
        write(self.run_dir / "tickets" / "01-a.md", ticket("01", "building", pr=7))
        self.assertEqual(self.lines(), ["report run budget"])  # `ship 01 review` is held back, nothing else left
        write(self.run_dir / "logs" / "PR7-review.json", json.dumps({"commit_id": "abc1234"}))
        with mock.patch.object(nxt, "git", return_value="abc1234ffff"):
            self.assertEqual(self.lines(), ["ship 01 triage pr=7 head=abc1234"])

    def test_winding_drops_review_of_a_high_tier_task(self):
        self.put(("tickets/01-a.md", ticket("01", "building")),
                 ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py", extra="Finished: abc\nTier: high\n")))
        self.phase("open")
        with mock.patch.object(nxt, "git", return_value="abc1234"):
            self.assertEqual(self.lines(), ["review 01-01"])
            self.phase("winding")
            self.assertEqual(self.lines(), ["report run budget"])

    def test_spent_keeps_only_finish_ship_post_and_wait(self):
        self.building()
        self.put(("tasks/01-03-w.md", task("01-03", "in-progress", "w.py")),
                 ("reports/01-03.json", json.dumps({"status": "done"})),
                 ("tasks/01-04-v.md", task("01-04", "in-progress", "v.py")))
        os.utime(self.run_dir / "reports" / "01-03.json", (time.time() + 5, time.time() + 5))
        self.phase("winding")
        self.assertEqual(self.lines(), ["finish 01-03", "merge 01-01", "wait 01-04 implementer", "wait 03 on ticket 01"])
        self.phase("spent")
        self.assertEqual(self.lines(), ["finish 01-03", "wait 01-04 implementer", "wait 03 on ticket 01"])

    def test_stopped_is_treated_as_spent(self):
        self.building()
        self.phase("stopped")
        self.assertEqual(self.lines(), ["report run budget"])

    def test_a_planner_or_explorer_already_running_shows_as_a_wait_line(self):
        write(self.run_dir / "decisions.md", "# Decisions\nbase: main\nmerge_identity: app\n"
              "review_before_agent_merge: no\n")
        self.run_dir.joinpath("spec.md").unlink()
        self.phase("winding")
        self.assertEqual(self.lines(), ["report run budget"])
        self.put(("prompts/plan-A.md", "prompt"))
        self.assertEqual(self.lines(), ["wait plan-A planner"])
        self.put(("reports/plan-A.json", "{}"))
        self.assertEqual(self.lines(), ["report run budget"])
        self.put(("spec.md", "# Spec\n"), ("areas.md", "# Areas\n\n## api\n\n## cli\n"), ("prompts/explore-api.md", "p"))
        self.assertEqual(self.lines(), ["wait explore-api explorer"])  # `explore cli` is held back
        self.put(("notes/api.md", "n"), ("notes/cli.md", "n"))
        self.run_dir.joinpath("map.md").unlink()
        self.put(("prompts/plan-B.md", "p"))
        self.assertEqual(self.lines(), ["wait plan-B planner"])

    def test_a_planned_run_not_yet_approved_ends_when_winding(self):
        self.put(("tickets/01-a.md", ticket("01", "ready")), ("tasks/01-01-x.md", task("01-01", "ready")))
        write(self.run_dir / "decisions.md", "# Decisions\nbase: main\nmerge_identity: app\n"
              "review_before_agent_merge: no\n")
        self.phase("winding")
        self.assertEqual(self.lines(), ["report run budget"])  # `plan B` / setup / approve start nothing more

    def test_a_ticket_waiting_on_a_human_or_a_ticket_does_not_keep_the_run_open(self):
        self.put(("tickets/01-a.md", ticket("01", "in-review", pr=5)), ("tickets/02-b.md", ticket("02", "ready", "01")),
                 ("tasks/02-01-z.md", task("02-01", "ready")), ("tickets/03-c.md", ticket("03", "ready")),
                 ("tasks/03-01-q.md", task("03-01", "ready", "q.py")))
        self.phase("winding")
        self.assertEqual(self.lines(), ["report run budget"])

    def test_all_work_finished_anyway_ends_as_a_clean_run(self):
        self.put(("tickets/01-a.md", ticket("01", "merged")), ("tasks/01-01-x.md", task("01-01", "done")))
        self.phase("winding")
        self.assertEqual(self.lines(), ["clean run", "report run"])

    def test_the_report_line_carries_its_instruction(self):
        self.building()
        self.phase("spent")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            nxt.main([str(self.run_dir)])
        self.assertIn("budget.py close <run> budget", buf.getvalue())

    def test_a_task_marked_held_gives_no_finish_merge_or_wait_line_while_the_budget_holds(self):
        self.put(("tickets/01-a.md", ticket("01", "building")),
                 ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py", extra="Finished: abc1234\nHeld: budget\n")),
                 ("tasks/01-02-y.md", task("01-02", "in-progress", "y.py", extra="Held: budget\n")))
        self.phase("open")
        self.assertEqual(self.lines(), ["merge 01-01", "wait 01-02 implementer"])
        self.phase("winding")
        self.assertEqual(self.lines(), ["report run budget"])
        self.phase("spent")
        self.assertEqual(self.lines(), ["report run budget"])

    def test_wait_returns_at_once_on_the_report_line(self):
        self.building()
        self.put(("remote/01-02.pid", f"{os.getpid()}\n"))  # a run in flight, though the lines left are not waits
        self.phase("spent")
        write(self.run_dir / "tasks" / "01-01-x.md", task("01-01", "ready", "x.py"))
        write(self.run_dir / "tickets" / "03-c.md", ticket("03", "ready", blocked="01"))
        started, out = time.monotonic(), []
        with mock.patch.object(nxt.time, "sleep", side_effect=AssertionError("waited")):
            nxt.wait(self.run_dir, False, out, timeout=30)
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(out, [])


class WarningTest(BudgetRun):
    def test_the_warning_line_prints_once_before_the_rest(self):
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "ready")))
        write(self.run_dir / "stub.json", json.dumps({"phase": "winding", "line": WARNING}))
        (self.run_dir / "budget.json").write_text(record("open"), encoding="utf-8")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            nxt.main([str(self.run_dir)])
        self.assertEqual(buf.getvalue().splitlines()[0], WARNING)
        self.assertEqual(buf.getvalue().count("Budget:"), 1)

    def test_a_run_with_no_budget_writes_no_file_and_measures_nothing(self):
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "ready")))
        before = sorted(p.name for p in self.run_dir.rglob("*"))
        self.assertEqual(self.lines(), ["dispatch 01-01"])
        self.assertEqual(sorted(p.name for p in self.run_dir.rglob("*")), before)
        self.assertEqual(self.measures(), 0)


class MeasureTest(BudgetRun):
    def gate(self):
        self.phase("open")
        return budget.Gate(self.run_dir, clock=lambda: self.clock[0])

    def test_it_measures_at_most_once_every_30_seconds(self):
        gate = self.gate()
        for t in (0, 5, 29):
            self.clock[0] = t
            gate.phase()
        self.assertEqual(self.measures(), 1)
        self.clock[0] = 30
        gate.phase()
        self.assertEqual(self.measures(), 2)

    def test_it_always_measures_before_a_start(self):
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "ready")))
        gate = self.gate()
        self.clock[0] = 0
        gate.phase()
        self.clock[0] = 10
        self.assertEqual(nxt.actions(self.run_dir, nxt.decisions.load(self.run_dir), 2, gate), ["dispatch 01-01  (build.md)"])
        self.assertEqual(self.measures(), 2)  # the line starts something: measured again, 10 s on

    def test_a_start_the_spend_has_since_closed_is_not_printed(self):
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "ready")))
        gate = self.gate()
        gate.phase()
        write(self.run_dir / "stub.json", json.dumps({"phase": "winding"}))
        self.clock[0] = 10
        self.assertEqual(nxt.actions(self.run_dir, nxt.decisions.load(self.run_dir), 2, gate), ["report run budget  (finish.md)"])

    def test_a_check_that_fails_leaves_the_phase_as_recorded(self):
        gate = self.gate()
        with mock.patch.object(budget, "SHARED", self.tmp / "missing.py"):
            self.assertEqual(gate.phase(), budget.OPEN)


class RemoteTest(BudgetRun):
    def stub_remote_agent(self):
        bin_dir = self.tmp / "home" / ".agents" / "bin"
        write(bin_dir / "remote-agent", f"#!/bin/sh\nprintf '%s\\n' \"$@\" > {self.tmp}/argv.txt\n")
        (bin_dir / "remote-agent").chmod(0o755)

    def started_args(self, ident):
        nxt.start_remote(self.run_dir, ident, ["--name", ident, "@p.md", str(self.tmp)], cwd=self.tmp)
        exit_file = self.run_dir / "remote" / f"{ident}.exit"
        for _ in range(100):
            if exit_file.exists():
                break
            time.sleep(0.05)
        return (self.tmp / "argv.txt").read_text(encoding="utf-8").splitlines()

    def test_start_remote_passes_for_run_when_the_run_has_a_record_and_not_otherwise(self):
        self.stub_remote_agent()
        self.assertEqual(self.started_args("01-01"), ["--name", "01-01", "@p.md", str(self.tmp)])
        self.phase("open")
        self.assertEqual(self.started_args("01-02")[:2], ["--for-run", str(self.run_dir)])

    REFUSAL = "[x] remote-agent: held: budget warning, $22.6 of $25 (/tmp/run)\n"

    def git(self, *args, cwd=None):
        return subprocess.run(["git", "-C", str(cwd or self.repo), "-c", "user.name=T", "-c", "user.email=t@e", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    def refused(self, task_extra="", log=None, code="1"):
        """Task 01-01 in-progress with a real worktree on `task/t01/01`, its remote run ended with `code`."""
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        self.git("branch", "feat/t01")
        wt = self.run_dir / "worktrees" / "01-01"
        self.git("worktree", "add", "-q", "-b", "task/t01/01", str(wt), "feat/t01")
        self.put(("tickets/01-a.md", ticket("01", "building")),
                 ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py", extra=task_extra)),
                 ("remote/01-01.pid", "99999999\n"), ("remote/01-01.exit", code + "\n"),
                 ("remote/01-01.log", self.REFUSAL if log is None else log))
        out = []
        nxt.collect(self.run_dir, out)
        return out, wt

    def status(self):
        return runfolder.get(runfolder.task_file(self.run_dir, "01-01"), "Status")

    def test_a_first_start_refused_by_the_budget_goes_back_to_ready_with_its_worktree_removed(self):
        out, wt = self.refused()
        self.assertEqual(out, ["OK 01-01 ready held: budget"])
        self.assertEqual(self.status(), "ready")
        self.assertFalse(wt.exists())
        self.assertFalse((self.run_dir / "remote" / "01-01.pid").exists())

    def test_a_reissue_refused_by_the_budget_keeps_the_uncommitted_work(self):
        wt = self.run_dir / "worktrees" / "01-01"
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        self.git("branch", "feat/t01")
        self.git("worktree", "add", "-q", "-b", "task/t01/01", str(wt), "feat/t01")
        write(wt / "x.py", "work\n")
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py")),
                 ("remote/01-01.pid", "99999999\n"), ("remote/01-01.exit", "1\n"), ("remote/01-01.log", self.REFUSAL))
        out = []
        nxt.collect(self.run_dir, out)
        self.assertEqual((wt / "x.py").read_text(encoding="utf-8"), "work\n")
        self.assertEqual(self.status(), "in-progress")
        self.assertEqual(runfolder.get(runfolder.task_file(self.run_dir, "01-01"), "Held"), "budget")

    def test_a_finished_task_sent_back_and_refused_keeps_its_commits_and_status(self):
        wt = self.run_dir / "worktrees" / "01-01"
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        self.git("branch", "feat/t01")
        self.git("worktree", "add", "-q", "-b", "task/t01/01", str(wt), "feat/t01")
        write(wt / "x.py", "done\n")
        self.git("add", "x.py", cwd=wt)
        self.git("commit", "-qm", "work", cwd=wt)
        tip = self.git("rev-parse", "task/t01/01")
        self.put(("tickets/01-a.md", ticket("01", "building")),
                 ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py", extra="Finished: 2026-01-01T00:00:00Z\n")),
                 ("remote/01-01.pid", "99999999\n"), ("remote/01-01.exit", "1\n"), ("remote/01-01.log", self.REFUSAL))
        nxt.collect(self.run_dir, [])
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.git("rev-parse", "task/t01/01"), tip)
        self.assertEqual(self.status(), "in-progress")
        self.assertEqual(runfolder.get(runfolder.task_file(self.run_dir, "01-01"), "Held"), "budget")

    def test_commits_the_ticket_branch_lacks_keep_the_task_even_with_no_finished_line(self):
        wt = self.run_dir / "worktrees" / "01-01"
        self.git("commit", "-q", "--allow-empty", "-m", "first")
        self.git("branch", "feat/t01")
        self.git("worktree", "add", "-q", "-b", "task/t01/01", str(wt), "feat/t01")
        self.git("commit", "-q", "--allow-empty", "-m", "work", cwd=wt)
        self.put(("tickets/01-a.md", ticket("01", "building")), ("tasks/01-01-x.md", task("01-01", "in-progress", "x.py")),
                 ("remote/01-01.pid", "99999999\n"), ("remote/01-01.exit", "1\n"), ("remote/01-01.log", self.REFUSAL))
        nxt.collect(self.run_dir, [])
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.status(), "in-progress")

    def test_an_agents_own_progress_line_naming_the_refusal_is_not_a_refusal(self):
        log = '[x]   \u2192 Bash grep -rn "held: budget" scripts\n'
        out, wt = self.refused(log=log)
        self.assertTrue(out[0].startswith("FAIL 01-01 remote-exit 1"))
        self.assertTrue(wt.is_dir())
        self.assertEqual(self.status(), "in-progress")

    def test_a_log_that_shows_the_run_started_is_not_a_refusal(self):
        out, wt = self.refused(log="remote-agent: claimed pod\n" + self.REFUSAL)
        self.assertTrue(out[0].startswith("FAIL 01-01 remote-exit 1"))
        self.assertTrue(wt.is_dir())


class StartTest(unittest.TestCase):
    """The `budget run` line, with the Setting read through the real `settings` command."""

    def setUp(self):
        self.kit = kit = Kit()
        self.addCleanup(kit.close)
        kit.make_origin()
        kit.init_run()
        (kit.home / ".agents" / "bin").mkdir(parents=True)
        (kit.home / ".agents" / "bin" / "settings").symlink_to(REPO / "scripts" / "settings.sh")
        self.run = run = kit.run_dir
        for d in ("tickets", "tasks", "reports"):
            (run / d).mkdir(exist_ok=True)
        write(run / "spec.md", "# Spec\n")
        write(run / "areas.md", "# Areas\n\nno exploration needed\n")
        write(run / "map.md", "# Map\n")
        write(run / "tickets" / "01-a.md", ticket("01", "ready"))
        write(run / "tasks" / "01-01-x.md", task("01-01", "ready", "x.txt"))
        write(run / "decisions.md", "# Decisions\nbase: main\nci: off\nmerge_identity: app\n"
              "review_before_agent_merge: no\ntest_command: true\ncaps: 1500 300\nparallel: 2\napproved: yes\n")

    def next(self, *args, **env):
        p = subprocess.run([sys.executable, "-I", str(HERE / "next.py"), str(self.run), *args], capture_output=True,
                           text=True, env={**self.kit.env, **env})
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return [ln.split("  (")[0] for ln in p.stdout.splitlines()]

    def test_a_set_budget_with_no_record_prints_budget_run_alone_and_starts_nothing(self):
        env = {"DOTAGENTS_BUDGET_USD": "5"}
        self.assertEqual(self.next(**env), ["budget run"])
        self.assertEqual(self.next("--go", **env), ["budget run"])
        self.assertIn("Status: ready", (self.run / "tickets" / "01-a.md").read_text(encoding="utf-8"))
        self.assertFalse((self.run / "budget.json").exists())

    def test_it_comes_before_the_plan_is_approved_too(self):
        path = self.run / "decisions.md"
        path.write_text(path.read_text(encoding="utf-8").replace("approved: yes\n", ""), encoding="utf-8")
        self.assertEqual(self.next(DOTAGENTS_BUDGET_USD="5"), ["budget run"])
        (self.run / "run.md").unlink()
        self.assertEqual(self.next(DOTAGENTS_BUDGET_USD="5"), ["budget run"])

    def test_with_a_record_the_line_is_gone(self):
        (self.run / "budget.json").write_text(record("open", enforced=False), encoding="utf-8")
        self.assertEqual(self.next(DOTAGENTS_BUDGET_USD="5"), ["start 01"])

    def test_a_bad_budget_usd_prints_a_fail_line_with_the_settings_message(self):
        lines = self.next(DOTAGENTS_BUDGET_USD="abc")
        self.assertEqual(lines, ['FAIL run budget: settings: DOTAGENTS_BUDGET_USD: "abc" is not a number over 0'])
        self.assertEqual(self.next("--go", DOTAGENTS_BUDGET_USD="abc"), lines)

    def test_with_no_budget_the_run_folder_gets_no_new_file(self):
        before = sorted(p.name for p in self.run.rglob("*"))
        self.assertEqual(self.next(), ["start 01"])
        self.assertEqual(sorted(p.name for p in self.run.rglob("*")), before)


def output(writes):
    return {"status": "done", "why": "", "commit": "", "files": [writes],
            "tests": [{"name": "t", "criterion": "works", "broke": "removed it"}],
            "suites": [{"command": "true", "baseline_s": 0.1, "final_s": 0.1, "passed": True}], "followups": []}


class GoBudgetTest(StartTest):
    """`--go` and `--returned` on a run that has started, with the record stubbed."""

    def setUp(self):
        super().setUp()
        write(self.run / "tasks" / "01-02-y.md", task("01-02", "ready", "y.txt"))
        write(self.run / "map.md", "# Map\n\n## Checks\n\n```\ntrue\n```\n\n## Lanes\n- 01\n")
        stub = write(self.run.parent / "stub_budget.py", STUB)
        for patch in (mock.patch.object(budget, "SHARED", stub), mock.patch.dict(os.environ, self.kit.env)):
            patch.start()
            self.addCleanup(patch.stop)
        self.kit.answer("api-user", out="rui\n")

    def stub(self, phase):
        write(self.run / "stub.json", json.dumps({"phase": phase}))
        if not (self.run / "budget.json").exists():
            (self.run / "budget.json").write_text(record("open"), encoding="utf-8")

    def call(self, *flags, message=""):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf), mock.patch.object(sys, "stdin", io.StringIO(message)):
            self.assertEqual(nxt.main([str(self.run), *flags]), 0)
        return [ln.split("  (")[0] for ln in buf.getvalue().splitlines()]

    def implement(self, ident, name):
        wt = self.run / "worktrees" / ident
        (wt / name).write_text("done\n", encoding="utf-8")
        self.kit.git("add", ".", cwd=wt)
        self.kit.git("commit", "-qm", f"feat: {name}", cwd=wt)
        out = self.run / "reports" / f"{ident}.json"
        out.write_text(json.dumps(output(name)), encoding="utf-8")
        return json.dumps({"status": "done", "output": str(out)})

    def test_go_while_winding_starts_no_ticket_and_prints_no_agent_line(self):
        self.stub("winding")
        lines = self.call("--go")
        self.assertEqual(lines, ["report run budget"])
        self.assertIn("Status: ready", (self.run / "tickets" / "01-a.md").read_text(encoding="utf-8"))
        self.assertFalse((self.run / "worktrees").exists() and list((self.run / "worktrees").iterdir()))

    def test_returned_while_winding_records_finishes_and_merges_and_dispatches_nothing_new(self):
        self.call("--go")
        message = self.implement("01-01", "x.txt")
        self.stub("winding")
        lines = self.call("--returned", "01-01", message=message)
        self.assertEqual(lines[0], "OK 01-01 done")
        self.assertTrue(any(ln.startswith("OK 01-01 done suites=") for ln in lines), lines)
        self.assertFalse([ln for ln in lines if ln.startswith(("agent ", "remote ", "dispatch "))], lines)
        self.assertIn("wait 01-02 implementer", lines)

    def test_returned_once_spent_records_and_finishes_but_runs_no_checks_and_merges_nothing(self):
        self.call("--go")
        message = self.implement("01-01", "x.txt")
        self.stub("spent")
        lines = self.call("--returned", "01-01", message=message)
        self.assertEqual(lines[0], "OK 01-01 done")
        self.assertTrue(lines[1].startswith("OK 01-01 committed"), lines)
        self.assertFalse([ln for ln in lines if "suites=" in ln or ln.startswith(("merge ", "agent "))], lines)
        self.assertIn("Status: in-progress", (self.run / "tasks" / "01-01-x.md").read_text(encoding="utf-8"))

    def test_a_returned_run_whose_prompt_the_budget_refuses_is_held(self):
        self.call("--go")
        message = self.implement("01-01", "x.txt")
        self.run.joinpath("reports", "01-01.json").write_text("{}", encoding="utf-8")  # breaks the brief
        self.stub("winding")
        lines = self.call("--returned", "01-01", message=message)
        self.assertTrue(any("brief-violation" in ln for ln in lines), lines)
        self.assertTrue(any(ln.startswith("FAIL 01-01 budget") for ln in lines), lines)
        self.assertIn("Held: budget", (self.run / "tasks" / "01-01-x.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
