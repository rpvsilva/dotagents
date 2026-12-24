"""Tests for `status.py` (the run at a glance) and `resume.py` (SKILL.md's resume rules in one call)."""
import json
import os
import shutil
import time
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from steplib import runfolder  # noqa: E402
from testkit import SCRIPTS, Kit, skip_without_zsh, zsh  # noqa: E402

STATUS = SCRIPTS / "status.py"
RESUME = SCRIPTS / "resume.py"

# `gh pr view <n>` answers `{"state": <answers/pr-<n>.state>, "headRefOid": ""}` (default OPEN). Every other call goes
# to the testkit stub.
PR_VIEW = r'''#!{python} -IS
import os, sys
d = os.environ["GH_STUB_DIR"]
args = sys.argv[1:]
if args[:2] != ["pr", "view"]:
    if os.name == "nt":  # Windows starts no `#!` script, and its os.execv returns before the child ends
        import subprocess
        sys.exit(subprocess.run([sys.executable, "-IS", {kit_gh!r}, *args]).returncode)
    os.execv(sys.executable, [sys.executable, "-IS", {kit_gh!r}, *args])
import json
with open(os.path.join(d, "gh.log"), "a", encoding="utf-8") as f:
    f.write(json.dumps(args) + "\n")
p = os.path.join(d, "answers", "pr-" + args[2] + ".state")
state = open(p, encoding="utf-8").read().strip() if os.path.exists(p) else "OPEN"
print(json.dumps({{"state": state, "headRefOid": ""}}))
'''


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def ticket(nn, title, status, branch, pr=None, blocked="none"):
    return (f"# {nn}: {title}\nStatus: {status}\nIssue: #4{nn[-1]}\nBranch: {branch}\nBlocked by: {blocked}\n"
            + (f"PR: {pr}\n" if pr else ""))


def task(tid, title, status, pr=None, blocked="none"):
    return (f"# {tid}: {title}\nStatus: {status}\nTicket: {tid.split('-')[0]}\nBlocked by: {blocked}\nWrites: x\n"
            + (f"PR: {pr}\n" if pr else ""))


class StatusTest(unittest.TestCase):
    def setUp(self):
        self.kit = Kit()
        self.addCleanup(self.kit.close)
        run = self.kit.run_dir
        write(run / "tickets" / "01-alpha.md", ticket("01", "Alpha things", "building", "feat/alpha",
                                                      pr="https://github.com/o/r/pull/12"))
        write(run / "tickets" / "02-beta.md", ticket("02", "Beta", "ready", "feat/beta", blocked="01"))
        write(run / "tasks" / "01-01-a.md", task("01-01", "First", "done", pr="https://github.com/o/r/pull/5"))
        write(run / "tasks" / "01-02-b.md", task("01-02", "Second", "in-progress", blocked="01"))
        write(run / "tasks" / "01-tests.md", "# 01-tests: tune Alpha things\nStatus: ready\nTicket: 01\n")
        write(run / "tasks" / "02-01-c.md", task("02-01", "Third", "ready", blocked="ticket 01"))

    def status(self, run=None):
        p = self.kit.step(STATUS, run or self.kit.run_dir)
        self.assertEqual(p.stderr, "")
        return p

    def test_prints_one_line_per_ticket_and_task_and_exits_0(self):
        p = self.status()
        self.assertEqual(p.returncode, 0, p.stdout)
        lines = p.stdout.splitlines()
        self.assertEqual([line.split()[0] for line in lines],
                         ["01", "01-01", "01-02", "01-tests", "02", "02-01"])

    def test_each_line_holds_status_pr_blockers_and_title(self):
        rows = {line.split()[0]: line.split() for line in self.status().stdout.splitlines()}
        self.assertEqual(rows["01"][1:4], ["building", "#12", "-"])
        self.assertEqual(rows["01-01"][1:4], ["done", "#5", "-"])
        self.assertEqual(rows["01-02"][1:4], ["in-progress", "-", "01"])
        self.assertEqual(rows["02"][1:4], ["ready", "-", "01"])
        self.assertEqual(rows["02-01"][1:4], ["ready", "-", "ticket-01"])
        self.assertIn("Alpha things", self.status().stdout.splitlines()[0])

    def test_reads_the_run_folder_only(self):
        self.status()
        self.assertEqual(self.kit.gh_calls(), [])

    def test_works_through_a_linked_run_path(self):
        p = self.status(self.kit.link(self.kit.run_dir, "run-link"))
        self.assertEqual(p.returncode, 0)
        self.assertEqual(len(p.stdout.splitlines()), 6)

    def test_a_missing_run_folder_is_one_fail_line(self):
        p = self.kit.step(STATUS, self.kit.tmp / "nope")
        self.assertEqual(p.returncode, 1)
        self.assertRegex(p.stdout, r"^FAIL run no-run-folder: .*nope\n$")


