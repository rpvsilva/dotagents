"""What `next.py` asks about the run's budget: is there a record, what phase is it in, is one set with no record yet.

The record is `<run>/budget.json`, written only by `skills/_shared/budget.py`; this module reads it, and measures only
by running that script's `check`. With no budget set nothing here writes or creates anything.

The record's phases fold into three the loop acts on:

  open      may start work (also `done`, and a run whose budget is off or can't be enforced)
  winding   warned: start no subagent, remote run or ticket; finish, merge and ship go on
  spent     the budget is reached (or the run is `stopped`): only record what returns and report

`Gate` is one `next.py` call's view of it: it measures at most once every REFRESH_SECS, and always before something
starts (`phase(fresh=True)`).
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from . import core, corecmd, runfolder

SHARED = Path(__file__).resolve().parents[3] / "_shared" / "budget.py"
REFRESH_SECS = 30
FRESH_SECS = 1  # a measure this young counts as the one before a start
OPEN, WINDING, SPENT = "open", "winding", "spent"
FOLD = {"open": OPEN, "done": OPEN, "winding": WINDING, "spent": SPENT, "stopped": SPENT}


def load(run):
    """The run's budget record as a dict, or None (no file, or not JSON)."""
    try:
        value = json.loads((Path(run) / "budget.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def enforcing(record):
    """Whether the record holds a budget that is being measured."""
    return bool(record) and record.get("budget_usd") is not None and bool(record.get("enforced"))


def phase_of(record):
    """`open`, `winding` or `spent`: what the record says now; `open` when it enforces nothing."""
    if not enforcing(record):
        return OPEN
    return FOLD.get(record.get("phase"), OPEN)


def repo_dir(run):
    """The folder `settings` reads the run's Levels in: `run.md`'s Repo, else the current folder."""
    try:
        return runfolder.run_info(Path(run))["Repo"]
    except Exception:  # noqa: BLE001 - no run.md yet
        return os.getcwd()


def wanted(run):
    """What the run still has to do about its budget: None (a record exists, or no budget is set), `("start", value)`
    when the `budget_usd` Setting is set and the run has no record, or `("fail", message)` when it is wrong."""
    if (Path(run) / "budget.json").exists():
        return None
    tool = corecmd.path("settings")
    if not os.path.exists(tool):
        return None
    try:
        proc = subprocess.run([tool, "--dir", str(repo_dir(run)), "get", "build-epic", "budget_usd"],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    except OSError as error:
        return "fail", f"{tool}: {error}"
    if proc.returncode != 0:
        message = " ".join((proc.stderr.strip() or proc.stdout.strip() or f"settings exited {proc.returncode}").split())
        return "fail", message
    value = proc.stdout.strip()
    return ("start", value) if value else None


def run_check(run):
    """`budget.py check <run>`: the line it printed when it is the warning or the budget line for the human (they
    start with `Budget:`), else None. A failed measure leaves the record as it was."""
    try:
        proc = subprocess.run([sys.executable, "-I", str(SHARED), "check", str(run)], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL)
    except OSError:
        return None
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("Budget:")), None)
    return line if proc.returncode in (0, 3, 4) else None


class Gate:
    """One call's view of the run's budget. `notes` collects the warning lines for the human, once each."""

    def __init__(self, run, clock=time.monotonic):
        self.run, self.clock = Path(run), clock
        self.measured = None
        self.notes = []
        self.pending = wanted(self.run)

    def phase(self, fresh=False):
        record = load(self.run)
        if not enforcing(record) or record.get("phase") in ("stopped", "done"):
            return phase_of(record)
        age = None if self.measured is None else self.clock() - self.measured
        if age is None or age >= (FRESH_SECS if fresh else REFRESH_SECS):
            self.measured = self.clock()
            line = run_check(self.run)
            if line and line not in self.notes:
                self.notes.append(line)
            record = load(self.run) or record
        return phase_of(record)

    def holding(self):
        """Whether the budget holds starts back now (no new measure)."""
        return phase_of(load(self.run)) != OPEN


def _git(repo, *args):
    p = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return p.stdout.strip() if p.returncode == 0 else None


def task_has_work(run, ident):
    """Whether task `ident` holds work a release would destroy: a `Finished:` line, uncommitted changes in its
    worktree, or commits on its branch its ticket branch lacks. When git can't tell, True."""
    run = Path(run)
    slug = lambda b: b[len("feat/"):] if b.startswith("feat/") else b  # noqa: E731 - as start_task.slug
    path = runfolder.task_file(run, ident)
    if runfolder.get(path, "Finished"):
        return True
    ticket = runfolder.ticket_file(run, (runfolder.get(path, "Ticket") or ident.split("-")[0]).split(" ")[0])
    branch = (runfolder.get(ticket, "Branch") or "").strip()
    repo = core.resolve(runfolder.run_info(run)["Repo"])
    task_branch = f"task/{slug(branch)}/{ident.split('-')[1]}"
    wt = run / "worktrees" / ident
    if wt.is_dir():
        status = _git(wt, "status", "--porcelain")
        if status is None or status:
            return True
    if _git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{task_branch}") is None:
        return False
    ahead = _git(repo, "rev-list", "--count", f"refs/heads/{branch}..refs/heads/{task_branch}")
    return ahead is None or ahead != "0"