class ResumeTest(unittest.TestCase):
    """A run on a real origin: ticket 01 `building` on `feat/alpha`, ticket 02 `in-review`."""

    def setUp(self):
        self.kit = kit = Kit()
        self.addCleanup(kit.close)
        self.clone = clone = kit.make_origin()
        (kit.bin / "gh").rename(kit.bin / "gh-kit")
        write(kit.bin / "gh", PR_VIEW.format(python=sys.executable, kit_gh=str(kit.bin / "gh-kit"))).chmod(0o755)
        kit.branch_from_main("feat/alpha")
        kit.init_run()
        self.run_dir = kit.run_dir
        self.t01 = write(self.run_dir / "tickets" / "01-alpha.md", ticket("01", "Alpha", "building", "feat/alpha"))
        self.t02 = write(self.run_dir / "tickets" / "02-beta.md",
                         ticket("02", "Beta", "in-review", "feat/beta", pr="https://github.com/o/r/pull/20"))

    # Helpers

    def add_task(self, tid, status, worktree=True):
        path = write(self.run_dir / "tasks" / f"{tid}-x.md", task(tid, "Task", status))
        if worktree:
            wt = self.run_dir / "worktrees" / tid
            self.kit.git("worktree", "add", "-q", "-b", f"task/alpha/{tid.split('-')[1]}", str(wt),
                         "origin/feat/alpha", cwd=self.clone)
        return path

    def merged(self, pr):
        write(self.kit.answers / f"pr-{pr}.state", "MERGED\n")

    def resume(self, run=None):
        p = self.kit.step(RESUME, run or self.run_dir)
        self.assertEqual(p.stdout.count("\n"), 1, p.stdout + p.stderr)
        line = p.stdout.rstrip("\n")
        self.assertEqual(p.returncode, 0 if line.startswith("OK ") else 1, line)
        if "(log: " in line:
            self.assertTrue(Path(line.rsplit("(log: ", 1)[1][:-1]).is_file(), line)
        return line

    def branch_exists(self, name):
        return bool(self.kit.git("branch", "--list", name, cwd=self.clone))

    def status(self, path):
        return runfolder.get(path, "Status")

    # Tickets

    def test_an_in_review_ticket_whose_pr_merged_becomes_merged(self):
        self.merged(20)
        self.assertEqual(self.resume(), "OK run resumed 1 actions")
        self.assertEqual(self.status(self.t02), "merged")
        self.assertEqual(self.status(self.t01), "building")

    def test_an_in_review_ticket_whose_pr_is_open_stays_in_review(self):
        self.assertEqual(self.resume(), "OK run resumed 0 actions")
        self.assertEqual(self.status(self.t02), "in-review")

    # Tasks

    def finish(self, tid):
        """What `finish_task.py` leaves: a commit on the task branch and a `Finished:` header."""
        wt = self.run_dir / "worktrees" / tid
        write(wt / f"{tid}.txt", "work\n")
        self.kit.git("add", f"{tid}.txt", cwd=wt)
        self.kit.git("commit", "-qm", f"feat: {tid}", cwd=wt)
        runfolder.set_header(self.run_dir / "tasks" / f"{tid}-x.md", "Finished", "2026-11-13T10:00:00Z")
        return self.kit.git("rev-parse", "HEAD", cwd=wt)

    def land(self, head):
        """What `merge_task.py` leaves before it sets the task done: a merge commit of `head` on the local ticket
        branch."""
        clone = self.clone
        if not self.branch_exists("feat/alpha"):
            self.kit.git("branch", "--no-track", "feat/alpha", "origin/feat/alpha", cwd=clone)
        merged = self.kit.git("commit-tree", f"{head}^{{tree}}", "-p", "feat/alpha", "-p", head, "-m", "Merge task",
                              cwd=clone)
        self.kit.git("update-ref", "refs/heads/feat/alpha", merged, cwd=clone)
        return merged

    def test_an_unfinished_in_progress_task_goes_back_to_ready_without_worktree_and_branch(self):
        t = self.add_task("01-01", "in-progress")
        self.assertEqual(self.resume(), "OK run resumed 1 actions")
        self.assertEqual(self.status(t), "ready")
        self.assertFalse((self.run_dir / "worktrees" / "01-01").exists())
        self.assertFalse(self.branch_exists("task/alpha/01"))

    def test_an_in_progress_task_with_no_worktree_goes_back_to_ready(self):
        t = self.add_task("01-01", "in-progress", worktree=False)
        self.assertEqual(self.resume(), "OK run resumed 1 actions")
        self.assertEqual(self.status(t), "ready")

    def test_a_finished_task_not_yet_merged_is_left_for_merge(self):
        t = self.add_task("01-01", "in-progress")
        self.finish("01-01")
        self.assertEqual(self.resume(), "OK run resumed 0 actions")
        self.assertEqual(self.status(t), "in-progress")
        self.assertTrue((self.run_dir / "worktrees" / "01-01").is_dir())

    def test_a_task_already_merged_into_the_local_ticket_branch_becomes_done(self):
        t = self.add_task("01-01", "in-progress")
        merged = self.land(self.finish("01-01"))
        self.assertEqual(self.resume(), "OK run resumed 1 actions")
        self.assertEqual(self.status(t), "done")
        self.assertEqual(runfolder.get(t, "Commit"), merged)
        self.assertFalse((self.run_dir / "worktrees" / "01-01").exists())
        self.assertFalse(self.branch_exists("task/alpha/01"))
        self.assertEqual([c for c in self.kit.gh_calls() if c[:2] != ["pr", "view"]], [])

    def test_ready_and_done_tasks_are_untouched(self):
        ready = self.add_task("01-01", "ready", worktree=False)
        done = self.add_task("01-02", "done", worktree=False)
        self.assertEqual(self.resume(), "OK run resumed 0 actions")
        self.assertEqual((self.status(ready), self.status(done)), ("ready", "done"))

    def test_every_state_at_once_then_a_rerun_does_nothing(self):
        self.merged(20)
        back = self.add_task("01-01", "in-progress")
        done = self.add_task("01-02", "in-progress")
        self.land(self.finish("01-02"))
        left = self.add_task("01-03", "in-progress")
        self.finish("01-03")
        self.assertEqual(self.resume(), "OK run resumed 3 actions")
        self.assertEqual([self.status(p) for p in (self.t02, back, done, left)],
                         ["merged", "ready", "done", "in-progress"])
        self.assertEqual(self.resume(), "OK run resumed 0 actions")

    # Contract

    def test_a_missing_run_folder_fails_and_is_not_created(self):
        missing = self.kit.tmp / "nope"
        self.assertEqual(self.resume(missing), f"FAIL run no-run-folder: {missing}")
        self.assertFalse(missing.exists())

    def test_works_through_a_linked_run_path(self):
        self.merged(20)
        self.assertEqual(self.resume(self.kit.link(self.run_dir, "run-link")), "OK run resumed 1 actions")

    def test_works_under_bash_c(self):
        self.merged(20)
        p = self.kit.shell("bash", f"python3 -I '{RESUME}' '{self.run_dir}'")
        self.assertEqual(p.stdout, "OK run resumed 1 actions\n", p.stderr)

    @skip_without_zsh
    def test_works_under_zsh_c(self):
        self.merged(20)
        p = self.kit.shell(zsh, f"python3 -I '{RESUME}' '{self.run_dir}'")
        self.assertEqual(p.stdout, "OK run resumed 1 actions\n", p.stderr)

    def test_a_gh_failure_fails_and_changes_nothing_after_it(self):
        self.kit.answer("pr-view", rc=1, err="HTTP 404: Not Found")
        (self.kit.bin / "gh").unlink()
        (self.kit.bin / "gh-kit").rename(self.kit.bin / "gh")
        self.assertRegex(self.resume(), r"^FAIL run pr-view \(log: .+\)$")
        self.assertEqual(self.status(self.t02), "in-review")
        self.assertEqual(self.kit.gh_calls()[0][:3], ["pr", "view", "20"])


# A stand-in for `skills/_shared/budget.py` where a test needs a budget the real one cannot measure here (it reads the
# session's logs): `start` reopens a stopped record on a budget over what it stopped at, as the real one does, and
# `check` leaves the phase as it is.
STUB_BUDGET = '''import json, sys
from pathlib import Path
args = sys.argv[1:]
run = Path(args[1])
path = run / "budget.json"
record = json.loads(path.read_text())
if args[0] == "start":
    new = float(args[args.index("--budget") + 1]) if "--budget" in args else record["budget_usd"]
    if record["phase"] == "stopped" and new <= max(record["spent_usd"], record["budget_usd"]):
        print("Budget: stopped, resume it with a higher budget")
        sys.exit(4)
    record.update(budget_usd=new, phase="open")
    path.write_text(json.dumps(record))
    print("OK budget $%g (flag), counting from the stub" % new)
else:
    print("OK budget " + record["phase"])
'''

# Runs `resume.py` or `next.py` with that stand-in for budget.py.
DRIVER = '''import sys
sys.path.insert(0, {scripts!r})
from steplib import budget
budget.SHARED = {stub!r}
mode, argv = sys.argv[1], sys.argv[2:]
if mode == "resume":
    import resume
    resume.core.main("resume", resume.step, takes_id=False, argv=argv)
else:
    import next as nxt
    sys.exit(nxt.main(argv))
'''


def budget_record(phase, budget=25, spent=26, **extra):
    return json.dumps({"schema": "skill-budget/v1", "skill": "build-epic", "repo": "/r", "cwd": "/r", "tool": "claude",
                       "budget_usd": budget, "warn_at": 0.9, "source": "flag", "enforced": True, "why": None,
                       "phase": phase, "stretches": [], "remote": {}, "spent_usd": spent, "estimated": False,
                       "unpriced": [], "warnings": [], "stops": [{"at": "t", "reason": "budget"}], **extra})


class BudgetResumeTest(unittest.TestCase):
    """`resume.py` on a run that stopped on its budget, on a real origin."""
    setUp = ResumeTest.setUp
    add_task = ResumeTest.add_task
    finish = ResumeTest.finish
    branch_exists = ResumeTest.branch_exists
    status = ResumeTest.status

    def setUp(self):  # noqa: F811 - the line above borrows ResumeTest's, this one adds the budget run
        ResumeTest.setUp(self)
        self.kit.git("branch", "--no-track", "feat/alpha", "origin/feat/alpha", cwd=self.clone)  # the local ticket branch
        write(self.run_dir / "budget.json", budget_record("stopped"))
        write(self.kit.tmp / "stub_budget.py", STUB_BUDGET)
        write(self.kit.tmp / "driver.py", DRIVER.format(scripts=str(SCRIPTS), stub=str(self.kit.tmp / "stub_budget.py")))

    def drive(self, mode, *args):
        p = self.kit.step(self.kit.tmp / "driver.py", mode, self.run_dir, *args, cwd=self.clone)
        self.assertEqual(p.stderr, "", p.stdout)
        return p.stdout.rstrip("\n")

    def resume(self, *args):
        line = self.drive("resume", *args)
        self.assertTrue(line.startswith("OK run "), line)
        return line

    def held(self, tid):
        return runfolder.get(self.run_dir / "tasks" / f"{tid}-x.md", "Held")

    def hold(self, tid):
        runfolder.set_header(self.run_dir / "tasks" / f"{tid}-x.md", "Held", "budget")

    def test_the_same_or_a_lower_budget_prints_the_stop_and_changes_nothing_else(self):
        t = self.add_task("01-01", "in-progress")
        self.hold("01-01")
        before = (self.run_dir / "tasks" / "01-01-x.md").read_text(encoding="utf-8")
        for flag in ("25", "10", "26"):
            p = self.kit.step(RESUME, self.run_dir, "--budget", flag, cwd=self.clone)
            self.assertRegex(p.stdout, r"^OK run stopped Budget: \$26\.00 of \$25\.00 spent \(104%\)\. This run is stopped; "
                                       r"resume it with a budget over \$26\.00", flag)
            self.assertEqual(p.stdout.count("\n"), 1)
        self.assertEqual(t.read_text(encoding="utf-8"), before)
        self.assertTrue((self.run_dir / "worktrees" / "01-01").is_dir())
        self.assertEqual(json.loads((self.run_dir / "budget.json").read_text())["phase"], "stopped")

    def test_the_real_budget_script_keeps_a_stopped_run_stopped_at_the_same_budget_and_reopens_it_at_a_higher_one(self):
        t = self.add_task("01-01", "in-progress")
        self.hold("01-01")
        before = t.read_text(encoding="utf-8")
        p = self.kit.step(RESUME, self.run_dir, "--budget", "25", cwd=self.clone)  # no stub: skills/_shared/budget.py
        self.assertRegex(p.stdout, r"^OK run stopped Budget: ")
        self.assertEqual(t.read_text(encoding="utf-8"), before)
        self.assertEqual(json.loads((self.run_dir / "budget.json").read_text())["phase"], "stopped")
        p = self.kit.step(RESUME, self.run_dir, "--budget", "60", cwd=self.clone)
        self.assertRegex(p.stdout, r"^OK run resumed ", p.stdout + p.stderr)
        record = json.loads((self.run_dir / "budget.json").read_text())
        self.assertEqual((record["budget_usd"], record["phase"]), (60, "open"))
        self.assertEqual(self.held("01-01"), "none")

    def test_a_resume_with_no_flag_and_the_recorded_budget_prints_the_stop_too(self):
        p = self.kit.step(RESUME, self.run_dir, cwd=self.clone)
        self.assertRegex(p.stdout, r"^OK run stopped Budget: ")

    def test_a_higher_budget_clears_held_and_settles_each_task(self):
        write(self.run_dir / "tasks" / "01-01-x.md", task("01-01", "Done", "done"))
        runfolder.set_header(self.run_dir / "tasks" / "01-01-x.md", "Commit", "abc1234")
        finished = self.add_task("01-02", "in-progress")
        self.finish("01-02")
        self.hold("01-02")
        unreported = self.add_task("01-03", "in-progress")
        refused = self.add_task("01-04", "in-progress")  # `start_task.py` ran, then the prompt was refused: no work
        self.hold("01-04")
        self.add_task("01-05", "ready", worktree=False)
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 2 actions")
        self.assertEqual([self.status(self.run_dir / "tasks" / f"01-0{n}-x.md") for n in range(1, 6)],
                         ["done", "in-progress", "ready", "ready", "ready"])
        self.assertEqual([self.held(f"01-0{n}") for n in (2, 4)], ["none", "none"])
        self.assertTrue((self.run_dir / "worktrees" / "01-02").is_dir())  # finished: kept for its merge
        self.assertTrue(self.branch_exists("task/alpha/02"))
        for gone in ("01-03", "01-04"):
            self.assertFalse((self.run_dir / "worktrees" / gone).exists(), gone)
        self.assertEqual(json.loads((self.run_dir / "budget.json").read_text())["budget_usd"], 60)
        self.assertEqual(finished.name, "01-02-x.md")
        self.assertEqual((unreported.name, refused.name), ("01-03-x.md", "01-04-x.md"))
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions")

    def plan(self):
        """What `next.py` needs to print build lines: an approved plan with disjoint tasks."""
        run = self.run_dir
        write(run / "decisions.md", "# Decisions\nbase: main\nci: off\nmerge_identity: app\n"
              "review_before_agent_merge: no\ntest_command: true\nparallel: 3\napproved: yes\n")
        for name in ("spec.md", "map.md"):
            write(run / name, "# x\n")
        write(run / "areas.md", "# Areas\n\nno exploration needed\n")
        for path in (run / "tasks").glob("*.md"):
            runfolder.set_header(path, "Writes", f"{path.stem}.py")

    def next_lines(self):
        return [ln.split("  (")[0] for ln in self.drive("next").splitlines()]

    def test_after_a_resume_next_dispatches_what_is_left(self):
        write(self.run_dir / "tasks" / "01-01-x.md", task("01-01", "Done", "done"))
        self.add_task("01-02", "in-progress")
        self.finish("01-02")
        self.add_task("01-03", "in-progress")
        self.add_task("01-04", "in-progress")
        self.hold("01-04")
        self.add_task("01-05", "ready", worktree=False)
        self.plan()
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 2 actions")
        self.assertEqual(self.next_lines(), ["merge 01-02", "dispatch 01-03", "dispatch 01-04", "dispatch 01-05",
                                           "wait 02 human approval"])

    def test_a_held_task_whose_work_is_only_in_its_worktree_keeps_it_and_is_named_for_a_reissue(self):
        for tid in ("01-01", "01-02"):
            self.add_task(tid, "in-progress")
            self.hold(tid)
        wt = self.run_dir / "worktrees" / "01-01"
        write(wt / "new.py", "x = 1\n")  # uncommitted
        wt2 = self.run_dir / "worktrees" / "01-02"
        write(wt2 / "two.py", "x = 2\n")  # committed on the task branch, ticket branch lacks it
        self.kit.git("add", "two.py", cwd=wt2)
        self.kit.git("commit", "-qm", "wip", cwd=wt2)
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions reissue=01-01,01-02")
        for tid in ("01-01", "01-02"):
            self.assertEqual(self.status(self.run_dir / "tasks" / f"{tid}-x.md"), "in-progress")
            self.assertEqual(self.held(tid), "reissue")  # not `budget`: the next prompt clears it
            self.assertTrue(self.branch_exists(f"task/alpha/{tid[-2:]}"))
        self.assertEqual((wt / "new.py").read_text(encoding="utf-8"), "x = 1\n")
        self.assertEqual((wt2 / "two.py").read_text(encoding="utf-8"), "x = 2\n")
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions reissue=01-01,01-02")  # still offered

    def test_a_resumed_run_starts_a_kept_task_again_with_next_go_alone(self):
        self.add_task("01-01", "in-progress")
        self.hold("01-01")
        keep = write(self.run_dir / "worktrees" / "01-01" / "new.py", "x = 1\n")  # uncommitted
        self.plan()
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions reissue=01-01")
        lines = self.drive("next", "--go", "--no-ship").splitlines()
        self.assertEqual(len([ln for ln in lines if ln.startswith("agent 01-01 ")]), 1, lines)
        self.assertEqual(keep.read_text(encoding="utf-8"), "x = 1\n")
        self.assertEqual(self.held("01-01"), "none")
        self.assertEqual(self.next_lines()[0], "wait 01-01 implementer")

    def test_a_kept_task_stays_known_as_holding_work_after_its_prompt_clears_the_hold(self):
        self.add_task("01-01", "in-progress")
        self.hold("01-01")
        keep = write(self.run_dir / "worktrees" / "01-01" / "new.py", "x = 1\n")  # uncommitted
        self.plan()
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions reissue=01-01")
        lines = self.drive("next", "--go", "--no-ship").splitlines()  # the reissue prompt clears `Held:`
        self.assertEqual(len([ln for ln in lines if ln.startswith("agent 01-01 ")]), 1, lines)
        self.assertEqual(self.held("01-01"), "none")
        for _ in range(2):  # the agent has not reported: a rerun must not release the worktree
            self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions reissue=01-01")
            self.assertEqual(self.status(self.run_dir / "tasks" / "01-01-x.md"), "in-progress")
            self.assertEqual(keep.read_text(encoding="utf-8"), "x = 1\n")
            self.assertTrue(self.branch_exists("task/alpha/01"))
            self.assertEqual(self.next_lines()[0], "reissue 01-01")

    def test_a_fresh_report_without_a_finished_line_is_left_for_finish_and_an_older_one_goes_back_to_ready(self):
        a = self.add_task("01-01", "in-progress")
        b = self.add_task("01-02", "in-progress")
        self.plan()
        write(self.run_dir / "reports" / "01-01.json", '{"status": "done"}\n')
        write(self.run_dir / "reports" / "01-02.json", "{}\n")
        now = time.time()
        os.utime(self.run_dir / "reports" / "01-01.json", (now + 10, now + 10))  # newer than the task file
        os.utime(self.run_dir / "reports" / "01-02.json", (now - 100, now - 100))
        os.utime(b, (now - 10, now - 10))
        os.utime(a, (now - 10, now - 10))
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 1 actions")
        self.assertEqual(self.status(a), "in-progress")
        self.assertEqual(self.status(b), "ready")
        self.assertIn("finish 01-01", self.next_lines())

    def test_a_held_task_with_a_finished_line_keeps_its_work_and_goes_on_to_its_merge(self):
        self.add_task("01-01", "in-progress")
        self.finish("01-01")
        self.hold("01-01")
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions")
        self.assertTrue((self.run_dir / "worktrees" / "01-01").is_dir())
        self.assertEqual(self.held("01-01"), "none")

    def test_a_stop_during_planning_resumes_at_the_next_missing_step_and_asks_the_explorer_again(self):
        run = self.run_dir
        shutil.rmtree(run / "tasks", ignore_errors=True)
        shutil.rmtree(run / "tickets", ignore_errors=True)
        write(run / "decisions.md", "# Decisions\nmerge_identity: app\nreview_before_agent_merge: no\nparallel: 2\n")
        write(run / "spec.md", "# Spec\n")
        write(run / "areas.md", "# Areas\n\n## api\n\n## cli\n")
        write(run / "notes" / "cli.md", "note\n")
        write(run / "prompts" / "explore-api.md", "the explorer was started and never reported\n")
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 1 actions")
        self.assertFalse((run / "prompts" / "explore-api.md").exists())
        self.assertEqual(self.next_lines(), ["explore api"])
        self.assertEqual(self.resume("--budget", "60"), "OK run resumed 0 actions")
        write(run / "notes" / "api.md", "note\n")
        self.assertEqual(self.next_lines(), ["plan B"])


@unittest.skipUnless(shutil.which("jq"), "remote-agent needs jq")
class RemoteRefusalTest(unittest.TestCase):
    """`next.py`'s `refused_by_budget` reads what the real `scripts/remote-agent.sh --for-run` prints, not a copy."""

    def test_the_stderr_of_remote_agent_on_a_winding_record_is_a_budget_refusal(self):
        import next as nxt
        kit = Kit()
        self.addCleanup(kit.close)
        run = kit.tmp / "run"
        write(run / "budget.json", budget_record("winding", budget=25, spent=22.6))
        script = SCRIPTS.parents[2] / "scripts" / "remote-agent.sh"
        for phase in ("winding", "spent", "stopped"):
            write(run / "budget.json", budget_record(phase, budget=25, spent=22.6))
            p = subprocess.run(["bash", str(script), "--for-run", str(run), "--name", "t", "brief"], env=kit.env,
                               cwd=str(kit.tmp), capture_output=True, text=True, stdin=subprocess.DEVNULL)
            self.assertEqual(p.returncode, 1, p.stderr)
            self.assertIn("held: budget", p.stderr)
            self.assertTrue(nxt.refused_by_budget(str(p.returncode), p.stderr), p.stderr)
            self.assertFalse(nxt.refused_by_budget("3", p.stderr))
        self.assertFalse(nxt.refused_by_budget("1", "remote-agent: not in a git worktree: /x\n"))


if __name__ == "__main__":
    unittest.main()
